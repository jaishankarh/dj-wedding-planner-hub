"""Asking for Enter RSVPs (Spec 1.1, #86), through the HTTP API against a real PostgreSQL with the seed wedding."""

import pytest

from conftest import query
from staff_harness import no_enter_rsvps_by_default, client, clock, dev_db, make_client, outbox, sign_in_as, sign_in_with  # noqa: F401
from wedding_api.seed_data import staff_id

BASE = "/api/rsvp-access"


@pytest.fixture(autouse=True)
def no_example_grants_and_no_default_holder(dev_db):
    query(dev_db, "DELETE FROM grants")
    no_enter_rsvps_by_default(dev_db)  # asking for it only matters to someone without it


def pid(key):
    return str(staff_id(key))


def person(make_client, key):
    c = make_client()
    sign_in_as(c, key)
    return c


def ask(c, reason="I help families with the RSVP phone calls"):
    return c.post(f"{BASE}/requests", json={"reason": reason})


def my_permissions(c):
    return set(c.get("/api/my-access").json()["permissions"])


def queue(boss, **params):
    return boss.get(f"{BASE}/requests", params=params).json()["requests"]


@pytest.fixture
def boss(client):
    sign_in_as(client, "super-admin")
    return client


# ---- rules ---------------------------------------------------------------------------------

def test_admins_and_inviters_may_ask(boss):
    rules = boss.get(f"{BASE}/rules").json()

    assert rules == {"default_roles": [], "requester_roles": ["admin", "inviter"], "requester_people": []}


def test_the_super_admin_changes_the_rules_and_a_role_default_applies_at_once(boss, make_client):
    coordinator = person(make_client, "coordinator-1")
    assert "enter_rsvps" not in my_permissions(coordinator)

    changed = boss.put(f"{BASE}/rules", json={"default_roles": ["coordinator"], "requester_roles": ["inviter"], "requester_people": [pid("admin-1")]})

    assert changed.status_code == 200
    assert changed.json()["default_roles"] == ["coordinator"]
    assert changed.json()["requester_roles"] == ["inviter"]
    assert [p["id"] for p in changed.json()["requester_people"]] == [pid("admin-1")]
    assert "enter_rsvps" in my_permissions(coordinator)
    held = boss.get(f"/api/access/holders?permission=enter_rsvps").json()["permissions"][0]["holders"]
    assert {h["id"] for h in held if h["source"] == "role_default"} >= {pid("coordinator-1")}
    assert boss.get(f"{BASE}/rules").json()["default_roles"] == ["coordinator"]


def test_a_partial_update_changes_only_what_is_sent(boss):
    boss.put(f"{BASE}/rules", json={"default_roles": ["admin"]})

    rules = boss.get(f"{BASE}/rules").json()

    assert rules["default_roles"] == ["admin"] and rules["requester_roles"] == ["admin", "inviter"]


@pytest.mark.parametrize("body", [
    {"default_roles": ["super_admin"]}, {"requester_roles": ["wizard"]},
    {"requester_people": ["not-an-id"]}, {"requester_people": ["00000000-0000-0000-0000-000000000000"]},
])
def test_invalid_rules_are_refused_and_nothing_changes(boss, body):
    assert boss.put(f"{BASE}/rules", json=body).status_code == 422
    assert boss.get(f"{BASE}/rules").json() == {"default_roles": [], "requester_roles": ["admin", "inviter"], "requester_people": []}


def test_a_deactivated_person_cannot_be_named_a_requester(boss):
    assert boss.put(f"{BASE}/rules", json={"requester_people": [pid("inviter-deactivated")]}).status_code == 422


# ---- asking --------------------------------------------------------------------------------

def test_an_inviter_asks_and_sees_requested_and_the_queue_shows_who_and_why(boss, make_client):
    inviter = person(make_client, "inviter-1")
    assert inviter.get(f"{BASE}/mine").json()["may_ask"] is True

    made = ask(inviter)

    assert made.status_code == 201
    assert made.json()["status"] == "requested" and made.json()["status_label"] == "Requested"
    mine = inviter.get(f"{BASE}/mine").json()
    assert mine["request"]["status"] == "requested" and mine["may_ask"] is False and mine["holds"] is False
    [row] = queue(boss)
    assert row["person"] == {"id": pid("inviter-1"), "name": "Nikhil Fakename", "role": "inviter"}
    assert row["reason"] == "I help families with the RSVP phone calls"
    assert "enter_rsvps" not in my_permissions(inviter)


def test_a_reason_is_required_and_short(make_client):
    admin = person(make_client, "admin-1")

    assert ask(admin, "   ").status_code == 422
    assert ask(admin, "x" * 201).status_code == 422
    assert admin.post(f"{BASE}/requests", json={}).status_code == 422


def test_a_second_request_while_one_is_pending_is_refused(make_client):
    admin = person(make_client, "admin-1")
    assert ask(admin).status_code == 201

    again = ask(admin)

    assert again.status_code == 409 and again.json()["error"] == "request_pending"


def test_people_outside_the_rules_cannot_ask_and_the_api_refuses(boss, make_client):
    coordinator = person(make_client, "coordinator-1")

    refused = ask(coordinator)

    assert refused.status_code == 403
    assert coordinator.get(f"{BASE}/mine").json()["may_ask"] is False
    assert queue(boss) == []
    boss_asks = ask(boss)  # the Super Admin holds everything already
    assert boss_asks.status_code == 403


def test_a_named_person_outside_the_requester_roles_may_ask(boss, make_client):
    boss.put(f"{BASE}/rules", json={"requester_roles": [], "requester_people": [pid("coordinator-1")]})
    coordinator = person(make_client, "coordinator-1")
    inviter = person(make_client, "inviter-1")

    assert ask(coordinator).status_code == 201
    assert ask(inviter).status_code == 403


def test_narrowing_the_rules_stops_new_requests(boss, make_client):
    inviter = person(make_client, "inviter-1")
    boss.put(f"{BASE}/rules", json={"requester_roles": ["admin"]})

    assert ask(inviter).status_code == 403


def test_a_person_who_already_holds_it_by_role_cannot_ask(boss, make_client):
    boss.put(f"{BASE}/rules", json={"default_roles": ["inviter"]})
    inviter = person(make_client, "inviter-1")

    refused = ask(inviter)

    assert refused.status_code == 409 and refused.json()["error"] == "already_holds"
    assert inviter.get(f"{BASE}/mine").json()["holds"] is True


def test_signed_out_callers_get_401_everywhere(client):
    assert client.get(f"{BASE}/rules").status_code == 401
    assert client.put(f"{BASE}/rules", json={}).status_code == 401
    assert client.get(f"{BASE}/requests").status_code == 401
    assert client.get(f"{BASE}/mine").status_code == 401
    assert ask(client).status_code == 401
    assert client.post(f"{BASE}/requests/00000000-0000-0000-0000-000000000000/approve").status_code == 401
    assert client.post(f"{BASE}/requests/00000000-0000-0000-0000-000000000000/decline").status_code == 401


# ---- approving and declining ----------------------------------------------------------------

def test_approving_grants_enter_rsvps_at_once_recorded_as_via_request_with_the_reason(boss, make_client, dev_db):
    inviter = person(make_client, "inviter-1")
    made = ask(inviter, "Phone RSVPs for the Bride's Side").json()

    approved = boss.post(f"{BASE}/requests/{made['id']}/approve", json={})

    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    assert "enter_rsvps" in my_permissions(inviter)  # same session, next request
    me = inviter.get("/api/my-access").json()
    assert next(h for h in me["held"] if h["name"] == "enter_rsvps")["sources"] == ["via_request"]
    [event] = [e for e in boss.get("/api/access/history?permission=enter_rsvps").json()["events"] if e["event"] == "granted"]
    assert event["source"] == "request" and event["request_id"] == made["id"] and event["note"] == "Phone RSVPs for the Bride's Side"
    assert query(dev_db, "SELECT count(*) FROM grants WHERE request_id IS NOT NULL") == [(1,)]
    mine = inviter.get(f"{BASE}/mine").json()
    assert mine["request"]["status_label"] == "Approved" and mine["holds"] is True and mine["may_ask"] is False
    assert ask(inviter).status_code == 409  # a holder cannot file another


def test_declining_does_not_grant_and_the_note_reaches_the_requester(boss, make_client):
    admin = person(make_client, "admin-1")
    made = ask(admin).json()

    declined = boss.post(f"{BASE}/requests/{made['id']}/decline", json={"note": "Not yet, ask after the invitations go out"})

    assert declined.status_code == 200
    assert "enter_rsvps" not in my_permissions(admin)
    mine = admin.get(f"{BASE}/mine").json()
    assert mine["request"]["status_label"] == "Declined"
    assert mine["request"]["decision_note"] == "Not yet, ask after the invitations go out"
    assert mine["may_ask"] is True
    assert boss.get("/api/access/history?permission=enter_rsvps").json()["events"] == []


def test_a_declined_person_may_ask_again_and_the_queue_keeps_both(boss, make_client):
    admin = person(make_client, "admin-1")
    first = ask(admin).json()
    boss.post(f"{BASE}/requests/{first['id']}/decline", json={})

    second = ask(admin, "More families than I thought")

    assert second.status_code == 201
    assert admin.get(f"{BASE}/mine").json()["request"]["id"] == second.json()["id"]
    assert [r["status"] for r in queue(boss)] == ["requested", "declined"]
    assert [r["id"] for r in queue(boss, status="declined")] == [first["id"]]
    assert boss.get(f"{BASE}/requests?status=bogus").status_code == 422


def test_a_decided_request_cannot_be_decided_again(boss, make_client):
    admin = person(make_client, "admin-1")
    made = ask(admin).json()
    boss.post(f"{BASE}/requests/{made['id']}/approve")

    assert boss.post(f"{BASE}/requests/{made['id']}/decline").status_code == 409
    assert boss.post(f"{BASE}/requests/{made['id']}/approve").status_code == 409
    assert boss.post(f"{BASE}/requests/00000000-0000-0000-0000-000000000000/approve").status_code == 404
    assert boss.post(f"{BASE}/requests/nope/approve").status_code == 404


def test_approving_for_someone_who_now_holds_it_by_role_changes_nothing(boss, make_client, dev_db):
    inviter = person(make_client, "inviter-1")
    made = ask(inviter).json()
    boss.put(f"{BASE}/rules", json={"default_roles": ["inviter"]})

    refused = boss.post(f"{BASE}/requests/{made['id']}/approve")

    assert refused.status_code == 409
    assert query(dev_db, "SELECT status FROM enter_rsvps_requests") == [("requested",)]
    assert query(dev_db, "SELECT count(*) FROM grants") == [(0,)]


def test_a_failed_grant_rolls_the_decision_back(boss, make_client, dev_db):
    inviter = person(make_client, "inviter-1")
    made = ask(inviter).json()
    query(dev_db, f"UPDATE users SET active = false WHERE id = '{pid('inviter-1')}'")

    refused = boss.post(f"{BASE}/requests/{made['id']}/approve")

    assert refused.status_code == 409
    assert query(dev_db, "SELECT status FROM enter_rsvps_requests") == [("requested",)]


# ---- revoking ---------------------------------------------------------------------------------

def test_the_super_admin_revokes_an_approved_by_request_holder_and_they_may_ask_again(boss, make_client):
    inviter = person(make_client, "inviter-1")
    boss.post(f"{BASE}/requests/{ask(inviter).json()['id']}/approve")
    [grant] = [h for h in boss.get("/api/access/holders?permission=enter_rsvps").json()["permissions"][0]["holders"] if h["source"] == "via_request"]

    revoked = boss.post(f"/api/access/grants/{grant['grant_id']}/revoke", json={"note": "Done with the calls"})

    assert revoked.status_code == 200
    assert "enter_rsvps" not in my_permissions(inviter)
    assert inviter.get(f"{BASE}/mine").json()["may_ask"] is True
    assert ask(inviter).status_code == 201


def test_the_super_admin_revokes_a_directly_granted_holder(boss, make_client):
    admin = person(make_client, "admin-2")
    made = boss.post(f"/api/access/people/{pid('admin-2')}/grants", json={"permission": "enter_rsvps"}).json()

    assert boss.post(f"/api/access/grants/{made['id']}/revoke").status_code == 200
    assert "enter_rsvps" not in my_permissions(admin)


def test_a_role_default_holder_loses_it_when_the_role_leaves_the_default_holder_rule(boss, make_client):
    boss.put(f"{BASE}/rules", json={"default_roles": ["admin", "inviter"]})
    admin, inviter = person(make_client, "admin-1"), person(make_client, "inviter-1")
    assert "enter_rsvps" in my_permissions(admin) and "enter_rsvps" in my_permissions(inviter)

    boss.put(f"{BASE}/rules", json={"default_roles": ["inviter"]})

    assert "enter_rsvps" not in my_permissions(admin)
    assert "enter_rsvps" in my_permissions(inviter)


# ---- one person cannot see or decide another's ----------------------------------------------

@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_nobody_but_the_super_admin_reads_the_queue_rules_or_decides(boss, make_client, dev_db, key):
    victim = person(make_client, "inviter-2")
    made = ask(victim).json()
    other = person(make_client, key)

    assert other.get(f"{BASE}/rules").status_code == 403
    assert other.put(f"{BASE}/rules", json={"default_roles": [key.split("-")[0]]}).status_code == 403
    assert other.get(f"{BASE}/requests").status_code == 403
    assert other.post(f"{BASE}/requests/{made['id']}/approve").status_code == 403
    assert other.post(f"{BASE}/requests/{made['id']}/decline").status_code == 403
    assert query(dev_db, "SELECT status FROM enter_rsvps_requests") == [("requested",)]
    assert boss.get(f"{BASE}/rules").json()["default_roles"] == []


def test_my_standing_is_only_ever_about_the_caller(boss, make_client):
    victim, other = person(make_client, "inviter-2"), person(make_client, "admin-1")
    ask(victim, "Private reason")

    seen = other.get(f"{BASE}/mine").json()

    assert seen["request"] is None
    assert "Private reason" not in other.get(f"{BASE}/mine").text
    assert victim.get(f"{BASE}/mine").json()["request"]["reason"] == "Private reason"


def test_the_decision_note_is_not_shown_to_other_requesters(boss, make_client):
    a, b = person(make_client, "admin-1"), person(make_client, "inviter-1")
    made = ask(a).json()
    boss.post(f"{BASE}/requests/{made['id']}/decline", json={"note": "Secret note for A"})
    ask(b)

    assert "Secret note for A" not in b.get(f"{BASE}/mine").text
