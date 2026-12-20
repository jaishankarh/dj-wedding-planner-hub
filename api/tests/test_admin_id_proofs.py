"""Admins grant and revoke View ID Proofs, and see the staff directory and its holders only
(Spec 1.1, #85), through the HTTP API against a real PostgreSQL with the seed wedding."""

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as, sign_in_with  # noqa: F401
from wedding_api.seed_data import staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
OTHER_SUPER_ONLY = (
    "view_costs", "record_expenses", "set_bearing_side", "view_settlement", "bulk_send", "approve_travel_stay",
    "manage_setup", "view_developer_docs", "view_health_notes", "enter_rsvps",
)


@pytest.fixture(autouse=True)
def no_example_grants(dev_db):
    query(dev_db, "DELETE FROM grants")


def pid(key):
    return str(staff_id(key))


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


def grant(who, key, permission="view_id_proofs", **body):
    return who.post(f"/api/access/people/{pid(key)}/grants", json={"permission": permission, **body})


def holds(person):
    return "view_id_proofs" in person.get("/api/my-access").json()["permissions"]


@pytest.mark.parametrize("who", ["admin-1", "super-admin"])
def test_an_admin_or_the_super_admin_grants_view_id_proofs_for_all_hotels(make_client, who):
    giver = signed_in(make_client, who)
    receiver = signed_in(make_client, "inviter-1")
    assert not holds(receiver)

    made = grant(giver, "inviter-1", note="Handles the Mysuru hotel desk")

    assert made.status_code == 201
    assert made.json()["scope"] == "all" and made.json()["permission"] == "view_id_proofs"
    assert holds(receiver)  # next request, same session


def test_an_admin_grants_for_chosen_hotels_and_the_scope_is_recorded(make_client, dev_db):
    admin = signed_in(make_client, "admin-1")

    made = grant(admin, "coordinator-1", scope=["hotel-mysuru", "hotel-bengaluru"])

    assert made.status_code == 201
    assert made.json()["scope"] == ["hotel-mysuru", "hotel-bengaluru"]
    assert query(dev_db, "SELECT scope::text FROM grants")[0][0] == '["hotel-mysuru", "hotel-bengaluru"]'
    for bad in ([], [""], "somewhere", 7, ["ok", 3]):
        again = grant(admin, "coordinator-2", scope=bad)
        assert again.status_code in (400, 422), bad


def test_an_admin_cannot_grant_view_id_proofs_to_themselves(make_client):
    admin = signed_in(make_client, "admin-1")

    refused = grant(admin, "admin-1")

    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert not holds(admin)


def test_the_super_admin_may_grant_it_to_themselves_is_refused_because_they_already_hold_it(make_client):
    boss = signed_in(make_client, "super-admin")
    assert grant(boss, "super-admin").status_code == 400  # holds_everything


@pytest.mark.parametrize("permission", OTHER_SUPER_ONLY + ("manage_people", "manage_permissions", "super_admin_override"))
def test_an_admin_can_grant_no_other_permission(make_client, dev_db, permission):
    admin = signed_in(make_client, "admin-1")

    refused = grant(admin, "inviter-1", permission)

    assert refused.status_code in (400, 403)
    assert query(dev_db, "SELECT count(*) FROM grants") == [(0,)]


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_cannot_grant_view_id_proofs(make_client, dev_db, key):
    person = signed_in(make_client, key)

    refused = grant(person, "inviter-2")

    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert query(dev_db, "SELECT count(*) FROM grants") == [(0,)]


def test_an_admin_revokes_any_view_id_proofs_grant_including_the_super_admins_and_history_records_it(make_client):
    boss = signed_in(make_client, "super-admin")
    admin = signed_in(make_client, "admin-1")
    receiver = signed_in(make_client, "inviter-1")
    made = grant(boss, "inviter-1", scope=["hotel-mysuru"]).json()
    assert holds(receiver)

    revoked = admin.post(f"/api/access/grants/{made['id']}/revoke", json={"note": "Desk shift over"})

    assert revoked.status_code == 200 and revoked.json()["revoke_note"] == "Desk shift over"
    assert not holds(receiver)
    events = boss.get("/api/access/history", params={"permission": "view_id_proofs"}).json()["events"]
    assert [e["event"] for e in events] == ["revoked", "granted"]
    assert events[0]["by"] == "Arvind Seedwell" and events[0]["note"] == "Desk shift over"
    assert events[1]["event"] == "granted" and events[1]["by"] != events[0]["by"]  # the Super Admin made it


def test_an_admin_cannot_revoke_any_other_permission(make_client):
    boss = signed_in(make_client, "super-admin")
    admin = signed_in(make_client, "admin-1")
    other = grant(boss, "inviter-1", "bulk_send").json()

    refused = admin.post(f"/api/access/grants/{other['id']}/revoke", json={})

    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert boss.get(f"/api/access/people/{pid('inviter-1')}").json()["held"][-1]["permission"] == "bulk_send"


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_cannot_revoke_view_id_proofs(make_client, key):
    boss = signed_in(make_client, "super-admin")
    made = grant(boss, "inviter-2").json()
    person = signed_in(make_client, key)

    assert person.post(f"/api/access/grants/{made['id']}/revoke", json={}).status_code == 403


def test_an_admin_never_reaches_the_super_admins_access_views(make_client):
    admin = signed_in(make_client, "admin-1")
    for path in (
        "/api/access/permissions", "/api/access/people", f"/api/access/people/{pid('admin-2')}",
        "/api/access/holders", "/api/access/history",
    ):
        refused = admin.get(path)
        assert refused.status_code == 403 and refused.json() == FORBIDDEN, path


def test_a_holder_of_view_id_proofs_by_grant_still_cannot_grant_it_onwards(make_client):
    boss = signed_in(make_client, "super-admin")
    grant(boss, "coordinator-1")
    grantee = signed_in(make_client, "coordinator-1")

    assert grant(grantee, "coordinator-2").status_code == 403


# ---- the directory and holders, for Admins ------------------------------------------------------


def test_an_admin_sees_the_staff_directory(make_client):
    admin = signed_in(make_client, "admin-1")

    body = admin.get("/api/directory/staff").json()

    people = {p["name"]: p for p in body["people"]}
    assert len(people) == 8  # everyone active; the deactivated Inviter is not listed
    inviter = next(p for p in body["people"] if p["id"] == pid("inviter-1"))
    assert inviter["role"] == "inviter"
    assert inviter["reports_to"] == pid("admin-1") and inviter["reports_to_name"]
    assert set(inviter) == {"id", "name", "role", "reports_to", "reports_to_name", "override"}  # the Super Admin Override marker (Spec 1.2), never a reason


def test_an_admin_sees_the_holders_of_view_id_proofs_and_can_use_them_to_revoke(make_client):
    boss = signed_in(make_client, "super-admin")
    admin = signed_in(make_client, "admin-1")
    made = grant(boss, "inviter-1", scope=["hotel-mysuru"], note="Desk").json()

    body = admin.get("/api/directory/id-proof-holders").json()

    assert body["permission"] == "view_id_proofs"
    assert len(body["holders"]) == 1
    holder = body["holders"][0]
    assert holder["person_id"] == pid("inviter-1") and holder["grant_id"] == made["id"]
    assert holder["scope"] == ["hotel-mysuru"] and holder["note"] == "Desk" and holder["granted_by"]
    assert admin.post(f"/api/access/grants/{holder['grant_id']}/revoke", json={}).status_code == 200
    assert admin.get("/api/directory/id-proof-holders").json()["holders"] == []


def test_the_admin_views_reveal_nothing_about_other_permissions_or_cost(make_client):
    boss = signed_in(make_client, "super-admin")
    admin = signed_in(make_client, "admin-1")
    secrets = {
        "view_costs": "Budget keeper NOTE-COSTS", "approve_travel_stay": "Approver NOTE-TRAVEL",
        "view_health_notes": "Doctor NOTE-HEALTH", "bulk_send": "Sender NOTE-BULK",
    }
    for permission, note in secrets.items():
        assert grant(boss, "inviter-2", permission, note=note).status_code == 201
    assert grant(boss, "inviter-3", note="NOTE-ID").status_code == 201

    text = admin.get("/api/directory/staff").text + admin.get("/api/directory/id-proof-holders").text

    assert "NOTE-ID" in text
    for banned in (*secrets, *secrets.values(), "NOTE-COSTS", "email", "@seed.invalid"):
        assert banned not in text, banned
    holders = admin.get("/api/directory/id-proof-holders").json()["holders"]
    assert [h["person_id"] for h in holders] == [pid("inviter-3")]


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
@pytest.mark.parametrize("path", ["/api/directory/staff", "/api/directory/id-proof-holders"])
def test_inviters_and_coordinators_get_403_and_no_data_from_the_admin_views(make_client, key, path):
    boss = signed_in(make_client, "super-admin")
    grant(boss, "inviter-2", note="HIDDEN-NOTE")

    refused = signed_in(make_client, key).get(path)

    assert refused.status_code == 403 and refused.json() == FORBIDDEN


def test_the_super_admin_also_sees_the_directory(make_client):
    assert signed_in(make_client, "super-admin").get("/api/directory/staff").status_code == 200


@pytest.mark.parametrize("path", ["/api/directory/staff", "/api/directory/id-proof-holders"])
def test_signed_out_callers_get_a_bare_401(client, path):
    assert client.get(path).status_code == 401


def test_the_route_inventory_declares_the_new_routes():
    from wedding_api.app import create_app
    from wedding_api.route_policy import undeclared_routes

    assert undeclared_routes(create_app()) == []
