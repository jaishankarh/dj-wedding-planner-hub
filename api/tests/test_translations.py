"""The translation layer's root (Spec 4.2, #164): the Catalogue, the public bundle, `text()` and `render()`,
English fallback string by string. Through the HTTP API and the store's interface, against a real PostgreSQL."""

import json

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from staff_harness import client, clock, dev_db, make_client  # noqa: F401
from wedding_api import logs, translations
from wedding_api.app import create_app
from wedding_api.route_policy import PUBLIC
from wedding_api.seed_data import KNOWN_SEED_STAFF


def engine_for(url):
    return sa.create_engine(url.replace("postgresql://", "postgresql+psycopg://", 1))


@pytest.fixture
def db(dev_db):
    engine = engine_for(dev_db)
    yield engine
    engine.dispose()


def machine(db, key, language, text, english=None):
    """What the catalogue sync (#165) writes: machine text made from the current English."""
    with db.begin() as conn:
        translations.save_machine(conn, key, language, text, english)


# ---- The Catalogue and its lint ----------------------------------------------------------------


def test_the_catalogue_in_the_repository_passes_its_lint():
    assert translations.lint_catalogue(translations.CATALOGUE_PATH.read_text()) == []


def test_every_catalogue_entry_has_english_and_a_context_note():
    entries = translations.catalogue()

    assert entries, "the catalogue is empty"
    assert all(entry.english and entry.note for entry in entries.values())


@pytest.mark.parametrize(
    "source, problem",
    [
        ('{"a.b": {"en": "x", "note": "n"}, "a.b": {"en": "y", "note": "n"}}', "a.b: duplicate key"),
        ('{"a.b": {"en": "Hi {Guest}", "note": "n"}}', "a.b: malformed placeholder"),
        ('{"a.b": {"en": "Hi { name}", "note": "n"}}', "a.b: malformed placeholder"),
        ('{"a.b": {"en": "Hi {name", "note": "n"}}', "a.b: malformed placeholder"),
        ('{"a.b": {"en": "Hi name}", "note": "n"}}', "a.b: malformed placeholder"),
        ('{"a.b": {"en": "Hi", "note": ""}}', "a.b: context note missing"),
        ('{"a.b": {"en": "", "note": "n"}}', "a.b: English text missing"),
        ('{"Ab": {"en": "Hi", "note": "n"}}', "Ab: key must be dotted lowercase"),
        ('{"a.b": {"en": "Hi", "note": "n", "legal": "yes"}}', "a.b: legal must be true or false"),
        ('{"a.b": {"en": "Hi", "note": "n", "colour": "red"}}', "a.b: unknown field colour"),
    ],
)
def test_the_lint_names_each_problem(source, problem):
    assert problem in "\n".join(translations.lint_catalogue(source))


def test_placeholders_are_read_from_the_english_text():
    assert translations.placeholders("Hi {guest_name}, see you at {ceremony} ({guest_name})") == ("ceremony", "guest_name")


# ---- GET /api/translations/{language} ----------------------------------------------------------


def test_the_bundle_route_is_a_declared_public_route():
    assert ("GET", "/api/translations/{language}") in PUBLIC


def test_before_anything_is_translated_the_bundle_is_empty_so_pages_show_english(client):
    response = client.get("/api/translations/kn")

    assert response.status_code == 200 and response.json() == {}


def test_the_english_bundle_is_the_catalogue(client):
    body = client.get("/api/translations/en").json()

    assert body == {key: entry.english for key, entry in translations.catalogue().items()}


@pytest.mark.parametrize("language", ["fr", "KN", "english", "xx"])
def test_an_unknown_language_is_404(client, language):
    response = client.get(f"/api/translations/{language}")

    assert response.status_code == 404 and response.json() == {"error": "unknown_language"}


def test_machine_text_made_from_older_english_is_not_served(client, db):
    machine(db, "rsvp.attending", "kn", "ಬರುತ್ತೇನೆ", english="Coming")

    assert client.get("/api/translations/kn").json() == {}


def test_the_bundle_serves_machine_text_per_key_and_omits_missing_ones(client, db):
    machine(db, "rsvp.attending", "ta", "கலந்துகொள்கிறேன்")

    assert client.get("/api/translations/ta").json() == {"rsvp.attending": "கலந்துகொள்கிறேன்"}
    assert client.get("/api/translations/kn").json() == {}


def test_a_translation_that_lost_a_placeholder_is_left_out_of_the_bundle(client, db):
    machine(db, "guest.preview.greeting", "hi", "नमस्ते!")  # {guest_name} dropped

    assert "guest.preview.greeting" not in client.get("/api/translations/hi").json()


def test_a_key_no_longer_in_the_catalogue_is_not_served(client, db):
    machine(db, "retired.key", "kn", "ಹಳೆಯ", english="Old")

    assert "retired.key" not in client.get("/api/translations/kn").json()


def test_the_bundle_has_an_etag_and_is_never_cached_like_every_api_response(client, db):
    machine(db, "rsvp.save", "kn", "ಉಳಿಸಿ")
    first = client.get("/api/translations/kn")

    assert first.headers["cache-control"] == "no-store"
    etag = first.headers["etag"]
    again = client.get("/api/translations/kn", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.content == b""

    machine(db, "rsvp.attending", "kn", "ಬರುತ್ತೇನೆ")
    changed = client.get("/api/translations/kn", headers={"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["etag"] != etag


def test_the_bundle_holds_no_staff_or_seed_names(client):
    for language in translations.LANGUAGES:
        text = client.get(f"/api/translations/{language}").text
        assert KNOWN_SEED_STAFF["name"] not in text and KNOWN_SEED_STAFF["email"] not in text


# ---- text() and render() -----------------------------------------------------------------------


def test_text_is_english_when_nothing_is_translated(db):
    with db.connect() as conn:
        assert translations.text(conn, "rsvp.attending", "kn") == "Attending"


def test_text_is_the_translation_when_there_is_one(db):
    machine(db, "rsvp.attending", "kn", "ಬರುತ್ತೇನೆ")

    with db.connect() as conn:
        assert translations.text(conn, "rsvp.attending", "kn") == "ಬರುತ್ತೇನೆ"
        assert translations.text(conn, "rsvp.attending", "en") == "Attending"
        assert translations.text(conn, "rsvp.attending", "ta") == "Attending"


def test_an_unknown_language_falls_back_to_english(db):
    with db.connect() as conn:
        assert translations.text(conn, "rsvp.attending", "fr") == "Attending"
        assert translations.text(conn, "rsvp.attending", None) == "Attending"


def test_an_unknown_key_is_a_programming_error(db):
    with db.connect() as conn, pytest.raises(translations.UnknownKey):
        translations.text(conn, "no.such.key", "kn")


def test_render_fills_placeholders_after_choosing_the_text(db):
    machine(db, "message.one_time_code.subject", "kn", "ಮದುವೆಗೆ ನಿಮ್ಮ ಕೋಡ್: {code}")

    with db.connect() as conn:
        assert translations.render(conn, "message.one_time_code.subject", "kn", {"code": "123456"}) == (
            "ಮದುವೆಗೆ ನಿಮ್ಮ ಕೋಡ್: 123456"
        )


def test_render_never_fills_a_value_into_a_value(db):
    with db.connect() as conn:
        text = translations.render(
            conn, "guest.preview.invited", "en", {"ceremony": "{date}", "date": "14 Feb"}
        )

    assert text == "You are invited to {date} on 14 Feb."


def test_render_with_a_missing_value_does_not_throw(db):
    with db.connect() as conn:
        assert translations.render(conn, "guest.preview.greeting", "en", {}) == "Namaste, !"


def test_render_uses_english_when_the_translation_lost_a_placeholder(db):
    machine(db, "message.one_time_code.subject", "ta", "திருமணத்துக்கான உங்கள் குறியீடு")

    with db.connect() as conn:
        assert translations.render(conn, "message.one_time_code.subject", "ta", {"code": "654321"}) == (
            "Your code for the wedding: 654321"
        )


def test_render_message_gives_subject_and_body_in_the_language(db):
    machine(db, "message.one_time_code.body", "hi", "आपका कोड {code} है। यह {minutes} मिनट तक चलेगा।")

    with db.connect() as conn:
        message = translations.render_message(conn, "one_time_code", "hi", {"code": "111222", "minutes": 15})

    assert message.subject == "Your code for the wedding: 111222"  # not yet translated: English
    assert message.body == "आपका कोड 111222 है। यह 15 मिनट तक चलेगा।"


def test_render_logs_no_text_and_no_values(db):
    machine(db, "guest.preview.greeting", "kn", "ನಮಸ್ಕಾರ")  # lost {guest_name}: falls back, and says so

    with logs.capture() as lines, db.connect() as conn:
        translations.render(conn, "guest.preview.greeting", "kn", {"guest_name": "Secretname Testperson"})
        translations.render(conn, "guest.preview.invited", "kn", {})

    text = json.dumps(lines, ensure_ascii=False)
    assert "Secretname" not in text and "ನಮಸ್ಕಾರ" not in text and "Namaste" not in text
    assert any(line["event"] == "translation fallback" and line.get("key") == "guest.preview.greeting" for line in lines)  # the key and language only


def test_the_bundle_works_without_a_signed_in_person(dev_db, clock):
    with TestClient(create_app(clock=clock), base_url="https://testserver") as anonymous:
        assert anonymous.get("/api/translations/hi").status_code == 200
