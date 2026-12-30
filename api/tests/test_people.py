"""People and the one access check (Spec 1.1, #81), through the HTTP API against a real
PostgreSQL with the fake email provider and the seed wedding. The access module is never
called directly."""

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as, sign_in_with  # noqa: F401

NEW = {"name": "Priya Newhire", "email": "Priya.Newhire@example.test", "role": "admin"}


def test_the_super_admin_adds_an_admin_who_gets_a_welcome_email_and_can_sign_in(client, make_client):
    sign_in_as(client, "super-admin")

    added = client.post("/api/people", json=NEW)

    assert added.status_code == 201
    assert added.json()["name"] == "Priya Newhire"
    assert added.json()["role"] == "admin"
    assert added.json()["active"] is True
    welcome = outbox(client, "priya.newhire@example.test")
    assert len(welcome) == 1
    assert "email code" in welcome[0]["text"].lower()

    newcomer = make_client()
    sign_in_with(newcomer, "priya.newhire@example.test")
    assert newcomer.get("/api/auth/me").json()["role"] == "admin"


def test_an_email_is_unique_whatever_its_capitals(client):
    sign_in_as(client, "super-admin")
    assert client.post("/api/people", json=NEW).status_code == 201

    again = client.post("/api/people", json={**NEW, "name": "Someone Else", "email": "  PRIYA.NEWHIRE@EXAMPLE.TEST "})
    seeded = client.post("/api/people", json={**NEW, "email": "Admin-1@Seed.Invalid"})

    assert again.status_code == 409
    assert again.json() == {"error": "email_taken"}
    assert seeded.status_code == 409
    assert len([p for p in client.get("/api/people").json()["people"] if p["name"] == "Priya Newhire"]) == 1


def test_the_super_admin_role_cannot_be_given_to_anyone_and_nothing_is_created(client):
    sign_in_as(client, "super-admin")
    before = client.get("/api/people").json()

    for role in ("super_admin", "guest", "nonsense"):
        refused = client.post("/api/people", json={**NEW, "role": role})
        assert refused.status_code == 400
        assert refused.json() == {"error": "role_not_assignable"}

    assert client.get("/api/people").json() == before
    assert outbox(client, "priya.newhire@example.test") == []


def test_a_blank_name_or_a_bad_email_is_refused_without_echoing_it(client):
    sign_in_as(client, "super-admin")

    for body in ({**NEW, "name": "   "}, {**NEW, "email": "not-an-address"}):
        refused = client.post("/api/people", json=body)
        assert refused.status_code == 422
        assert refused.json() == {"error": "invalid_request"}


def test_a_deactivated_person_is_listed_as_inactive_and_cannot_be_added_again(client):
    sign_in_as(client, "super-admin")

    people = {p["name"]: p for p in client.get("/api/people").json()["people"]}

    assert people["Vikram Formerly"]["active"] is False
    assert people["Meera Seedwell"]["role"] == "super_admin"
    assert client.post("/api/people", json={**NEW, "email": "inviter-deactivated@seed.invalid"}).status_code == 409


FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


def test_everyone_but_the_super_admin_is_refused_the_people_endpoints_and_sees_nothing(make_client):
    for key in ("admin-1", "inviter-1", "coordinator-1"):
        person = make_client()
        sign_in_as(person, key)

        listing = person.get("/api/people")
        adding = person.post("/api/people", json=NEW)

        assert listing.status_code == 403 and listing.json() == FORBIDDEN, key
        assert adding.status_code == 403 and adding.json() == FORBIDDEN, key
    assert outbox(person, "priya.newhire@example.test") == []
    assert all(p["email"] != "priya.newhire@example.test" for p in _super_admin_list(make_client))


def _super_admin_list(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")
    return boss.get("/api/people").json()["people"]


def test_a_signed_out_caller_is_told_to_sign_in_with_nothing_else(client):
    for response in (client.get("/api/people"), client.post("/api/people", json=NEW), client.get("/api/my-access")):
        assert response.status_code == 401
        assert response.content == b""


def test_a_deactivated_person_with_a_live_session_is_refused_on_the_next_request(client, make_client, dev_db):
    from conftest import query

    person = make_client()
    sign_in_as(person, "admin-1")
    assert person.get("/api/my-access").status_code == 200

    query(dev_db, "UPDATE users SET active = false WHERE email = 'admin-1@seed.invalid'")

    assert person.get("/api/my-access").status_code == 401


# --- the one access check, seen through the API ---------------------------------------------------

import json  # noqa: E402

import pytest  # noqa: E402
from fastapi import Depends  # noqa: E402

from conftest import query  # noqa: E402
from wedding_api import logs, permissions  # noqa: E402
from wedding_api.app import create_app  # noqa: E402
from wedding_api.route_policy import PUBLIC, require, undeclared_routes  # noqa: E402
from wedding_api.seed_data import KNOWN_SEED_STAFF, staff_id  # noqa: E402

SENSITIVE = {
    "view_costs", "record_expenses", "set_bearing_side", "view_settlement", "bulk_send", "approve_travel_stay",
    "view_id_proofs", "view_health_notes", "manage_setup", "view_developer_docs", "manage_people",
}


def my_access(person):
    return person.get("/api/my-access").json()


def test_the_super_admin_holds_every_registered_permission_and_no_override_exists(client):
    sign_in_as(client, "super-admin")

    held = set(my_access(client)["permissions"])

    assert held == set(permissions.REGISTRY)
    assert SENSITIVE | {"enter_rsvps"} <= held
    assert not [name for name in held if "override" in name]


def test_no_other_role_carries_a_sensitive_permission_by_default(make_client):
    for key, role in (("admin-1", "admin"), ("inviter-1", "inviter"), ("coordinator-1", "coordinator")):
        person = make_client()
        sign_in_as(person, key)

        access = my_access(person)

        assert access["role"] == role
        assert SENSITIVE.isdisjoint(access["permissions"]), key
        assert access["permissions"], key  # but each Role has its everyday abilities


def test_each_role_has_only_its_own_everyday_abilities(make_client):
    held = {}
    for key in ("admin-1", "inviter-1", "coordinator-1"):
        person = make_client()
        sign_in_as(person, key)
        held[key] = set(my_access(person)["permissions"])

    assert {"manage_households", "assign_coordinators"} <= held["admin-1"]
    # Every staff Role also corrects translations by default (Spec 4.2).
    assert {"propose_households", "send_to_circle", "fix_contacts", "edit_translations", "enter_rsvps", "record_attendance"} == held["inviter-1"]
    # Coordinators read the Triage Inbox by default (Spec 5.3, #287).
    assert {"view_day", "record_ops_events", "view_driver_details", "edit_translations", "handle_replies"} == held["coordinator-1"]


@pytest.fixture
def late_permission(monkeypatch):
    monkeypatch.setitem(permissions.REGISTRY, "test_only_thing", permissions.Permission("test_only_thing", "Test", "A test Permission."))


def app_with_a_route_needing(permission):
    app = create_app()

    @app.get("/api/test-only/thing")
    def thing(user=require(permission)):
        return {"ok": True}

    return app


def test_the_super_admin_holds_a_permission_registered_later_with_no_grant_row(dev_db, late_permission, clock):
    from fastapi.testclient import TestClient

    app = app_with_a_route_needing("test_only_thing")
    boss, admin = (TestClient(app, base_url="https://testserver") for _ in range(2))
    sign_in_as(boss, "super-admin")
    sign_in_as(admin, "admin-1")

    assert query(dev_db, f"SELECT count(*) FROM grants WHERE user_id = '{staff_id('super-admin')}'") == [(0,)]
    assert boss.get("/api/test-only/thing").status_code == 200
    assert admin.get("/api/test-only/thing").status_code == 403
    assert "test_only_thing" in my_access(boss)["permissions"]


def test_a_grant_applies_on_the_next_request_and_a_revoked_grant_is_ignored(dev_db, late_permission):
    from fastapi.testclient import TestClient

    app = app_with_a_route_needing("test_only_thing")
    admin = TestClient(app, base_url="https://testserver")
    sign_in_as(admin, "admin-1")
    assert admin.get("/api/test-only/thing").status_code == 403

    grant = (
        "INSERT INTO grants (id, user_id, permission, grantor_id) VALUES"
        f" (gen_random_uuid(), '{staff_id('admin-1')}', 'test_only_thing', '{staff_id('super-admin')}')"
    )
    query(dev_db, grant)
    assert admin.get("/api/test-only/thing").status_code == 200  # no sign-in again

    query(dev_db, f"UPDATE grants SET revoked_at = now(), revoked_by = '{staff_id('super-admin')}'")
    assert admin.get("/api/test-only/thing").status_code == 403


def test_a_scoped_grant_holds_only_for_its_scope(dev_db):
    from fastapi.testclient import TestClient

    app = create_app()

    @app.get("/api/test-only/hotel/{hotel}")
    def hotel(hotel: str, request: __import__("fastapi").Request):
        user = request.app.state.sessions.resolve(request.cookies.get("__Host-session"))
        return {"may": request.app.state.access.may(user, "view_id_proofs", scope=hotel)}

    for scope in ('["h1"]', '"all"'):
        query(dev_db, "DELETE FROM grants")
        query(
            dev_db,
            "INSERT INTO grants (id, user_id, permission, scope, grantor_id) VALUES"
            f" (gen_random_uuid(), '{staff_id('inviter-1')}', 'view_id_proofs', '{scope}', '{staff_id('super-admin')}')",
        )
        person = TestClient(app, base_url="https://testserver")
        sign_in_as(person, "inviter-1")
        assert person.get("/api/test-only/hotel/h1").json() == {"may": True}
        assert person.get("/api/test-only/hotel/h2").json() == {"may": scope == '"all"'}


def test_a_route_that_declares_nothing_fails_the_inventory(dev_db):
    app = create_app()
    assert undeclared_routes(app) == []  # every real route declares a Permission or is listed

    @app.get("/api/forgot-to-declare")
    def forgot():
        return {}

    @app.post("/api/also-forgot")
    def forgot_too():
        return {}

    assert undeclared_routes(app) == ["GET /api/forgot-to-declare", "POST /api/also-forgot"]


def test_a_route_listed_as_public_or_needing_a_permission_passes_the_inventory(dev_db):
    app = create_app()

    @app.get("/api/costs-example")
    def costs(user=require("view_costs")):
        return {}

    assert undeclared_routes(app) == []
    assert ("GET", "/api/health") in PUBLIC


def test_refused_checks_are_logged_with_ids_and_the_route_only(make_client):
    person = make_client()
    sign_in_as(person, "admin-1")
    boss = make_client()
    sign_in_as(boss, "super-admin")

    with logs.capture() as lines:
        assert person.post("/api/people", json=NEW).status_code == 403
        assert boss.post("/api/people", json={**NEW, "name": "Zed Logcheck", "email": "zed.logcheck@example.test"}).status_code == 201

    refusals = [line for line in lines if line["event"] == "permission refused"]
    assert [(r["level"], r["user"], r["permission"], r["route"]) for r in refusals] == [
        ("warning", str(staff_id("admin-1")), "manage_people", "/api/people")
    ]
    added = [line for line in lines if line["event"] == "person added"]
    assert added and added[0]["role"] == "admin" and added[0]["by"] == str(staff_id("super-admin"))
    text = json.dumps(lines)
    for secret in (KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "Arvind Seedwell", "admin-1@seed.invalid", "Priya", "Zed Logcheck", "zed.logcheck", "example.test"):
        assert secret not in text, secret


def test_the_inventory_walks_routes_added_through_routers_too(dev_db, monkeypatch):
    from wedding_api import route_policy

    monkeypatch.setattr(route_policy, "SIGNED_IN_ONLY", frozenset())

    missing = undeclared_routes(create_app())

    assert "GET /api/auth/me" in missing  # a router-included route, found once it is no longer listed
    assert "GET /api/people" not in missing  # declares a Permission
