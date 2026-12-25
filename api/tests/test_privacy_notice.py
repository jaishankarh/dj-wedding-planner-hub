"""The Privacy Notice comes first on every link (Spec 4.1, #207): the privacy gate, the notice
(`GET /api/link/privacy-notice`), accepting it, wording versions and what a Consent records."""

import dataclasses
import hashlib
import json

import pytest

from conftest import query
from staff_harness import Clock, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import consent_wordings, consents, logs, translations
from wedding_api.seed_data import build_cast

CAST = build_cast()
FRESH = CAST.households[7]  # seeded without a Consent (seed-data.md)
OLDER = CAST.households[8]  # seeded as having accepted version 1 only
FIRST = CAST.households[0]  # accepted the current version


@pytest.fixture
def links(client):
    return client.app.state.links


def get(client, path, token):
    return client.get(path, headers={"X-Link-Token": token})


def notice(client, token, query_string=""):
    return get(client, f"/api/link/privacy-notice{query_string}", token)


def accept(client, token, version, language="en"):
    return client.post("/api/link/privacy-notice/accept", headers={"X-Link-Token": token}, json={"version": version, "language": language})


def test_nothing_but_the_link_kind_and_the_notice_is_served_until_the_household_accepts(client, links):
    token = links.issue(household=FRESH.id)

    refused = get(client, "/api/link/home", token)

    assert (refused.status_code, refused.json()) == (409, {"error": "privacy_notice_required", "version": 2})
    assert refused.headers["Cache-Control"] == "no-store"
    assert get(client, "/api/link/rsvp", token).status_code == 409
    assert get(client, "/api/link", token).status_code == 200

    shown = notice(client, token, "?lang=en")
    assert shown.status_code == 200 and shown.headers["Cache-Control"] == "no-store"
    assert shown.json()["version"] == 2
    assert (shown.json()["accepted"], shown.json()["update"]) == (False, False)

    assert accept(client, token, 2).status_code == 204

    assert get(client, "/api/link/home", token).status_code == 200
    assert notice(client, token).json()["accepted"] is True


def consent_rows(db, where):
    return query(
        db,
        "SELECT kind, subject_household_id, subject_guest_id, given_by_guest_id, given_as, given_via, wording_key,"
        f" wording_version, language, given_at, withdrawn_at FROM consents WHERE {where} ORDER BY wording_version",
    )


def test_a_guest_links_acceptance_and_the_household_links_are_separate(client, links):
    guest = FRESH.guests[0]
    household_token = links.issue(household=FRESH.id)
    guest_token = links.issue(household=FRESH.id, guest=guest.id)

    assert accept(client, guest_token, 2).status_code == 204

    assert get(client, "/api/link/home", guest_token).status_code == 200
    assert get(client, "/api/link/home", household_token).status_code == 409
    assert notice(client, household_token).json()["accepted"] is False


def test_the_households_acceptance_does_not_cover_a_guest_link(client, links):
    household_token = links.issue(household=FRESH.id)
    guest_token = links.issue(household=FRESH.id, guest=FRESH.guests[0].id)

    accept(client, household_token, 2)

    assert get(client, "/api/link/home", household_token).status_code == 200
    assert get(client, "/api/link/home", guest_token).status_code == 409


def test_a_consent_records_what_was_agreed_to_by_whom_on_which_link_and_when(client, links, clock, dev_db):
    guest = FRESH.guests[0]
    accept(client, links.issue(household=FRESH.id), 2, "kn")
    accept(client, links.issue(household=FRESH.id, guest=guest.id), 2, "ta")

    household = consent_rows(dev_db, f"subject_household_id = '{FRESH.id}'")
    assert household == [("privacy_notice", FRESH.id, None, None, None, "household_link", "privacy_notice", 2, "kn", clock.now, None)]
    own = consent_rows(dev_db, f"subject_guest_id = '{guest.id}' AND kind = 'privacy_notice'")
    assert own == [("privacy_notice", None, guest.id, guest.id, "self", "guest_link", "privacy_notice", 2, "ta", clock.now, None)]


def test_accepting_again_writes_nothing_more(client, links, dev_db):
    token = links.issue(household=FRESH.id)

    assert accept(client, token, 2).status_code == 204
    assert accept(client, token, 2, "hi").status_code == 204

    assert len(consent_rows(dev_db, f"subject_household_id = '{FRESH.id}'")) == 1


@pytest.mark.parametrize("version", [1, 3, 0])
def test_a_version_that_is_not_the_current_one_is_refused_and_records_nothing(client, links, dev_db, version):
    token = links.issue(household=FRESH.id)

    refused = accept(client, token, version)

    assert (refused.status_code, refused.json()) == (409, {"error": "wording_changed", "version": 2})
    assert consent_rows(dev_db, f"subject_household_id = '{FRESH.id}'") == []


@pytest.mark.parametrize("body", [None, {}, {"version": "2", "language": "en"}, {"version": True, "language": "en"},
                                  {"version": 2}, {"version": 2, "language": "fr"}, {"version": 2, "language": "en", "x": 1}])
def test_a_bad_accept_body_is_422_and_records_nothing(client, links, dev_db, body):
    token = links.issue(household=FRESH.id)

    refused = client.post("/api/link/privacy-notice/accept", headers={"X-Link-Token": token}, json=body)

    assert refused.status_code == 422
    assert consent_rows(dev_db, f"subject_household_id = '{FRESH.id}'") == []


def test_the_notice_says_what_it_must_and_names_the_super_admin_the_families_and_the_contact(client, links):
    body = notice(client, links.issue(household=FRESH.id), "?lang=en").json()

    assert body["language"] == "en" and body["change"] is None
    short = " ".join(body["summary"])
    for said in ("India", "90 days", "AI service hosted in India", "Jaishankar Hebballi", "the families of the bride and the groom",
                 "family@seed.invalid", "correct or delete"):
        assert said in short
    more = " ".join(section["title"] + " " + " ".join(section["text"]) for section in body["more"])
    for said in ("Health notes", "identity document", "Amazon Web Services", "Supabase", "Bills from hotels and cab agencies",
                 "90 days", "correct it, delete it"):
        assert said in more
    assert "{" not in short + more
    assert body["contact"] == "family@seed.invalid"


def correct(client, key, language, text):
    sign_in_as(client, "super-admin")
    response = client.put(f"/api/staff/translations/{key}/{language}", json={"text": text})
    assert response.status_code == 200, response.text


def test_the_notice_is_in_the_households_preferred_language_and_a_translation_edit_does_not_ask_again(client, links, dev_db):
    query(dev_db, f"UPDATE households SET preferred_language = 'ta' WHERE id = '{FRESH.id}'")
    token = links.issue(household=FRESH.id)
    accept(client, token, 2, "ta")

    correct(client, "consent.privacy_notice.v1.keep", "ta", "TA-KEEP")

    assert get(client, "/api/link/home", token).status_code == 200
    body = notice(client, token).json()
    assert body["language"] == "ta" and body["accepted"] is True and "TA-KEEP" in body["summary"]
    assert notice(client, token, "?lang=en").json()["language"] == "en"


def test_a_language_with_nothing_translated_is_served_as_english(client, links):
    assert notice(client, links.issue(household=FRESH.id), "?lang=hi").json()["language"] == "en"


def test_a_household_that_accepted_an_older_version_is_told_it_was_updated(client, links):
    token = links.issue(household=OLDER.id)

    assert get(client, "/api/link/home", token).status_code == 409
    body = notice(client, token, "?lang=en").json()
    assert (body["accepted"], body["update"]) == (False, True)
    assert "bills from hotels" in body["change"]

    assert accept(client, token, 2).status_code == 204
    assert get(client, "/api/link/home", token).status_code == 200


def test_a_version_bump_asks_again_on_the_next_visit(client, links, monkeypatch, dev_db):
    token = links.issue(household=FIRST.id)
    assert get(client, "/api/link/home", token).status_code == 200

    wordings = consent_wordings.WORDINGS["privacy_notice"]
    monkeypatch.setitem(wordings, 3, dataclasses.replace(wordings[2], change=wordings[2].change))

    assert get(client, "/api/link/home", token).json() == {"error": "privacy_notice_required", "version": 3}
    assert notice(client, token).json()["update"] is True
    assert accept(client, token, 2).json() == {"error": "wording_changed", "version": 3}
    assert accept(client, token, 3).status_code == 204
    assert get(client, "/api/link/home", token).status_code == 200
    kept = consent_rows(dev_db, f"subject_household_id = '{FIRST.id}'")
    assert [row[7] for row in kept] == [2, 3]  # the older Consent stays


def test_every_version_that_was_accepted_can_still_be_shown(client):
    with client.app.state.engine.connect() as conn:
        old = consents.wording(conn, "privacy_notice", "en", {"families": "F", "contact": "C"}, version=1)
        new = consents.wording(conn, "privacy_notice", "en", {"families": "F", "contact": "C"})

    assert (old.version, new.version) == (1, 2)
    assert not any("Bills" in line for line in old.summary) and any("Bills" in line for line in new.summary)


# The English of a released version never changes: a change of meaning is a new version (its own entry here).
RELEASED = {
    ("privacy_notice", 1): "5c4374563760b9bb", ("privacy_notice", 2): "89b6a14b46855c60",
    ("health_note", 1): "d107a21d463ff7cb", ("health_note", 2): "97f479403429aac2", ("id_proof", 1): "4d640fc317c2053d",
    ("guardian", 1): "73f1c002b9a73717",
}


@pytest.mark.parametrize("kind, version", sorted(RELEASED))
def test_a_released_wording_is_never_edited(kind, version):
    keys = consent_wordings.WORDINGS[kind][version].keys()
    english = "\n".join(f"{key}={translations.catalogue()[key].english}" for key in keys)

    assert hashlib.sha256(english.encode()).hexdigest()[:16] == RELEASED[(kind, version)]
    assert all(translations.catalogue()[key].legal for key in keys)


def test_every_wording_version_has_a_pin():
    assert set(RELEASED) == {(kind, v) for kind, versions in consent_wordings.WORDINGS.items() for v in versions}


def test_a_link_with_nothing_behind_it_shows_no_notice_and_records_nothing(client, links, dev_db):
    token = links.issue(household=FRESH.id)
    query(dev_db, f"UPDATE households SET removed_at = now() WHERE id = '{FRESH.id}'")

    for response in (notice(client, token), accept(client, token, 2)):
        assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert consent_rows(dev_db, f"subject_household_id = '{FRESH.id}'") == []


def test_logs_name_ids_versions_and_languages_and_never_the_wording_or_a_name(client, links):
    with logs.capture() as lines:
        token = links.issue(household=FIRST.id, guest=FIRST.guests[0].id)
        fresh = links.issue(household=FRESH.id)
        get(client, "/api/link/home", fresh)
        notice(client, fresh)
        accept(client, fresh, 2, "kn")

    written = json.dumps(list(lines))
    assert "privacy notice accepted" in written and str(FRESH.id) in written
    for never in ("Jaishankar", "bride and the groom", "90 days", FIRST.guests[0].name, FRESH.family_name, fresh, token):
        assert never not in written
