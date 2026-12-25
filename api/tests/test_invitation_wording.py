"""The Invitation Message wording (Spec 4.4, #219): edit, version and preview it over the HTTP API,
against a real PostgreSQL with the seed wedding and the fake translator."""

import json
import threading
import uuid
from urllib.parse import quote

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_dispatch_api import (  # noqa: F401
    FORBIDDEN, KNOWN, MINE, NOT_FOUND, PLACEHOLDER, compose, history, preview as sender_preview, sender, tap, who,
)
from wedding_api import logs, ops, translations
from wedding_api.invitation_message import compose_message, invitation_cards

FIELDS = ["subject", "greeting", "intro", "link", "signoff"]
NEW = {
    "subject": "Deepa and Jaishankar are getting married",
    "greeting": "Namaskara {household_name},",
    "intro": "Please come and bless us at:\n{ceremonies}",
    "link": "Tell us who is coming here:\n{link}",
    "signoff": "With all our love,\n{sender_name}",
}


@pytest.fixture(autouse=True)
def synced(dev_db):
    """The Catalogue machine-translated, as every deploy does."""
    assert ops.main(["translate-catalogue"]) == 0


def name_of(dev_db, household):
    with sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1)).connect() as conn:
        return conn.execute(sa.text("SELECT name FROM households WHERE id = :id"), {"id": household.id}).scalar_one()


@pytest.fixture
def mine_name(dev_db):
    return name_of(dev_db, MINE)


@pytest.fixture
def admin(who):
    return who("admin-1")


@pytest.fixture
def boss(who):
    return who("super-admin")


def settings(person):
    response = person.get("/api/invitation-message")
    assert response.status_code == 200, response.text
    return response.json()


def current(person):
    return {f["name"]: f["english"] for f in settings(person)["fields"]}


def save(person, **changes):
    return person.put("/api/invitation-message", json={"wording": {**current(person), **changes}})


def look(person, household=MINE, **params):
    return person.get(f"/api/households/{household.id}/invitation-message/preview", params=params)


# --- editing ------------------------------------------------------------------------------------


def test_the_screen_starts_with_the_default_wording_and_the_households_to_preview(boss):
    got = settings(boss)

    assert [f["name"] for f in got["fields"]] == FIELDS
    assert {f["name"]: f["required"] for f in got["fields"]} == {
        "subject": [], "greeting": ["household_name"], "intro": ["ceremonies"], "link": ["link"], "signoff": ["sender_name"],
    }
    assert got["fields"][1]["english"] == "Dear {household_name},"
    assert str(MINE.id) in [h["id"] for h in got["households"]]


def test_a_save_changes_what_every_later_message_says_in_english(boss, sender, mine_name):
    assert save(boss, **NEW).status_code == 200

    message = compose(sender, language="en").json()

    assert message["subject"] == NEW["subject"]
    assert message["text"].startswith(f"Namaskara {mine_name},")
    assert "Please come and bless us at:\n- " in message["text"]
    assert "Tell us who is coming here:\n" + message["household_link"] in message["text"]
    assert "With all our love,\n" in message["text"]


def test_the_new_wording_is_translated_by_the_catalogue_layer(boss, sender, mine_name):
    save(boss, greeting=NEW["greeting"])

    message = compose(sender, language="ta").json()

    assert message["text"].startswith(f"[த] Namaskara {mine_name},")
    listed = boss.get("/api/staff/translations", params={"origin": "invitation_message"}).json()
    assert [s["english"] for s in listed["strings"]] == [NEW["greeting"]]


def test_each_save_is_a_new_version_and_an_unchanged_one_is_not(boss):
    first = settings(boss)["version"]

    second = save(boss, subject="One").json()["version"]
    same = save(boss, subject="One").json()["version"]
    third = save(boss, subject="Two").json()["version"]
    back = save(boss, subject="One").json()["version"]

    assert same == second
    assert len({first, second, third, back}) == 4


def test_dispatches_record_the_version_they_used_and_earlier_ones_keep_theirs(boss, sender, dev_db):
    before = compose(sender).json()
    assert tap(sender, before).status_code == 201
    save(boss, subject="A new subject")
    after = compose(sender).json()
    assert tap(sender, after).status_code == 201

    assert after["message_version"] != before["message_version"]
    assert after["message_version"] == settings(boss)["version"]
    with sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1)).connect() as conn:
        versions = conn.execute(
            sa.text("SELECT message_version FROM invitation_dispatches WHERE household_id = :h ORDER BY seq DESC LIMIT 2"),
            {"h": MINE.id},
        ).scalars().all()
    assert versions == [after["message_version"], before["message_version"]]


def test_putting_the_default_wording_back_uses_the_catalogue_again(boss, sender, mine_name):
    default = current(boss)["greeting"]
    save(boss, greeting=NEW["greeting"])

    save(boss, greeting=default)

    assert compose(sender, language="en").json()["text"].startswith(f"Dear {mine_name},")
    listed = boss.get("/api/staff/translations", params={"origin": "invitation_message"}).json()
    assert listed["strings"] == []


@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        ({"greeting": "Dear family,"}, {"greeting": "missing_placeholder"}),
        ({"intro": "Come to:"}, {"intro": "missing_placeholder"}),
        ({"link": "Reply to us."}, {"link": "missing_placeholder"}),
        ({"signoff": "Love"}, {"signoff": "missing_placeholder"}),
        ({"greeting": "Dear {household_name} {guest_name},"}, {"greeting": "unknown_placeholder"}),
        ({"subject": "Come {household_name}"}, {"subject": "unknown_placeholder"}),
        ({"greeting": "Dear {household_name}, {"}, {"greeting": "stray_brace"}),
        ({"subject": "   "}, {"subject": "empty"}),
        ({"subject": "x" * 101}, {"subject": "too_long"}),
        ({"subject": "Two\nlines"}, {"subject": "one_line"}),
        ({"subject": 4}, {"subject": "empty"}),
    ],
)
def test_wording_that_would_break_the_message_is_refused_by_code(boss, changes, fields):
    before = settings(boss)

    response = save(boss, **changes)

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_request", "fields": fields}
    assert settings(boss) == before


@pytest.mark.parametrize("body", [None, [], {}, {"wording": []}, {"wording": {"subject": "Only one"}}, {"wording": {}, "x": 1}])
def test_a_body_that_isnt_all_the_wording_is_refused(boss, body):
    assert boss.put("/api/invitation-message", json=body).status_code == 422


# --- who ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["inviter-2", "coordinator-1"])
def test_only_manage_invitations_reads_edits_or_previews(who, key):
    person = who(key)

    for response in (
        person.get("/api/invitation-message"),
        person.put("/api/invitation-message", json={"wording": NEW}),
        look(person),
    ):
        assert (response.status_code, response.json()) == (403, FORBIDDEN)


def test_signed_out_is_401(client):
    assert client.get("/api/invitation-message").status_code == 401
    assert look(client).status_code == 401


def test_a_household_outside_reach_or_unknown_is_404(admin, dev_db):
    unknown = admin.get(f"/api/households/{uuid.uuid4()}/invitation-message/preview")
    proposed = query(dev_db, "SELECT id FROM households WHERE planning_status = 'proposed' LIMIT 1")[0][0]

    for response in (unknown, admin.get(f"/api/households/{proposed}/invitation-message/preview")):
        assert (response.status_code, response.json()) == (404, NOT_FOUND)


# --- preview ------------------------------------------------------------------------------------


@pytest.mark.parametrize(("language", "mark"), [("en", ""), ("kn", "[ಕ] "), ("ta", "[த] "), ("hi", "[ह] ")])
def test_the_preview_is_in_each_language_and_holds_no_link(boss, language, mark, dev_db):
    links = sa.create_engine(dev_db)
    with links.connect() as conn:
        count = conn.execute(sa.text("SELECT count(*) FROM magic_link_tokens")).scalar_one()

    got = look(boss, language=language)

    assert got.status_code == 200, got.text
    body = got.json()
    assert body["language"] == language
    assert body["subject"] == f"{mark}Our wedding invitation"
    assert PLACEHOLDER in body["text"]
    assert [f["name"] for f in body["fields"]] == FIELDS
    with links.connect() as conn:
        assert conn.execute(sa.text("SELECT count(*) FROM magic_link_tokens")).scalar_one() == count
    links.dispose()


def test_the_preview_defaults_to_the_households_language_and_says_which_string_to_correct(boss):
    save(boss, greeting=NEW["greeting"])

    body = look(boss).json()

    assert body["language"] == body["preferred_language"] == MINE.guests[0].preferred_language
    keys = {f["name"]: f["key"] for f in body["fields"]}
    assert keys["subject"] == "message.invitation.subject"
    assert keys["greeting"].startswith("invitation_message.") and keys["greeting"].endswith(".greeting")


def test_a_correction_shows_in_the_preview_and_one_older_than_the_english_is_flagged(boss, mine_name):
    save(boss, greeting="Hello {household_name},")
    key = next(f["key"] for f in look(boss).json()["fields"] if f["name"] == "greeting")
    corrected = boss.put(f"/api/staff/translations/{key}/kn", json={"text": "ನಮಸ್ಕಾರ {household_name},"})
    assert corrected.status_code == 200, corrected.text
    assert look(boss, language="kn").json()["text"].startswith(f"ನಮಸ್ಕಾರ {mine_name},")

    save(boss, greeting="Hi {household_name},")

    body = look(boss, language="kn").json()
    assert [f["name"] for f in body["fields"] if f["english_changed"]] == ["greeting"]


@pytest.mark.parametrize("each", [False, True])
def test_the_preview_holds_the_same_card_lines_as_a_real_send(boss, each):
    base = f"/api/households/{MINE.id}/invitation"
    assert boss.put(f"{base}/cards", json={"send_each_ceremony_asset": each}).status_code == 200
    real = boss.get(f"{base}/compose").json()

    assert real["assets"]
    assert look(boss).json()["text"] == real["text"]


def test_a_save_cannot_change_the_wording_under_a_message_being_composed(boss, dev_db, monkeypatch):
    """The message's version names the words in it, so a save waits for the composing transaction."""
    save(boss, greeting="Old {household_name},")
    version = settings(boss)["version"]
    engine = sa.create_engine(dev_db)
    render = translations.render
    savers = []

    def save_meanwhile(conn, key, language, values=None):
        if not savers:
            wording = {**current(boss), "greeting": "New {household_name},"}
            savers.append(threading.Thread(target=boss.put, args=("/api/invitation-message",), kwargs={"json": {"wording": wording}}))
            savers[0].start()
            savers[0].join(timeout=2)
        return render(conn, key, language, values)

    monkeypatch.setattr(translations, "render", save_meanwhile)
    with engine.connect() as conn:
        message = compose_message(conn, MINE.id, "en", "A sender")
        assert savers[0].is_alive()
    savers[0].join(timeout=20)
    engine.dispose()

    assert message.text.startswith("Old ") and message.message_version == version


def test_a_bad_language_is_refused(boss):
    assert look(boss, language="fr").status_code == 422


def test_a_bulk_sample_says_the_new_wording_too(boss, dev_db):
    save(boss, subject="Changed for everyone")

    with sa.create_engine(dev_db).connect() as conn:
        message = compose_message(conn, MINE.id, "en", "A sender")

    assert message.subject == "Changed for everyone"
    assert message.message_version == settings(boss)["version"]


# --- length -------------------------------------------------------------------------------------

# What the Channels take: Telegram's 4096-character message is the smallest limit of the four
# (WhatsApp's is far longer), and Windows hands a mail app a link of at most about 32,000 characters.
MESSAGE_LIMIT = 4096
LINK_LIMIT = 32_000


def test_the_longest_wording_in_tamil_with_every_card_still_fits_every_channel(boss, dev_db):
    limits = {f["name"]: f["max_length"] for f in settings(boss)["fields"]}
    required = {f["name"]: "".join("{%s}" % p for p in f["required"]) for f in settings(boss)["fields"]}
    longest = {name: ("a " * size)[: size - len(required[name])] + required[name] for name, size in limits.items()}
    assert save(boss, **longest).status_code == 200
    # Tamil runs longer than English: half as long again, in Tamil letters.
    for f in look(boss).json()["fields"]:
        size = limits[f["name"]] * 3 // 2
        tamil = ("திருமணம் " * size)[: size - len(required[f["name"]])] + required[f["name"]]
        assert boss.put(f"/api/staff/translations/{f['key']}/ta", json={"text": tamil}).status_code == 200

    # Every Ceremony gets a card, and every Household gets each one separately.
    query(
        dev_db,
        "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes,"
        " original_file_name, uploaded_by, language, shared_by_default)"
        " SELECT gen_random_uuid(), c.id, a.kind, 'card', a.status, 'ceremony-assets/' || gen_random_uuid() || '/invitation-card.png',"
        " a.content_type, a.size_bytes, 'card.png', a.uploaded_by, a.language, true"
        " FROM ceremonies c CROSS JOIN LATERAL (SELECT * FROM ceremony_assets WHERE shared_by_default LIMIT 1) a"
        " WHERE NOT EXISTS (SELECT 1 FROM ceremony_assets x WHERE x.ceremony_id = c.id AND x.shared_by_default) RETURNING 1",
    )
    query(dev_db, "UPDATE households SET send_each_ceremony_asset = true RETURNING 1")

    link = "https://wedding.example.invalid/h#" + "A" * 43
    engine = sa.create_engine(dev_db)
    with engine.connect() as conn:
        households = conn.execute(sa.text("SELECT id FROM households")).scalars().all()
        messages = [
            compose_message(
                conn, h, "ta", "A sender with a fairly long name", link,
                cards=invitation_cards(conn, h, "ta", lambda key: f"https://wedding.example.invalid/{key}").cards,
            )
            for h in households
        ]
    engine.dispose()

    worst = max(messages, key=lambda m: len(m.text))
    assert len(worst.ceremonies) >= 2
    assert worst.text.count("https://wedding.example.invalid/ceremony-assets/") == len(worst.ceremonies)
    assert len(worst.text) <= MESSAGE_LIMIT
    for opened in (
        f"mailto:someone@example.invalid?subject={quote(worst.subject)}&body={quote(worst.text)}",
        f"https://wa.me/919845012345?text={quote(worst.text, safe='')}",
        f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(worst.text, safe='')}",
    ):
        assert len(opened) <= LINK_LIMIT


# --- logs ---------------------------------------------------------------------------------------


def test_logs_carry_the_version_and_ids_and_never_wording_or_household(boss, mine_name, dev_db):
    lines = []
    with logs.watch(lambda line: lines.append(json.dumps(line))):
        version = save(boss, **NEW).json()["version"]
        look(boss, language="ta")
        save(boss, greeting="No placeholder")

    everything = "\n".join(lines)
    assert version in everything
    for secret in ("bless us", "Namaskara", mine_name, name_of(dev_db, KNOWN), PLACEHOLDER):
        assert secret not in everything
