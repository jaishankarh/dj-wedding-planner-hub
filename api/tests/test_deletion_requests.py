"""Delete our details (Spec 4.1, #212): a Household Link asks and cancels, the Super Admin is told and
keeps the Deletion Requests (lists, logs one that came another way, closes one without erasing).
Nothing here erases anything; that is Erasure (#213)."""

import json

import pytest

from staff_harness import Clock, clock, client, dev_db, make_client, outbox, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_STAFF, build_cast

CAST = build_cast()
HOME = CAST.households[0]  # the Known Seed Guest's
SEEDED = CAST.households[5]  # seeded with an open Deletion Request
FRESH = CAST.households[7]  # seeded without a Privacy Notice Consent
BOSS = KNOWN_SEED_STAFF["email"]


@pytest.fixture
def links(client):
    return client.app.state.links


@pytest.fixture
def boss(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")
    return boss


def ask(client, token):
    return client.post("/api/link/deletion-request", headers={"X-Link-Token": token})


def cancel(client, token):
    return client.delete("/api/link/deletion-request", headers={"X-Link-Token": token})


def link(client, token):
    return client.get("/api/link", headers={"X-Link-Token": token}).json()


def listed(boss, household=HOME):
    found = boss.get("/api/deletion-requests").json()["requests"]
    return [r for r in found if r["household"]["id"] == str(household.id)]


def deletion_mail(boss):
    return [m for m in outbox(boss, BOSS) if "delet" in m["subject"].lower()]


# --- The Household Link ---------------------------------------------------------------------


def test_a_household_link_asks_sees_it_waiting_and_cancels(client, links, clock, boss):
    token = links.issue(household=HOME.id)
    assert link(client, token) == {"kind": "household"}

    asked = ask(client, token)

    assert (asked.status_code, asked.json()) == (201, {"deletion_requested_at": "2027-01-04T09:00:00+00:00"})
    assert link(client, token) == {"kind": "household", "deletion_requested_at": "2027-01-04T09:00:00+00:00"}
    assert [(r["status"], r["via"], r["age_days"]) for r in listed(boss)] == [("requested", "household_link", 0)]

    clock.advance(days=2)
    assert cancel(client, token).status_code == 204

    assert link(client, token) == {"kind": "household"}
    (row,) = listed(boss)
    assert (row["status"], row["decided_at"], row["decided_by"]) == ("cancelled", "2027-01-06T09:00:00+00:00", None)


def test_a_second_request_while_one_is_open_is_refused(client, links, boss):
    token = links.issue(household=HOME.id)
    assert ask(client, token).status_code == 201

    again = ask(client, token)

    assert (again.status_code, again.json()) == (409, {"error": "already_requested"})
    assert len(listed(boss)) == 1 and len(deletion_mail(boss)) == 1


def test_after_cancelling_the_household_may_ask_again_and_cancelling_nothing_is_harmless(client, links, boss):
    token = links.issue(household=HOME.id)
    assert cancel(client, token).status_code == 204
    assert listed(boss) == []

    ask(client, token), cancel(client, token)

    assert ask(client, token).status_code == 201
    assert sorted(r["status"] for r in listed(boss)) == ["cancelled", "requested"]


def test_a_guest_link_can_neither_ask_nor_cancel_nor_see_it(client, links, boss):
    guest_token = links.issue(household=HOME.id, guest=HOME.guests[0].id)

    refused = [ask(client, guest_token), cancel(client, guest_token)]

    assert [(r.status_code, r.json()) for r in refused] == [(403, {"error": "household_link_only"})] * 2
    assert listed(boss) == []
    ask(client, links.issue(household=HOME.id))
    assert link(client, guest_token) == {"kind": "guest"}


def test_it_is_behind_the_privacy_gate(client, links, boss):
    token = links.issue(household=FRESH.id)

    assert ask(client, token).status_code == 409
    assert cancel(client, token).status_code == 409
    assert listed(boss, FRESH) == []


# --- The email ------------------------------------------------------------------------------


def test_the_super_admin_is_emailed_at_once_with_no_name_and_a_link_to_the_screen(client, links, boss):
    ask(client, links.issue(household=HOME.id))

    (mail,) = deletion_mail(boss)
    assert mail["subject"] == "A Household has asked for its details to be deleted"
    assert "/deletion-requests" in mail["text"]
    said = (mail["subject"] + mail["text"]).lower()
    for name in [HOME.family_name, *(g.name for g in HOME.guests)]:
        assert name.lower() not in said


# --- The Deletion Requests screen -----------------------------------------------------------


def log_one(boss, household, via="phone"):
    return boss.post("/api/deletion-requests", json={"household_id": str(household.id), "via": via})


@pytest.mark.parametrize("via", ["phone", "family_mailbox", "in_person"])
def test_the_super_admin_logs_one_that_came_another_way(client, links, boss, via):
    logged = log_one(boss, HOME, via)

    assert logged.status_code == 201
    assert (logged.json()["via"], logged.json()["status"]) == (via, "requested")
    assert listed(boss) == [logged.json()]
    assert deletion_mail(boss) == []  # they logged it: nothing to tell them
    token = links.issue(household=HOME.id)
    assert link(client, token)["deletion_requested_at"] == logged.json()["requested_at"]


def test_logging_is_refused_for_a_household_that_is_not_there_or_already_waiting(boss):
    assert log_one(boss, SEEDED).json() == {"error": "already_requested"}
    missing = boss.post("/api/deletion-requests", json={"household_id": "00000000-0000-0000-0000-000000000000", "via": "phone"})
    assert (missing.status_code, missing.json()) == (404, {"error": "not_found"})


@pytest.mark.parametrize("body", [None, {}, {"household_id": "x", "via": "phone"}, {"via": "phone"},
                                  {"household_id": str(HOME.id), "via": "household_link"},
                                  {"household_id": str(HOME.id), "via": "pigeon"}])
def test_a_badly_formed_log_entry_is_refused(boss, body):
    assert boss.post("/api/deletion-requests", json=body).status_code in (404, 422)
    assert listed(boss) == []


def test_closing_records_who_when_and_the_note_and_erases_nothing(client, links, clock, boss):
    token = links.issue(household=HOME.id)
    ask(client, token)
    request = listed(boss)[0]
    clock.advance(days=3)

    closed = boss.post(f"/api/deletion-requests/{request['id']}/close", json={"note": "  Only one Guest to be removed.  "})

    assert closed.status_code == 200
    assert listed(boss) == [closed.json()]
    assert {k: closed.json()[k] for k in ("status", "decided_at", "decided_by", "note", "age_days")} == {
        "status": "closed", "decided_at": "2027-01-07T09:00:00+00:00", "decided_by": KNOWN_SEED_STAFF["name"],
        "note": "Only one Guest to be removed.", "age_days": 3,
    }
    assert link(client, token) == {"kind": "household"}
    assert client.get("/api/link/home", headers={"X-Link-Token": token}).status_code == 200


def test_closing_needs_a_note_and_an_open_request(boss):
    request = listed(boss, SEEDED)[0]
    path = f"/api/deletion-requests/{request['id']}/close"

    for body in (None, {}, {"note": "   "}, {"note": 4}, {"note": "x" * 501}):
        assert boss.post(path, json=body).status_code == 422
    assert boss.post(path, json={"note": "Withdrawn by phone."}).status_code == 200
    again = boss.post(path, json={"note": "Again."})
    assert (again.status_code, again.json()) == (409, {"error": "not_open"})
    assert boss.post("/api/deletion-requests/nonsense/close", json={"note": "x"}).status_code == 404


def test_the_super_admin_finds_the_household_to_log(boss):
    found = boss.get("/api/deletion-requests/households", params={"q": "testwani"}).json()["households"]

    assert str(HOME.id) in [h["id"] for h in found]
    assert boss.get("/api/deletion-requests/households", params={"q": " "}).json() == {"households": []}


STAFF_ROUTES = [
    ("GET", "/api/deletion-requests", None),
    ("GET", "/api/deletion-requests/households?q=a", None),
    ("POST", "/api/deletion-requests", {"household_id": str(HOME.id), "via": "phone"}),
    ("POST", "/api/deletion-requests/{id}/close", {"note": "x"}),
]


@pytest.mark.parametrize("who", ["admin-1", "inviter-1", "coordinator-1", None])
def test_only_the_super_admin_lists_logs_and_closes(make_client, boss, who):
    request = listed(boss, SEEDED)[0]
    person = make_client()
    if who:
        sign_in_as(person, who)

    for method, path, body in STAFF_ROUTES:
        response = person.request(method, path.format(id=request["id"]), json=body)
        assert response.status_code == (403 if who else 401), (method, path)
        assert SEEDED.family_name not in response.text

    assert listed(boss) == [] and listed(boss, SEEDED) == [request]


def test_nobody_can_be_granted_handle_deletion_requests(boss):
    people = boss.get("/api/access/people").json()["people"]
    admin = next(p for p in people if p["name"] == "Arvind Seedwell")

    refused = boss.post(f"/api/access/people/{admin['id']}/grants", json={"permission": "handle_deletion_requests"})

    assert refused.status_code >= 400


# --- Logs and the seed ----------------------------------------------------------------------


def test_no_name_or_note_reaches_a_log_line(client, links, boss):
    token = links.issue(household=HOME.id)
    with logs.capture() as lines:
        ask(client, token), cancel(client, token), ask(client, token)
        request = next(r for r in listed(boss) if r["status"] == "requested")
        boss.post(f"/api/deletion-requests/{request['id']}/close", json={"note": "Zebracorn note about Priya"})

    written = json.dumps(lines).lower()

    for secret in ("zebracorn", "priya", HOME.family_name.lower(), token.lower()):
        assert secret not in written
    events = {line["event"] for line in lines}
    assert {"deletion requested", "deletion request cancelled", "deletion request closed"} <= events


def test_the_seed_has_one_open_deletion_request(boss):
    found = boss.get("/api/deletion-requests").json()["requests"]

    assert [(r["household"]["id"], r["status"], r["via"]) for r in found] == [(str(SEEDED.id), "requested", "household_link")]
