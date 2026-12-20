"""The translation edit screen's API and the Edit Translations Permissions (Spec 4.2, #167), through HTTP
against a real PostgreSQL with the seed wedding and a catalogue synced by the fake translator."""

import json

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs, ops, permissions, translations
from wedding_api.providers import ProviderError
from wedding_api.translations import Entry

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
KEY = "rsvp.attending"
GREETING = "guest.preview.greeting"


@pytest.fixture
def synced(dev_db):
    assert ops.main(["translate-catalogue"]) == 0
    return dev_db


@pytest.fixture
def db(dev_db):
    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    yield engine
    engine.dispose()


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client, synced):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def admin(make_client, synced):
    return signed_in(make_client, "admin-1")


def row(listing, key):
    return next(r for r in listing["strings"] if r["key"] == key)


# ---- The Permissions ---------------------------------------------------------------------------


def test_edit_translations_is_registered_in_the_admin_inviter_and_coordinator_bundles():
    entry = permissions.REGISTRY["edit_translations"]

    assert entry.group == "Guests' languages"
    assert entry.default_roles == frozenset({"admin", "inviter", "coordinator"})


def test_edit_legal_translations_is_in_no_roles_bundle_and_only_the_super_admin_grants_it():
    entry = permissions.REGISTRY["edit_legal_translations"]

    assert entry.default_roles == frozenset() and entry.grantable_by == ("super_admin",)


@pytest.mark.parametrize("who", ["admin-1", "inviter-1", "coordinator-1"])
def test_every_staff_role_may_correct_by_default(make_client, synced, who):
    person = signed_in(make_client, who)

    corrected = person.put(f"/api/staff/translations/{KEY}/kn", json={"text": "ಬರುತ್ತೇನೆ"})

    assert corrected.status_code == 200, corrected.text
    assert "edit_translations" in person.get("/api/my-access").json()["permissions"]


def test_signed_out_gets_401_on_every_route(client, synced):
    calls = [
        client.get("/api/staff/translations"),
        client.put(f"/api/staff/translations/{KEY}/kn", json={"text": "x"}),
        client.post(f"/api/staff/translations/{KEY}/kn/revert"),
        client.post(f"/api/staff/translations/{KEY}/kn/retry"),
        client.get(f"/api/staff/translations/{KEY}/history"),
        client.get("/api/staff/translation-rules"),
        client.put("/api/staff/translation-rules", json={"default_roles": []}),
    ]

    assert [c.status_code for c in calls] == [401] * len(calls)


def test_the_super_admin_takes_a_role_out_of_the_default_and_its_people_get_the_fixed_403(boss, make_client):
    coordinator = signed_in(make_client, "coordinator-1")

    changed = boss.put("/api/staff/translation-rules", json={"default_roles": ["admin", "inviter"]})

    assert changed.status_code == 200 and changed.json()["default_roles"] == ["admin", "inviter"]
    refused = coordinator.put(f"/api/staff/translations/{KEY}/kn", json={"text": "ಬರುತ್ತೇನೆ"})
    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert coordinator.get("/api/staff/translations").status_code == 403
    assert row(boss.get("/api/staff/translations?q=Attending").json(), KEY)["languages"]["kn"]["state"] == "machine"


def test_a_revoked_grant_takes_edit_translations_away_from_one_person(boss, make_client):
    from wedding_api.seed_data import staff_id

    boss.put("/api/staff/translation-rules", json={"default_roles": []})
    granted = boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "edit_translations"})
    assert granted.status_code in (200, 201), granted.text
    inviter = signed_in(make_client, "inviter-1")
    assert inviter.put(f"/api/staff/translations/{KEY}/ta", json={"text": "வருகிறேன்"}).status_code == 200

    assert boss.post(f"/api/access/grants/{granted.json()['id']}/revoke", json={}).status_code == 200

    refused = inviter.put(f"/api/staff/translations/{KEY}/ta", json={"text": "வருவேன்"})
    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert boss.get(f"/api/staff/translations/{KEY}/history").json()["changes"][0]["new"] == "வருகிறேன்"


def test_only_manage_permissions_changes_the_default_roles(admin):
    assert admin.get("/api/staff/translation-rules").status_code == 403
    assert admin.put("/api/staff/translation-rules", json={"default_roles": []}).status_code == 403


def test_the_default_roles_accept_only_staff_roles(boss):
    refused = boss.put("/api/staff/translation-rules", json={"default_roles": ["super_admin"]})

    assert refused.status_code == 422 and refused.json() == {"error": "unknown_role"}


# ---- The list ----------------------------------------------------------------------------------


def test_the_list_shows_each_string_with_its_note_placeholders_english_and_three_languages(admin):
    listing = admin.get("/api/staff/translations").json()

    greeting = row(listing, GREETING)
    assert greeting["english"] == "Namaste, {guest_name}!"
    assert greeting["note"].startswith("Example greeting")
    assert greeting["placeholders"] == ["guest_name"]
    assert greeting["origin"] == "catalogue" and greeting["legal"] is False
    assert set(greeting["languages"]) == {"kn", "ta", "hi"}
    assert greeting["languages"]["kn"] == {
        "text": "[ಕ] Namaste, {guest_name}!", "state": "machine", "machine_text": "[ಕ] Namaste, {guest_name}!",
        "corrected_by": None, "corrected_at": None, "hash": greeting["languages"]["kn"]["hash"],
    }
    # Every catalogue string, then the seed Ceremonies' names (staff-written text, #170).
    assert listing["total"] == len(translations.catalogue()) + 5 and listing["can_edit_legal"] is False


def test_the_list_filters_by_language_and_state_and_searches_english_and_translations(admin):
    admin.put(f"/api/staff/translations/{KEY}/ta", json={"text": "வருகிறேன்"})

    corrected = admin.get("/api/staff/translations?language=ta&state=corrected").json()
    assert [r["key"] for r in corrected["strings"]] == [KEY]
    assert admin.get("/api/staff/translations?language=kn&state=corrected").json()["strings"] == []
    assert [r["key"] for r in admin.get("/api/staff/translations?q=வருகி").json()["strings"]] == [KEY]
    assert KEY in [r["key"] for r in admin.get("/api/staff/translations?q=attending").json()["strings"]]
    assert admin.get("/api/staff/translations?q=zzzz-nothing").json()["total"] == 0


def test_the_list_shows_a_string_never_translated_as_missing(admin, db):
    with db.begin() as conn:
        conn.execute(sa.text("DELETE FROM translations WHERE key = :k AND language = 'hi'"), {"k": KEY})
    missing = admin.get("/api/staff/translations?state=missing&language=hi").json()["strings"]
    assert [r["key"] for r in missing] == [KEY]


def test_the_list_pages(admin):
    first = admin.get("/api/staff/translations?per_page=5&page=1").json()
    second = admin.get("/api/staff/translations?per_page=5&page=2").json()

    assert len(first["strings"]) == 5 and first["total"] == len(translations.catalogue()) + 5  # and the seed Ceremony names
    assert {r["key"] for r in first["strings"]}.isdisjoint({r["key"] for r in second["strings"]})


@pytest.mark.parametrize("query", ["language=fr", "state=nonsense", "origin=elsewhere", "page=0", "per_page=1000"])
def test_bad_filters_are_refused(admin, query):
    assert admin.get(f"/api/staff/translations?{query}").status_code == 422


# ---- Correcting --------------------------------------------------------------------------------


def test_a_correction_is_served_at_once_in_the_bundle_and_render(admin, client, db):
    corrected = admin.put(f"/api/staff/translations/{GREETING}/kn", json={"text": "ನಮಸ್ಕಾರ, {guest_name}!"})

    assert corrected.status_code == 200
    assert corrected.json()["languages"]["kn"]["state"] == "corrected"
    assert corrected.json()["languages"]["kn"]["corrected_by"] == "Arvind Seedwell"
    assert client.get("/api/translations/kn").json()[GREETING] == "ನಮಸ್ಕಾರ, {guest_name}!"
    with db.connect() as conn:
        assert translations.render(conn, GREETING, "kn", {"guest_name": "Asha"}) == "ನಮಸ್ಕಾರ, Asha!"


def test_a_correction_that_drops_or_misspells_a_placeholder_is_refused_listing_the_placeholders(admin):
    for bad in ("ನಮಸ್ಕಾರ!", "ನಮಸ್ಕಾರ, {guestname}!", "ನಮಸ್ಕಾರ, {guest_name}! {extra}", "ನಮಸ್ಕಾರ, {guest_name"):
        refused = admin.put(f"/api/staff/translations/{GREETING}/kn", json={"text": bad})
        assert refused.status_code == 422
        assert refused.json() == {"error": "placeholders_mismatch", "expected": ["guest_name"]}
    assert row(admin.get("/api/staff/translations").json(), GREETING)["languages"]["kn"]["state"] == "machine"


@pytest.mark.parametrize("text", ["", "   ", None])
def test_an_empty_correction_is_refused(admin, text):
    refused = admin.put(f"/api/staff/translations/{KEY}/kn", json={"text": text})

    assert refused.status_code == 422 and refused.json()["error"] in ("empty", "invalid_request")


def test_unknown_keys_and_languages_are_404(admin):
    assert admin.put("/api/staff/translations/no.such.key/kn", json={"text": "x"}).status_code == 404
    assert admin.put(f"/api/staff/translations/{KEY}/en", json={"text": "x"}).status_code == 404
    assert admin.put(f"/api/staff/translations/{KEY}/fr", json={"text": "x"}).status_code == 404
    assert admin.get("/api/staff/translations/no.such.key/history").status_code == 404


def test_a_correction_survives_a_later_sync_and_is_flagged_when_its_english_changes(admin, db, tmp_path):
    from wedding_api.providers.fake import FakeTranslator

    admin.put(f"/api/staff/translations/{KEY}/kn", json={"text": "ಬರುತ್ತೇನೆ"})
    fake = FakeTranslator(tmp_path / "another-fake")
    changed = {**translations.catalogue(), KEY: Entry(KEY, "Coming", "note")}

    translations.sync_catalogue(db, fake, translations.catalogue())
    assert row(admin.get("/api/staff/translations").json(), KEY)["languages"]["kn"]["text"] == "ಬರುತ್ತೇನೆ"

    report = translations.sync_catalogue(db, fake, changed)
    assert report["flagged"] == 1
    with db.connect() as conn:
        assert translations.text(conn, KEY, "kn", english="Coming") == "ಬರುತ್ತೇನೆ"  # the correction still wins
    translations.sync_catalogue(db, fake, translations.catalogue())  # back to this Release's English
    state = row(admin.get("/api/staff/translations").json(), KEY)["languages"]["kn"]["state"]
    assert state == "english_changed"

    admin.put(f"/api/staff/translations/{KEY}/kn", json={"text": "ಬರುವೆ"})  # saved again: the flag clears
    assert row(admin.get("/api/staff/translations").json(), KEY)["languages"]["kn"]["state"] == "corrected"


# ---- Reverting, history and retrying -----------------------------------------------------------


def test_revert_goes_back_to_the_machine_text_and_the_history_keeps_every_wording(admin, boss, client):
    admin.put(f"/api/staff/translations/{KEY}/hi", json={"text": "आ रहे हैं"})
    boss.put(f"/api/staff/translations/{KEY}/hi", json={"text": "आएँगे"})

    reverted = admin.post(f"/api/staff/translations/{KEY}/hi/revert")

    assert reverted.status_code == 200 and reverted.json()["languages"]["hi"]["state"] == "machine"
    assert client.get("/api/translations/hi").json()[KEY] == "[ह] Attending"
    changes = admin.get(f"/api/staff/translations/{KEY}/history").json()["changes"]
    assert [(c["action"], c["language"], c["old"], c["new"]) for c in changes] == [
        ("reverted", "hi", "आएँगे", "[ह] Attending"),
        ("corrected", "hi", "आ रहे हैं", "आएँगे"),
        ("corrected", "hi", "[ह] Attending", "आ रहे हैं"),
    ]
    assert changes[1]["by"] == "Meera Seedwell" and changes[2]["by"] == "Arvind Seedwell"
    assert all(c["at"] for c in changes)


def test_reverting_a_string_with_no_correction_is_409(admin):
    assert admin.post(f"/api/staff/translations/{KEY}/kn/revert").status_code == 409


class _Down:
    def translate(self, texts, target_language):
        raise ProviderError("down")


def test_retry_translates_a_pending_string_again(admin, db):
    changed = {**translations.catalogue(), KEY: Entry(KEY, "Attending", "note")}
    with db.begin() as conn:
        conn.execute(sa.text("DELETE FROM translations WHERE key = :k"), {"k": KEY})
    translations.sync_catalogue(db, _Down(), changed)
    assert row(admin.get("/api/staff/translations").json(), KEY)["languages"]["ta"]["state"] == "pending"

    retried = admin.post(f"/api/staff/translations/{KEY}/ta/retry")

    assert retried.status_code == 200, retried.text
    assert retried.json()["languages"]["ta"] == {**retried.json()["languages"]["ta"], "state": "machine", "text": "[த] Attending"}


def test_retry_of_a_translated_string_is_409(admin):
    assert admin.post(f"/api/staff/translations/{KEY}/kn/retry").status_code == 409


# ---- Legal strings -----------------------------------------------------------------------------


@pytest.fixture
def legal_key(monkeypatch):
    """A catalogue string marked legal, as Spec 4.1's Privacy Notice wording will be."""
    entries = dict(translations.catalogue())
    entries["legal.privacy.summary"] = Entry("legal.privacy.summary", "We keep your answers safe.", "Privacy Notice summary", legal=True)
    monkeypatch.setattr(translations, "catalogue", lambda: entries)
    return "legal.privacy.summary"


def test_a_legal_string_needs_edit_legal_translations(make_client, synced, legal_key):
    admin = signed_in(make_client, "admin-1")
    boss = signed_in(make_client, "super-admin")
    before = row(boss.get("/api/staff/translations?q=safe").json(), legal_key)["languages"]["kn"]["hash"]

    refused = admin.put(f"/api/staff/translations/{legal_key}/kn", json={"text": "ಸುರಕ್ಷಿತ"})
    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert admin.get("/api/staff/translations?q=safe").json()["can_edit_legal"] is False
    assert row(admin.get("/api/staff/translations?q=safe").json(), legal_key)["legal"] is True

    allowed = boss.put(f"/api/staff/translations/{legal_key}/kn", json={"text": "ಸುರಕ್ಷಿತ"})
    assert allowed.status_code == 200
    assert allowed.json()["languages"]["kn"]["hash"] != before
    with sa.create_engine(synced.replace("postgresql://", "postgresql+psycopg://", 1)).connect() as conn:
        assert translations.content_hash(conn, legal_key, "kn") == allowed.json()["languages"]["kn"]["hash"]


# ---- Logs ------------------------------------------------------------------------------------


def test_corrections_are_never_logged_and_errors_dont_echo_the_text(admin):
    with logs.capture() as lines:
        admin.put(f"/api/staff/translations/{GREETING}/kn", json={"text": "Secretwording {guest_name}"})
        refused = admin.put(f"/api/staff/translations/{GREETING}/kn", json={"text": "Otherwording"})

    text = json.dumps(lines, ensure_ascii=False)
    assert "Secretwording" not in text and "Otherwording" not in text
    assert "Otherwording" not in json.dumps(refused.json())
    assert any(line.get("key") == GREETING for line in lines)
