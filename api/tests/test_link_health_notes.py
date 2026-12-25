"""Health Notes on the links, consent at the point of use (Spec 4.1, #210): the consent step
(`GET /api/link/consent-wording/{kind}`), adding, replacing and withdrawing a note with a link
(`PUT` / `DELETE /api/link/guests/{guest_id}/health-note`). Links are write-only for notes."""

import json

import pytest

from conftest import query
from staff_harness import Clock, accept_notice, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import health_notes, logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, staff_id

CAST = build_cast()
HOME = CAST.households[6]  # four Guests
OTHER = CAST.households[1]
GUEST, SECOND = HOME.guests[0], HOME.guests[2]  # adults (guests[1] is a child)
MARKER = "zz-link-note-77aa"
VERSION = health_notes.WORDING_VERSION


@pytest.fixture
def links(client):
    return client.app.state.links


def link(client, household=HOME, guest=None, accept=True):
    token = client.app.state.links.reissue(household=household.id, guest=guest.id if guest else None)
    if accept:
        accept_notice(client, token)
    return token


def get(client, token, path):
    return client.get(path, headers={"X-Link-Token": token})


def body(conditions=("diabetic",), note=MARKER, version=VERSION, language="en"):
    return {"conditions": list(conditions), "note": note, "consent": {"wording_version": version, "language": language}}


def put(client, token, guest_id, payload=None):
    return client.put(f"/api/link/guests/{guest_id}/health-note", headers={"X-Link-Token": token}, json=payload or body())


def delete(client, token, guest_id):
    return client.delete(f"/api/link/guests/{guest_id}/health-note", headers={"X-Link-Token": token})


def shown_to_staff(client, guest_id):
    sign_in_as(client, "super-admin")
    return client.get(f"/api/guests/{guest_id}/health-note")


def consent_rows(db, guest_id):
    return query(
        db,
        "SELECT given_by_guest_id, given_as, given_via, wording_version, language, relayed_by, withdrawn_how, withdrawn_via"
        f" FROM consents WHERE kind = 'health_note' AND subject_guest_id = '{guest_id}' ORDER BY given_at, withdrawn_how NULLS LAST",
    )


# --- The consent step -------------------------------------------------------------------------


def test_the_consent_step_shows_the_catalogued_wording_with_its_version_and_language(client):
    token = link(client)

    shown = get(client, token, f"/api/link/consent-wording/health_note?guest={GUEST.id}&lang=en")

    assert shown.status_code == 200 and shown.headers["Cache-Control"] == "no-store"
    wording = shown.json()
    assert (wording["kind"], wording["version"], wording["language"]) == ("health_note", VERSION, "en")
    text = " ".join(wording["text"])
    for said in (GUEST.name, "every look is recorded", "stored in India", "caterers", "vendors", "AI", "deleted after the wedding", "take it back"):
        assert said in text
    assert "{" not in text


def test_the_consent_step_is_in_the_asked_language_else_the_households(client, dev_db):
    sign_in_as(client, "super-admin")
    for language in ("ta", "kn"):
        corrected = client.put(
            f"/api/staff/translations/consent.health_note.v2.keep/{language}", json={"text": f"{language}-KEEP"}
        )
        assert corrected.status_code == 200, corrected.text
    token = link(client)
    query(dev_db, f"UPDATE households SET preferred_language = 'ta' WHERE id = '{HOME.id}'")
    path = f"/api/link/consent-wording/health_note?guest={GUEST.id}"

    households = get(client, token, path).json()
    asked = get(client, token, f"{path}&lang=kn").json()

    assert households["language"] == "ta" and "ta-KEEP" in households["text"]
    assert asked["language"] == "kn" and "kn-KEEP" in asked["text"]


def test_the_id_proof_wording_is_there_for_the_ticket_that_asks_for_one(client):
    token = link(client)

    shown = get(client, token, f"/api/link/consent-wording/id_proof?guest={GUEST.id}&lang=en").json()

    assert shown["version"] == 1
    text = " ".join(shown["text"])
    assert GUEST.name in text and "Aadhaar" in text and "deleted" in text and "{" not in text


@pytest.mark.parametrize("kind", ["privacy_notice", "guardian", "nothing"])
def test_there_is_no_consent_step_for_other_kinds(client, kind):
    token = link(client)

    assert get(client, token, f"/api/link/consent-wording/{kind}?guest={GUEST.id}").status_code == 404


@pytest.mark.parametrize("guest", ["", "not-a-uuid", "6f0c0b9e-0000-4000-8000-000000000000", str(OTHER.guests[0].id)])
def test_the_consent_step_only_names_a_guest_of_the_link(client, guest):
    token = link(client)

    response = get(client, token, f"/api/link/consent-wording/health_note?guest={guest}")

    assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert OTHER.guests[0].name not in response.text


# --- Adding and replacing ------------------------------------------------------------------------


def test_a_household_link_adds_a_note_with_its_consent_and_hears_nothing_back(client, dev_db):
    token = link(client)

    response = put(client, token, SECOND.id, body(conditions=("high_bp", "other"), language="kn"))

    assert (response.status_code, response.content) == (204, b"")
    assert consent_rows(dev_db, SECOND.id) == [(SECOND.id, "self", "household_link", VERSION, "kn", None, None, None)]
    note = shown_to_staff(client, SECOND.id).json()
    assert (note["conditions"], note["note"], note["on_behalf"], note["entered_by"]) == (["high_bp", "other"], MARKER, False, None)
    assert (note["consent"]["given_by"]["id"], note["consent"]["given_via"], note["consent"]["relayed_by"]) == (str(SECOND.id), "household_link", None)


def test_a_guest_link_adds_that_guests_own_note_only(client, dev_db):
    token = link(client, guest=GUEST)

    assert put(client, token, GUEST.id).status_code == 204
    refused = put(client, token, SECOND.id)

    assert (refused.status_code, refused.json()) == (404, {"error": "link_not_found"})
    assert consent_rows(dev_db, GUEST.id) == [(GUEST.id, "self", "guest_link", VERSION, "en", None, None, None)]
    assert consent_rows(dev_db, SECOND.id) == []


def test_no_note_without_a_consent_in_the_same_request(client, dev_db):
    token = link(client)
    payload = body()
    del payload["consent"]

    response = put(client, token, GUEST.id, payload)

    assert response.status_code == 422 and response.json()["fields"] == {"consent": "consent_required"}
    assert consent_rows(dev_db, GUEST.id) == []


@pytest.mark.parametrize("version", [VERSION - 1, VERSION + 1, str(VERSION), None])
def test_a_stale_wording_is_refused_and_records_nothing(client, dev_db, version):
    token = link(client)

    response = put(client, token, GUEST.id, body(version=version))

    assert (response.status_code, response.json()) == (409, {"error": "wording_changed", "version": VERSION})
    assert consent_rows(dev_db, GUEST.id) == []


@pytest.mark.parametrize("payload, fields", [
    (body(language="fr"), {"consent.language": "unknown_language"}),
    (body(conditions=()), {"conditions": "invalid_conditions"}),
    (body(conditions=("other",), note=""), {"note": "note_required_with_other"}),
    (body(note="x" * 4097), {"note": "note_too_long"}),
])
def test_a_bad_note_is_422_with_codes_and_no_echo(client, dev_db, payload, fields):
    token = link(client)

    response = put(client, token, GUEST.id, payload)

    assert response.status_code == 422 and response.json()["fields"] == fields
    assert MARKER not in response.text and "xxxx" not in response.text
    assert consent_rows(dev_db, GUEST.id) == []


def test_replacing_needs_a_fresh_consent_and_keeps_one_live_note(client, dev_db):
    token = link(client)
    put(client, token, GUEST.id, body(note="first"))

    assert put(client, token, GUEST.id, body(note="second")).status_code == 204

    assert [(r[6], r[7]) for r in consent_rows(dev_db, GUEST.id)] == [("replaced", "household_link"), (None, None)]
    assert shown_to_staff(client, GUEST.id).json()["note"] == "second"


def test_a_minors_health_note_is_refused_on_a_link_until_there_is_guardian_consent(client, dev_db):
    token = link(client)
    query(dev_db, f"UPDATE guests SET stated_age = 9, birth_date = NULL WHERE id = '{SECOND.id}'")

    for response in (put(client, token, SECOND.id), get(client, token, f"/api/link/consent-wording/health_note?guest={SECOND.id}")):
        assert (response.status_code, response.json()) == (409, {"error": "consent_required", "kind": "guardian"})
    assert consent_rows(dev_db, SECOND.id) == []


@pytest.mark.parametrize("guest", [OTHER.guests[0].id, "6f0c0b9e-0000-4000-8000-000000000000", "nonsense"])
def test_another_households_guest_is_like_one_that_is_not_there(client, dev_db, guest):
    token = link(client)

    for response in (put(client, token, guest), delete(client, token, guest)):
        assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert consent_rows(dev_db, OTHER.guests[0].id)[-1][6] is None  # the other's seeded note is untouched


def test_nothing_is_taken_before_the_privacy_notice(client, dev_db):
    token = link(client, household=CAST.households[7], accept=False)  # seeded without the notice

    guest = CAST.households[7].guests[0]
    for response in (put(client, token, guest.id), delete(client, token, guest.id)):
        assert response.status_code == 409 and response.json()["error"] == "privacy_notice_required"
    assert consent_rows(dev_db, guest.id) == []


# --- Withdrawing from the form ---------------------------------------------------------------------


def test_withdrawing_deletes_the_note_at_once_and_records_the_link(client, dev_db):
    token = link(client, guest=GUEST)
    put(client, token, GUEST.id)

    response = delete(client, token, GUEST.id)

    assert (response.status_code, response.content) == (204, b"")
    assert consent_rows(dev_db, GUEST.id)[0][6:] == ("withdrawn", "guest_link")
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{GUEST.id}'") == [(0,)]
    assert shown_to_staff(client, GUEST.id).status_code == 404


def test_delete_answers_the_same_with_or_without_a_note(client):
    token = link(client)

    assert delete(client, token, GUEST.id).status_code == 204
    assert delete(client, token, GUEST.id).status_code == 204


def test_a_household_link_may_withdraw_a_minors_note(client, dev_db):
    token = link(client)
    put(client, token, SECOND.id)
    query(dev_db, f"UPDATE guests SET stated_age = 9, birth_date = NULL WHERE id = '{SECOND.id}'")

    assert delete(client, token, SECOND.id).status_code == 204
    assert consent_rows(dev_db, SECOND.id)[0][6] == "withdrawn"


# --- What a link and a log may show ----------------------------------------------------------------


def test_no_link_answer_and_no_log_line_carries_the_note_or_the_wording(client):
    token = link(client)
    with logs.capture() as lines:
        put(client, token, GUEST.id, body(conditions=("high_bp", "other")))
        answers = [
            get(client, token, path).text
            for path in ("/api/link", "/api/link/home", "/api/link/rsvp", "/api/link/consents",
                         f"/api/link/consent-wording/health_note?guest={GUEST.id}")
        ]
        delete(client, token, GUEST.id)

    assert all(MARKER not in text and "high_bp" not in text for text in answers)
    written = json.dumps(list(lines))
    assert "health note entered" in written and str(GUEST.id) in written
    for never in (MARKER, "high_bp", "every look is recorded", GUEST.name, KNOWN_SEED_GUEST["name"], HOME.family_name, token):
        assert never not in written


def test_the_staff_wording_is_the_same_version_and_names_the_guest_as_you(client):
    sign_in_as(client, "super-admin")

    staff = client.get("/api/health-notes/consent-wording").json()

    assert (staff["key"], staff["version"]) == ("health_note", VERSION)
    assert "AI" in staff["text"] and "{" not in staff["text"]
