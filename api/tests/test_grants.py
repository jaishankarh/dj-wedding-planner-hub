"""Granting and revoking Permissions (Spec 1.1, #84), through the HTTP API against a real
PostgreSQL with the seed wedding. The grants service is never called directly."""

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as, sign_in_with  # noqa: F401
from wedding_api.seed_data import staff_id

SUPER_ONLY = (
    "view_costs", "record_expenses", "set_bearing_side", "view_settlement", "bulk_send",
    "approve_travel_stay", "manage_setup", "view_developer_docs", "view_health_notes",
)


@pytest.fixture(autouse=True)
def no_example_grants(dev_db):
    """Start from no grants (the seed's examples are checked on their own below)."""
    query(dev_db, "DELETE FROM grants")


def pid(key):
    return str(staff_id(key))


def grant(client, key, permission, **body):
    return client.post(f"/api/access/people/{pid(key)}/grants", json={"permission": permission, **body})


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


def my_permissions(person):
    return set(person.get("/api/my-access").json()["permissions"])


def test_the_super_admin_grants_a_permission_that_applies_on_the_next_request_without_re_login(client, make_client):
    sign_in_as(client, "super-admin")
    inviter = signed_in(make_client, "inviter-3")
    assert "view_costs" not in my_permissions(inviter)

    made = grant(client, "inviter-3", "view_costs", note="Bride's Side budget keeper")

    assert made.status_code == 201
    body = made.json()
    assert body["permission"] == "view_costs"
    assert body["note"] == "Bride's Side budget keeper"
    assert body["source"] == "direct"
    assert "view_costs" in my_permissions(inviter)  # same session, next request


@pytest.mark.parametrize("permission", SUPER_ONLY)
def test_every_super_admin_only_permission_can_be_granted_to_any_role_and_revoked(client, make_client, permission):
    sign_in_as(client, "super-admin")
    for key in ("admin-2", "inviter-2", "coordinator-2"):
        person = signed_in(make_client, key)
        made = grant(client, key, permission)
        assert made.status_code == 201, (key, made.text)
        assert permission in my_permissions(person)

        revoked = client.post(f"/api/access/grants/{made.json()['id']}/revoke", json={"note": "done"})

        assert revoked.status_code == 200
        assert permission not in my_permissions(person)


def test_a_revoked_grant_keeps_its_row_and_the_permission_can_be_granted_again(client, dev_db):
    sign_in_as(client, "super-admin")
    first = grant(client, "inviter-3", "bulk_send").json()
    client.post(f"/api/access/grants/{first['id']}/revoke", json={"note": "wedding over"})

    again = grant(client, "inviter-3", "bulk_send")

    assert again.status_code == 201
    rows = query(dev_db, f"SELECT revoked_at IS NOT NULL, revoke_note FROM grants WHERE user_id = '{pid('inviter-3')}' ORDER BY granted_at")
    assert rows == [(True, "wedding over"), (False, None)]


def test_a_second_live_grant_of_the_same_permission_is_refused(client):
    sign_in_as(client, "super-admin")
    assert grant(client, "inviter-3", "bulk_send").status_code == 201

    again = grant(client, "inviter-3", "bulk_send")

    assert again.status_code == 409
    assert again.json()["error"] == "already_granted"


def test_a_grant_survives_a_role_change_of_the_person(client, make_client, dev_db):
    sign_in_as(client, "super-admin")
    person = signed_in(make_client, "inviter-3")
    grant(client, "inviter-3", "view_costs")
    query(dev_db, f"UPDATE users SET role = 'coordinator' WHERE id = '{pid('inviter-3')}'")

    assert "view_costs" in my_permissions(person)


def test_super_admin_override_cannot_be_granted_under_any_name(client):
    sign_in_as(client, "super-admin")
    for name in ("super_admin_override", "override", "Super Admin Override"):
        refused = grant(client, "admin-2", name)
        assert refused.status_code == 400
        assert refused.json()["error"] == "not_grantable"
    catalogue = client.get("/api/access/permissions").json()["permissions"]
    assert not [p for p in catalogue if "override" in p["name"]]


def test_a_name_that_is_not_registered_reveals_nothing_to_someone_who_may_not_grant(client, make_client):
    fixed = {"error": "forbidden", "message": "You don't have permission to do this."}
    for key in ("inviter-1", "coordinator-1", "admin-1"):
        person = signed_in(make_client, key)
        for name in ("no_such_permission", "view_costs", "manage_people", "Super Admin Override", "super_admin_override"):
            refused = grant(person, "admin-2", name)
            assert refused.status_code == 403 and refused.json() == fixed, (key, name)


def test_the_super_admin_asking_for_an_unregistered_name_is_told_it_is_not_grantable(client):
    sign_in_as(client, "super-admin")

    refused = grant(client, "admin-2", "no_such_permission")

    assert refused.status_code == 400 and refused.json()["error"] == "not_grantable"


def test_a_permission_that_is_never_granted_is_refused(client):
    sign_in_as(client, "super-admin")

    refused = grant(client, "admin-2", "manage_people")

    assert refused.status_code == 400
    assert refused.json()["error"] == "not_grantable"


def test_a_grant_to_an_unknown_deactivated_or_super_admin_person_is_refused(client):
    sign_in_as(client, "super-admin")

    assert client.post("/api/access/people/00000000-0000-0000-0000-000000000000/grants", json={"permission": "bulk_send"}).status_code == 404
    deactivated = grant(client, "inviter-deactivated", "bulk_send")
    assert deactivated.status_code == 409
    assert deactivated.json()["error"] == "person_not_active"
    own = grant(client, "super-admin", "bulk_send")
    assert own.status_code == 400
    assert own.json()["error"] == "holds_everything"


def test_the_super_admins_own_permissions_cannot_be_revoked(client, dev_db):
    sign_in_as(client, "super-admin")
    query(
        dev_db,
        "INSERT INTO grants (id, user_id, permission, grantor_id) VALUES"
        f" ('11111111-1111-1111-1111-111111111111', '{pid('super-admin')}', 'view_costs', '{pid('super-admin')}')",
    )

    refused = client.post("/api/access/grants/11111111-1111-1111-1111-111111111111/revoke", json={})

    assert refused.status_code == 400
    assert refused.json()["error"] == "super_admin_permissions_fixed"
    assert query(dev_db, "SELECT revoked_at FROM grants") == [(None,)]


def test_revoking_an_unknown_or_already_revoked_grant_is_refused(client):
    sign_in_as(client, "super-admin")
    made = grant(client, "inviter-3", "bulk_send").json()
    assert client.post(f"/api/access/grants/{made['id']}/revoke", json={}).status_code == 200

    assert client.post(f"/api/access/grants/{made['id']}/revoke", json={}).status_code == 409
    assert client.post("/api/access/grants/00000000-0000-0000-0000-000000000000/revoke", json={}).status_code == 404


def test_the_note_is_optional_short_and_blank_means_none(client):
    sign_in_as(client, "super-admin")

    assert grant(client, "admin-2", "bulk_send", note="   ").json()["note"] is None
    assert grant(client, "admin-2", "view_costs", note="x" * 300).status_code == 422


def test_scope_is_only_for_permissions_that_take_one(client):
    sign_in_as(client, "super-admin")

    assert grant(client, "admin-2", "view_costs", scope="all").status_code == 400
    assert grant(client, "admin-2", "view_id_proofs", scope=["hotel-1", "hotel-2"]).json()["scope"] == ["hotel-1", "hotel-2"]
    assert grant(client, "inviter-2", "view_id_proofs").json()["scope"] == "all"
    assert grant(client, "inviter-3", "view_id_proofs", scope=[]).status_code == 400
    assert grant(client, "coordinator-2", "view_id_proofs", scope="somewhere").status_code == 400


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_admins_inviters_and_coordinators_cannot_grant_or_revoke_these_permissions(client, make_client, dev_db, key):
    sign_in_as(client, "super-admin")
    live = grant(client, "inviter-3", "bulk_send").json()
    other = signed_in(make_client, key)

    for permission in SUPER_ONLY + ("enter_rsvps",):
        attempt = other.post(f"/api/access/people/{pid('inviter-3')}/grants", json={"permission": permission})
        assert attempt.status_code == 403, permission
        assert attempt.json() == {"error": "forbidden", "message": "You don't have permission to do this."}
    assert other.post(f"/api/access/people/{pid(key)}/grants", json={"permission": "view_costs"}).status_code == 403
    assert other.post(f"/api/access/grants/{live['id']}/revoke", json={}).status_code == 403
    assert query(dev_db, "SELECT count(*) FROM grants WHERE revoked_at IS NULL AND user_id = '" + pid("inviter-3") + "'") == [(1,)]
    assert not other.get("/api/my-access").json()["permissions"].count("bulk_send")


def test_someone_holding_a_permission_by_grant_still_cannot_grant_it_onwards(client, make_client):
    sign_in_as(client, "super-admin")
    grant(client, "admin-2", "bulk_send")
    grantee = signed_in(make_client, "admin-2")

    assert grantee.post(f"/api/access/people/{pid('inviter-3')}/grants", json={"permission": "bulk_send"}).status_code == 403


def test_signed_out_callers_get_a_bare_401_on_every_grant_endpoint(client):
    assert client.post(f"/api/access/people/{pid('admin-2')}/grants", json={"permission": "bulk_send"}).status_code == 401
    assert client.post("/api/access/grants/00000000-0000-0000-0000-000000000000/revoke", json={}).status_code == 401


def test_a_permission_an_admin_may_grant_can_be_granted_to_others_but_never_to_oneself(client, make_client, monkeypatch):
    from wedding_api import permissions

    monkeypatch.setitem(
        permissions.REGISTRY, "test_admin_grantable",
        permissions.Permission("test_admin_grantable", "Test", "Grantable by an Admin.", grantable_by=("super_admin", "admin")),
    )
    admin = signed_in(make_client, "admin-1")

    assert admin.post(f"/api/access/people/{pid('admin-1')}/grants", json={"permission": "test_admin_grantable"}).status_code == 403
    for_inviter = admin.post(f"/api/access/people/{pid('inviter-1')}/grants", json={"permission": "test_admin_grantable"})
    assert for_inviter.status_code == 201
    assert admin.post(f"/api/access/grants/{for_inviter.json()['id']}/revoke", json={}).status_code == 200
    assert admin.post(f"/api/access/people/{pid('inviter-1')}/grants", json={"permission": "bulk_send"}).status_code == 403


# ---- Who holds what, and why -------------------------------------------------------------------


def held(person_json):
    return {(h["permission"], h["source"]) for h in person_json["held"]}


def test_a_persons_view_says_what_they_hold_and_why(client, make_client, dev_db):
    sign_in_as(client, "super-admin")
    grant(client, "admin-2", "view_costs", note="Budget keeper")
    query(
        dev_db,
        "INSERT INTO enter_rsvps_requests (id, requester_id, reason, status) VALUES"
        f" ('00000000-0000-0000-0000-0000000000a1', '{pid('admin-2')}', 'Phones the elders', 'approved');"
        " INSERT INTO grants (id, user_id, permission, grantor_id, note, source, request_id) VALUES"
        f" (gen_random_uuid(), '{pid('admin-2')}', 'enter_rsvps', '{pid('super-admin')}', 'Phones the elders', 'request', '00000000-0000-0000-0000-0000000000a1')",
    )

    person = client.get(f"/api/access/people/{pid('admin-2')}").json()

    assert person["name"] == "Lakshmi Testrao"
    assert person["role"] == "admin"
    mine = held(person)
    assert ("view_costs", "granted") in mine
    assert ("enter_rsvps", "via_request") in mine
    assert ("manage_households", "role_default") in mine
    costs = next(h for h in person["held"] if h["permission"] == "view_costs")
    assert costs["note"] == "Budget keeper"
    assert costs["granted_by"] == "Meera Seedwell"
    assert costs["grant_id"]
    boss = client.get(f"/api/access/people/{pid('super-admin')}").json()
    assert {s for _, s in held(boss)} == {"super_admin"}
    assert client.get("/api/access/people/00000000-0000-0000-0000-000000000000").status_code == 404
    assert client.get("/api/access/people/not-an-id").status_code == 404


def test_what_the_view_says_is_what_the_person_actually_holds(client, make_client):
    sign_in_as(client, "super-admin")
    grant(client, "inviter-2", "bulk_send")
    grant(client, "coordinator-2", "view_costs")
    for key in ("super-admin", "admin-1", "inviter-2", "coordinator-2", "inviter-1"):
        person = make_client()
        sign_in_as(person, key)
        viewed = client.get(f"/api/access/people/{pid(key)}").json()
        assert {h["permission"] for h in viewed["held"]} == my_permissions(person), key


def test_a_deactivated_person_holds_nothing(client, make_client, dev_db):
    sign_in_as(client, "super-admin")
    grant(client, "inviter-3", "bulk_send")
    query(dev_db, f"UPDATE users SET active = false WHERE id = '{pid('inviter-3')}'")

    assert client.get(f"/api/access/people/{pid('inviter-3')}").json()["held"] == []
    holders = client.get("/api/access/holders", params={"permission": "bulk_send"}).json()["permissions"][0]["holders"]
    assert holders == [{"id": pid("super-admin"), "name": "Meera Seedwell", "role": "super_admin", "source": "super_admin"}]


def test_holders_by_permission_lists_everyone_who_holds_it_and_why(client):
    sign_in_as(client, "super-admin")
    grant(client, "admin-2", "view_costs", note="Budget")

    everything = client.get("/api/access/holders").json()["permissions"]

    costs = next(p for p in everything if p["permission"] == "view_costs")
    assert costs["grantable"] is True
    assert {(h["name"], h["source"]) for h in costs["holders"]} == {("Meera Seedwell", "super_admin"), ("Lakshmi Testrao", "granted")}
    assert next(p for p in everything if p["permission"] == "manage_people")["grantable"] is False
    day = next(p for p in everything if p["permission"] == "view_day")
    assert {h["source"] for h in day["holders"] if h["role"] == "coordinator"} == {"role_default"}
    assert client.get("/api/access/holders", params={"permission": "nonsense"}).status_code == 422


def test_search_and_filter_people_by_name_role_and_permission(client):
    sign_in_as(client, "super-admin")
    grant(client, "inviter-2", "view_costs")
    grant(client, "admin-2", "view_costs")

    def names(**params):
        found = client.get("/api/access/people", params=params).json()["people"]
        return [p["name"] for p in found]

    assert len(names()) == 9
    assert names(q="shruti") == ["Shruti Pretendia"]
    assert names(q="COORDINATOR-1@seed") == ["Divya Samplekar"]
    assert names(role="inviter", permission="view_costs") == ["Shruti Pretendia"]
    assert names(permission="view_costs") == ["Lakshmi Testrao", "Meera Seedwell", "Shruti Pretendia"]
    assert names(role="coordinator", permission="view_costs") == []
    assert names(role="inviter", q="nikhil") == ["Nikhil Fakename"]
    assert client.get("/api/access/people", params={"role": "guest"}).status_code == 422
    assert client.get("/api/access/people", params={"permission": "nope"}).status_code == 422


def test_the_catalogue_lists_what_the_super_admin_may_grant_and_nothing_else(client):
    sign_in_as(client, "super-admin")

    catalogue = {p["name"]: p for p in client.get("/api/access/permissions").json()["permissions"]}

    assert set(SUPER_ONLY) <= set(catalogue)
    assert "manage_people" not in catalogue and "manage_permissions" not in catalogue
    assert catalogue["view_day"]["default_roles"] == ["coordinator"]
    assert catalogue["view_id_proofs"]["takes_scope"] is True
    assert catalogue["view_costs"]["description"]


# ---- History ----------------------------------------------------------------------------------


def test_the_history_records_who_what_when_and_the_note_and_survives_revocation(client, dev_db):
    sign_in_as(client, "super-admin")
    made = grant(client, "inviter-3", "approve_travel_stay", note="Bride's Side approver, wedding week").json()
    client.post(f"/api/access/grants/{made['id']}/revoke", json={"note": "Wedding over"})
    grant(client, "inviter-3", "approve_travel_stay", note="Again")

    events = client.get("/api/access/history").json()["events"]

    assert [(e["event"], e["note"]) for e in events] == [
        ("granted", "Again"), ("revoked", "Wedding over"), ("granted", "Bride's Side approver, wedding week"),
    ]
    first = events[2]
    assert first["person"] == {"id": pid("inviter-3"), "name": "Rohan Makebelieve"}
    assert first["by"] == "Meera Seedwell"
    assert first["permission"] == "approve_travel_stay"
    assert first["source"] == "direct" and first["at"]
    assert events[1]["by"] == "Meera Seedwell"
    only_person = client.get("/api/access/history", params={"person": pid("admin-2")}).json()["events"]
    assert only_person == []
    only_perm = client.get("/api/access/history", params={"permission": "bulk_send"}).json()["events"]
    assert only_perm == []
    assert client.get("/api/access/history", params={"person": "x"}).status_code == 422


def test_the_history_shows_where_a_grant_came_from(client, dev_db):
    sign_in_as(client, "super-admin")
    query(
        dev_db,
        "INSERT INTO enter_rsvps_requests (id, requester_id, reason, status) VALUES"
        f" ('00000000-0000-0000-0000-0000000000a1', '{pid('inviter-1')}', 'Phones elders', 'approved');"
        " INSERT INTO grants (id, user_id, permission, grantor_id, note, source, request_id) VALUES"
        f" (gen_random_uuid(), '{pid('inviter-1')}', 'enter_rsvps', '{pid('super-admin')}', 'Phones elders', 'request', '00000000-0000-0000-0000-0000000000a1')",
    )

    event = client.get("/api/access/history").json()["events"][0]

    assert event["source"] == "request"
    assert event["request_id"]


# ---- Nobody else may look, and nothing is logged -----------------------------------------------

READS = [
    "/api/access/permissions", "/api/access/people", f"/api/access/people/{staff_id('admin-2')}",
    "/api/access/holders", "/api/access/history",
]


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_other_roles_get_403_and_no_data_from_every_view(make_client, key):
    other = signed_in(make_client, key)

    for path in READS:
        response = other.get(path)
        assert response.status_code == 403, path
        assert response.json() == {"error": "forbidden", "message": "You don't have permission to do this."}


def test_signed_out_callers_get_a_bare_401_from_every_view(client):
    for path in READS:
        assert client.get(path).status_code == 401, path


def test_a_view_permission_granted_to_nobody_else_is_not_obtainable_by_grant(client):
    sign_in_as(client, "super-admin")

    assert grant(client, "admin-2", "manage_permissions").status_code == 400


def test_logs_carry_ids_only(client):
    import json

    from wedding_api import logs

    sign_in_as(client, "super-admin")
    with logs.capture() as lines:
        made = grant(client, "inviter-3", "view_health_notes", note="Dr. Secretnote's patients").json()
        client.post(f"/api/access/grants/{made['id']}/revoke", json={"note": "private reason"})

    events = {line["event"]: line for line in lines}
    granted, revoked = events["permission granted"], events["permission revoked"]
    assert (granted["id"], granted["permission"], granted["person"]) == (made["id"], "view_health_notes", str(staff_id("inviter-3")))
    assert revoked["by"] == str(staff_id("super-admin"))
    text = json.dumps(lines)
    for secret in ("Rohan", "Makebelieve", "Secretnote", "private reason", "inviter-3@seed.invalid", "Meera"):
        assert secret not in text


# ---- The docs site reads the same lookup -------------------------------------------------------


def docs_pass_area(person, clock):
    from wedding_api import docs_pass

    response = person.get("/api/auth/docs-pass", params={"next": "/runbook/"}, follow_redirects=False)
    header = next(h for h in response.headers.get_list("set-cookie") if h.startswith("__Secure-docs-pass-dev="))
    token = header.split(";", 1)[0].split("=", 1)[1]
    return docs_pass.verify(token, ["dev-only-docs-pass-key-not-a-secret"], "dev", clock().timestamp()).area


def test_a_holder_of_view_developer_docs_gets_the_all_area_and_loses_it_on_revocation(client, make_client, clock):
    sign_in_as(client, "super-admin")
    tech = signed_in(make_client, "inviter-1")
    assert docs_pass_area(tech, clock) == "manuals"

    made = grant(client, "inviter-1", "view_developer_docs", note="Tech Deputy").json()
    assert docs_pass_area(tech, clock) == "all"  # the next request, no re-login

    client.post(f"/api/access/grants/{made['id']}/revoke", json={})
    assert docs_pass_area(tech, clock) == "manuals"


def test_other_permissions_do_not_open_the_developer_docs(client, make_client, clock):
    sign_in_as(client, "super-admin")
    grant(client, "admin-2", "view_costs")
    grant(client, "admin-2", "manage_setup")

    assert docs_pass_area(signed_in(make_client, "admin-2"), clock) == "manuals"


# ---- The seed wedding has example grants -------------------------------------------------------


def test_the_seed_wedding_has_example_grants_live_and_revoked_and_seeding_twice_adds_none(client, dev_db, app_env):
    from wedding_api import ops

    assert query(dev_db, "SELECT count(*) FROM grants") == [(0,)]
    assert ops.main(["seed"]) == 0
    before = query(dev_db, "SELECT id FROM grants ORDER BY id")
    assert len(before) == 6  # four examples, plus coordinator-1's Health Notes pair (Spec 2.4)
    assert ops.main(["seed"]) == 0
    assert query(dev_db, "SELECT id FROM grants ORDER BY id") == before

    sign_in_as(client, "super-admin")
    setup = next(p for p in client.get("/api/access/holders").json()["permissions"] if p["permission"] == "manage_setup")
    assert "Lakshmi Testrao" in {h["name"] for h in setup["holders"] if h["source"] == "granted"}
    events = client.get("/api/access/history").json()["events"]
    assert {"granted", "revoked"} == {e["event"] for e in events}
    assert all(e["note"] and e["note"].startswith("Seed example") for e in events)
    assert all(e["by"] == "Meera Seedwell" for e in events)
