"""Health Notes through the HTTP API (Spec 2.4: #150 entering, consent first; #153 showing, every view
logged; #156 withdrawing). Signed-in seed staff against a real PostgreSQL with the seed wedding and the
fake sealer; nothing here reads the tables. ADR-023's rules: a note only with its Consent, entering
never reveals, no marker for anyone without View Health Notes, ids only in log lines."""

import json

import pytest

from staff_harness import no_enter_rsvps_by_default, client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.health_notes import WORDING_VERSION
from wedding_api.route_policy import FORBIDDEN_BODY
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

MARKER = "zz-api-health-marker-41c9"
CAST = build_cast()
PROPOSERS = household_proposers(CAST)
KNOWN = CAST.households[0]  # the Known Seed Guest's Household, accepted under inviter-1
KNOWN_GUEST = next(g for g in KNOWN.guests if g.key == KNOWN_SEED_GUEST["key"])
OWN = next(h for h in CAST.households[:-1] if PROPOSERS[h.key] == "inviter-2" and len(h.guests) < 5)  # inviter-2's Circle
NOT_FOUND = {"error": "not_found"}


@pytest.fixture
def who(make_client, dev_db):
    no_enter_rsvps_by_default(dev_db)  # this file tests the gate; grants give it
    clients = {}

    def get(key):
        if key not in clients:
            c = make_client()
            if key is not None:
                sign_in_as(c, key)
            clients[key] = c
        return clients[key]

    return get


def grant(who, key, permission):
    made = who("super-admin").post(f"/api/access/people/{staff_id(key)}/grants", json={"permission": permission})
    assert made.status_code in (200, 201), made.text
    return made.json()["id"]


def revoke(who, grant_id):
    assert who("super-admin").post(f"/api/access/grants/{grant_id}/revoke", json={}).status_code == 200


@pytest.fixture
def enterers(who):
    """admin-1 and inviter-2 hold Enter RSVPs (granted, whatever the Role default)."""
    grant(who, "admin-1", "enter_rsvps")
    grant(who, "inviter-2", "enter_rsvps")
    return who


def guests_of(who, household):
    """The Household's Guests as the Super Admin's Household page shows them (with Age Groups)."""
    found = who("super-admin").get(f"/api/households/{household.id}")
    assert found.status_code == 200, found.text
    return found.json()["guests"]


def adult(who, household):
    return next(g for g in guests_of(who, household) if g["age_group"] == "adult")


def household_with_a_minor(who):
    for household in CAST.households[:-1]:
        guests = guests_of(who, household)
        minors = [g for g in guests if g["age_group"] != "adult"]
        adults = [g for g in guests if g["age_group"] == "adult"]
        if minors and adults:
            return household, minors[0], adults[0]
    raise AssertionError("the seed wedding has no Household with a minor and an adult")


def body(given_by, as_="self", conditions=("diabetic",), note=MARKER, version=WORDING_VERSION):
    return {
        "conditions": list(conditions), "note": note,
        "consent": {"given_by_guest_id": str(given_by), "as": as_, "wording_version": version},
    }


def put(client, guest_id, payload):
    return client.put(f"/api/guests/{guest_id}/health-note", json=payload)


def enter_for(client, guest_id, **kw):
    response = put(client, guest_id, body(guest_id, **kw))
    assert response.status_code == 204, response.text
    return response


# --- The consent wording ------------------------------------------------------------------------


def test_the_consent_wording_has_a_version_and_says_what_the_note_is_for(enterers):
    wording = enterers("admin-1").get("/api/health-notes/consent-wording")

    assert wording.status_code == 200
    assert wording.json()["version"] == WORDING_VERSION
    text = wording.json()["text"]
    assert all(words in text for words in ("India", "deleted after the wedding", "take it back", "every look is recorded"))


def test_the_consent_wording_needs_enter_rsvps(who):
    assert who("coordinator-1").get("/api/health-notes/consent-wording").json() == FORBIDDEN_BODY
    assert who(None).get("/api/health-notes/consent-wording").status_code == 401


# --- Entering, consent first (#150) -------------------------------------------------------------


def test_an_admin_records_a_note_with_the_guests_own_consent_and_gets_nothing_back(enterers):
    guest = adult(enterers, KNOWN)

    response = put(enterers("admin-1"), guest["id"], body(guest["id"], conditions=("high_bp", "other")))

    assert response.status_code == 204 and response.content == b""
    shown = enterers("super-admin").get(f"/api/guests/{guest['id']}/health-note").json()
    assert (shown["conditions"], shown["note"], shown["on_behalf"]) == (["high_bp", "other"], MARKER, True)
    consent = shown["consent"]
    assert (consent["given_by"]["id"], consent["given_as"], consent["given_via"]) == (guest["id"], "self", "staff_on_behalf")
    assert (consent["relayed_by"]["id"], consent["wording_version"]) == (str(staff_id("admin-1")), WORDING_VERSION)


def test_no_note_without_a_consent_in_the_same_request(enterers):
    guest = adult(enterers, KNOWN)
    payload = body(guest["id"])
    del payload["consent"]

    response = put(enterers("admin-1"), guest["id"], payload)

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_request", "fields": {"consent": "consent_required"}}
    assert enterers("super-admin").get(f"/api/guests/{guest['id']}/health-note").status_code == 404


@pytest.mark.parametrize("version", [WORDING_VERSION - 1, WORDING_VERSION + 1, "1", None])
def test_a_stale_or_wrong_wording_version_is_refused(enterers, version):
    guest = adult(enterers, KNOWN)

    response = put(enterers("admin-1"), guest["id"], body(guest["id"], version=version))

    assert response.status_code == 422
    assert response.json()["fields"] == {"consent.wording_version": "stale_wording"}


def test_a_minor_cannot_consent_for_themself_and_an_adult_of_the_household_consents_as_guardian(enterers):
    household, minor, parent = household_with_a_minor(enterers)
    admin = enterers("admin-1")

    refused = put(admin, minor["id"], body(minor["id"], as_="self"))
    accepted = put(admin, minor["id"], body(parent["id"], as_="guardian"))

    assert refused.status_code == 422 and refused.json()["fields"] == {"consent.as": "minor_needs_guardian"}
    assert accepted.status_code == 204, accepted.text
    consent = enterers("super-admin").get(f"/api/guests/{minor['id']}/health-note").json()["consent"]
    assert (consent["given_by"]["id"], consent["given_as"]) == (parent["id"], "guardian")


def test_a_guardian_must_be_an_adult_of_the_same_household(enterers):
    household, minor, parent = household_with_a_minor(enterers)
    stranger = adult(enterers, next(h for h in CAST.households[:-1] if h.id != household.id))
    admin = enterers("admin-1")

    for given_by in (stranger["id"], minor["id"]):
        response = put(admin, minor["id"], body(given_by, as_="guardian"))
        assert response.status_code == 422
        assert response.json()["fields"] == {"consent.given_by_guest_id": "invalid_guardian"}


def test_an_adult_gives_their_own_consent_not_someone_elses(enterers):
    guests = next(
        adults for h in CAST.households[:-1]
        if len(adults := [g for g in guests_of(enterers, h) if g["age_group"] == "adult"]) >= 2
    )
    admin = enterers("admin-1")

    by_other = put(admin, guests[0]["id"], body(guests[1]["id"], as_="self"))
    as_guardian = put(admin, guests[0]["id"], body(guests[1]["id"], as_="guardian"))

    assert by_other.json()["fields"] == {"consent.given_by_guest_id": "self_must_be_the_guest"}
    assert as_guardian.json()["fields"] == {"consent.as": "adult_consents_for_themself"}


@pytest.mark.parametrize(
    ("conditions", "note", "field", "code"),
    [([], "x", "conditions", "invalid_conditions"), (["other"], " ", "note", "note_required_with_other"),
     (["diabetic"], "x" * 4097, "note", "note_too_long")],
)
def test_a_bad_note_is_refused_without_echoing_it(enterers, conditions, note, field, code):
    guest = adult(enterers, KNOWN)

    response = put(enterers("admin-1"), guest["id"], body(guest["id"], conditions=conditions, note=note))

    assert response.status_code == 422 and response.json()["fields"] == {field: code}
    assert "xxxx" not in response.text


def test_replacing_a_note_needs_a_fresh_consent_and_keeps_one_live_note(enterers):
    guest = adult(enterers, KNOWN)
    enter_for(enterers("admin-1"), guest["id"], note="first")

    enter_for(enterers("admin-1"), guest["id"], note="second")

    assert enterers("super-admin").get(f"/api/guests/{guest['id']}/health-note").json()["note"] == "second"


def test_without_enter_rsvps_entering_is_refused(who):
    guest = KNOWN.guests[0]
    for key in ("coordinator-1", "inviter-2"):
        assert put(who(key), guest.id, body(guest.id)).json() == FORBIDDEN_BODY
    assert put(who(None), guest.id, body(guest.id)).status_code == 401


def test_an_inviter_enters_only_for_households_in_their_circle_refused_like_a_guest_that_isnt_there(enterers):
    inviter = enterers("inviter-2")
    own = adult(enterers, OWN)

    assert put(inviter, own["id"], body(own["id"])).status_code == 204
    outside = put(inviter, KNOWN_GUEST.id, body(KNOWN_GUEST.id))
    unknown = put(inviter, "00000000-0000-0000-0000-000000000000", body(KNOWN_GUEST.id))
    assert (outside.status_code, outside.json()) == (404, NOT_FOUND) == (unknown.status_code, unknown.json())
    assert enterers("super-admin").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").status_code == 404


def test_guest_responses_are_byte_identical_with_and_without_a_note(enterers):
    admin, inviter = enterers("admin-1"), enterers("inviter-2")
    own = adult(enterers, OWN)
    before = (admin.get(f"/api/households/{OWN.id}").text, inviter.get(f"/api/circle/{OWN.id}").text)

    enter_for(admin, own["id"])

    after = (admin.get(f"/api/households/{OWN.id}").text, inviter.get(f"/api/circle/{OWN.id}").text)
    assert after == before
    assert MARKER not in "".join(after)


def test_conditions_and_notes_never_reach_a_log_line(enterers):
    lines = []
    with logs.watch(lines.append):
        enter_for(enterers("admin-1"), KNOWN_GUEST.id, conditions=("diabetic", "high_bp"))
        enterers("super-admin").get(f"/api/guests/{KNOWN_GUEST.id}/health-note")
        enterers("super-admin").get("/api/health-notes")
        enterers("admin-1").delete(f"/api/guests/{KNOWN_GUEST.id}/health-note")
    text = json.dumps(lines).lower()
    assert lines  # the requests were logged, by id
    assert MARKER not in text and "high_bp" not in text and "diabetic" not in text
    assert KNOWN_SEED_GUEST["name"].lower() not in text


# --- Showing, every view logged (#153) ----------------------------------------------------------


def test_a_holder_taps_show_and_the_view_is_logged_with_who_when_and_where(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    coordinator = enterers("coordinator-2")  # the seed grants View Health Notes (and Reach every Household)

    shown = coordinator.get(f"/api/guests/{KNOWN_GUEST.id}/health-note")

    assert shown.status_code == 200 and shown.json()["note"] == MARKER
    assert shown.json()["guest"]["name"] == KNOWN_GUEST.name
    log = enterers("super-admin").get("/api/health-notes/views", params={"guest": str(KNOWN_GUEST.id)}).json()["views"]
    assert [(v["viewer_id"], v["via"]) for v in log] == [(str(staff_id("coordinator-2")), "guest_page")]


def test_show_answers_404_when_there_is_no_note_and_logs_nothing(enterers):
    assert enterers("coordinator-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == NOT_FOUND
    assert enterers("super-admin").get("/api/health-notes/views").json()["views"] == []


def test_without_view_health_notes_show_and_the_list_are_refused_even_for_the_enterer(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    for key in ("admin-1", "inviter-2", "coordinator-1"):
        assert enterers(key).get(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == FORBIDDEN_BODY
        assert enterers(key).get("/api/health-notes").json() == FORBIDDEN_BODY
    assert enterers(None).get(f"/api/guests/{KNOWN_GUEST.id}/health-note").status_code == 401
    assert enterers(None).get("/api/health-notes").status_code == 401


def test_the_list_shows_guest_household_conditions_and_note_and_logs_one_view_per_note(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    other = adult(enterers, OWN)
    enter_for(enterers("admin-1"), other["id"], note="another note")
    boss = enterers("super-admin")
    already = {n["guest"]["id"] for n in boss.get("/api/health-notes").json()["notes"]}  # seed notes too
    views_before = len(boss.get("/api/health-notes/views").json()["views"])

    listed = enterers("coordinator-2").get("/api/health-notes").json()["notes"]

    assert {n["guest"]["id"] for n in listed} == already
    row = next(n for n in listed if n["guest"]["id"] == str(KNOWN_GUEST.id))
    assert (row["household"]["id"], row["conditions"], row["note"]) == (str(KNOWN.id), ["diabetic"], MARKER)
    log = boss.get("/api/health-notes/views").json()["views"]
    assert len(log) == views_before + len(listed)
    assert {v["via"] for v in log[: len(listed)]} == {"list"}


def test_an_inviter_holding_view_health_notes_sees_only_their_circle(enterers):
    grant(enterers, "inviter-2", "view_health_notes")
    own = adult(enterers, OWN)
    enter_for(enterers("admin-1"), own["id"])
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    inviter = enterers("inviter-2")

    listed = inviter.get("/api/health-notes").json()["notes"]

    assert {n["household"]["id"] for n in listed} == {str(OWN.id)}
    assert inviter.get(f"/api/guests/{own['id']}/health-note").status_code == 200
    assert inviter.get(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == NOT_FOUND


def test_revoking_view_health_notes_applies_on_the_next_request(enterers):
    granted = grant(enterers, "admin-2", "view_health_notes")
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    assert enterers("admin-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").status_code == 200

    revoke(enterers, granted)

    assert enterers("admin-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == FORBIDDEN_BODY


def test_the_view_log_is_the_super_admins_only_and_filters_by_viewer_and_guest(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    enterers("coordinator-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note")
    enterers("super-admin").get(f"/api/guests/{KNOWN_GUEST.id}/health-note")
    boss = enterers("super-admin")

    mine = boss.get("/api/health-notes/views", params={"viewer": str(staff_id("super-admin"))}).json()["views"]
    theirs = boss.get("/api/health-notes/views", params={"viewer": str(staff_id("coordinator-2"))}).json()["views"]

    assert [v["viewer_name"] for v in mine] == [enterers("super-admin").get("/api/auth/me").json()["name"]]
    assert len(theirs) == 1 and theirs[0]["guest_name"] == KNOWN_GUEST.name
    assert boss.get("/api/health-notes/views", params={"guest": "nope"}).status_code == 422
    for key in ("admin-1", "coordinator-1"):
        assert enterers(key).get("/api/health-notes/views").json() == FORBIDDEN_BODY
    assert enterers(None).get("/api/health-notes/views").status_code == 401


# --- Withdrawing (#156) -------------------------------------------------------------------------


def test_withdrawing_deletes_the_note_keeps_the_view_log_and_answers_the_same_with_or_without_one(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)
    enterers("coordinator-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note")
    admin = enterers("admin-1")

    first = admin.delete(f"/api/guests/{KNOWN_GUEST.id}/health-note")
    second = admin.delete(f"/api/guests/{KNOWN_GUEST.id}/health-note")

    assert (first.status_code, first.content) == (second.status_code, second.content) == (204, b"")
    assert enterers("coordinator-2").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == NOT_FOUND
    assert len(enterers("super-admin").get("/api/health-notes/views", params={"guest": str(KNOWN_GUEST.id)}).json()["views"]) == 1


def test_withdrawing_needs_enter_rsvps_and_the_household_in_reach(enterers):
    enter_for(enterers("admin-1"), KNOWN_GUEST.id)

    assert enterers("coordinator-1").delete(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == FORBIDDEN_BODY
    assert enterers("inviter-2").delete(f"/api/guests/{KNOWN_GUEST.id}/health-note").json() == NOT_FOUND
    assert enterers(None).delete(f"/api/guests/{KNOWN_GUEST.id}/health-note").status_code == 401
    assert enterers("super-admin").get(f"/api/guests/{KNOWN_GUEST.id}/health-note").status_code == 200  # untouched
