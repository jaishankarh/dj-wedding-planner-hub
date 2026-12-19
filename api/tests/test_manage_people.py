"""Manage people (Spec 1.1, #83): Inviters and Coordinators, Role and reporting-Admin changes,
deactivation and reactivation. Through the HTTP API against real PostgreSQL."""

import pytest
from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as, sign_in_with  # noqa: F401
from wedding_api.seed_data import staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


def pid(key):
    return str(staff_id(key))


@pytest.fixture
def boss(client):
    sign_in_as(client, "super-admin")
    return client


def person(client, key):
    return next(p for p in client.get("/api/people").json()["people"] if p["id"] == pid(key))


def new(role, **extra):
    return {"name": "Asha Newperson", "email": "asha.new@example.test", "role": role, **extra}


# --- seed ---------------------------------------------------------------------------------------

def test_seeded_inviters_report_to_an_admin_and_reseeding_keeps_a_reassignment(boss, dev_db):
    from wedding_api import ops

    for key in ("inviter-1", "inviter-2", "inviter-3", "inviter-deactivated"):
        assert person(boss, key)["reports_to"] in (pid("admin-1"), pid("admin-2")), key
    assert person(boss, "admin-1")["reports_to"] is None

    assert boss.patch(f"/api/people/{pid('inviter-1')}", json={"reports_to": pid("admin-2")}).status_code == 200
    assert ops.main(["seed"]) == 0
    assert person(boss, "inviter-1")["reports_to"] == pid("admin-2")


# --- adding ---------------------------------------------------------------------------------------

def test_add_an_inviter_with_a_reporting_admin_and_a_coordinator(boss, make_client):
    inviter = boss.post("/api/people", json=new("inviter", reports_to=pid("admin-1")))
    assert inviter.status_code == 201
    assert inviter.json()["role"] == "inviter" and inviter.json()["reports_to"] == pid("admin-1")

    coordinator = boss.post("/api/people", json=new("coordinator", email="coord.new@example.test"))
    assert coordinator.status_code == 201
    assert coordinator.json()["role"] == "coordinator" and coordinator.json()["reports_to"] is None

    newcomer = make_client()
    sign_in_with(newcomer, "coord.new@example.test")
    assert newcomer.get("/api/auth/me").json()["role"] == "coordinator"


def test_an_inviter_needs_an_active_admin_as_reporting_admin(boss):
    before = boss.get("/api/people").json()
    for reports_to in (None, pid("inviter-1"), pid("coordinator-1"), pid("super-admin"), "00000000-0000-0000-0000-000000000000", "junk"):
        body = new("inviter") if reports_to is None else new("inviter", reports_to=reports_to)
        refused = boss.post("/api/people", json=body)
        assert refused.status_code in (400, 422), reports_to
        assert refused.json()["error"] in ("reporting_admin_required", "invalid_request")
    valid = boss.post("/api/people", json=new("inviter", reports_to=pid("admin-1")))
    assert valid.status_code == 201  # sanity: valid still works
    assert len(boss.get("/api/people").json()["people"]) == len(before["people"]) + 1


def test_an_inactive_admin_cannot_be_a_reporting_admin(boss, dev_db):
    query(dev_db, f"UPDATE users SET active = false WHERE id = '{pid('admin-2')}'")
    refused = boss.post("/api/people", json=new("inviter", reports_to=pid("admin-2")))
    assert refused.status_code == 400 and refused.json() == {"error": "reporting_admin_required"}


def test_only_inviters_have_a_reporting_admin(boss):
    refused = boss.post("/api/people", json=new("coordinator", reports_to=pid("admin-1")))
    assert refused.status_code == 400 and refused.json() == {"error": "reporting_admin_not_applicable"}


# --- changing -------------------------------------------------------------------------------------

def test_change_a_role_keeps_individual_grants_ends_sessions_and_applies_at_once(boss, make_client, dev_db):
    coordinator = make_client()
    sign_in_as(coordinator, "coordinator-1")
    other_device = make_client()
    sign_in_as(other_device, "coordinator-1")
    query(
        dev_db,
        "INSERT INTO grants (id, user_id, permission, scope, grantor_id, source)"
        f" VALUES (gen_random_uuid(), '{pid('coordinator-1')}', 'view_costs', NULL, '{pid('super-admin')}', 'direct')",
    )

    changed = boss.patch(f"/api/people/{pid('coordinator-1')}", json={"role": "admin"})

    assert changed.status_code == 200 and changed.json()["role"] == "admin"
    assert coordinator.get("/api/my-access").status_code == 401
    assert other_device.get("/api/my-access").status_code == 401
    again = make_client()
    sign_in_as(again, "coordinator-1")
    held = again.get("/api/my-access").json()
    assert held["role"] == "admin" and "view_costs" in held["permissions"] and "manage_households" in held["permissions"]


def test_a_change_to_inviter_needs_a_reporting_admin_and_away_from_inviter_clears_it(boss):
    assert boss.patch(f"/api/people/{pid('coordinator-1')}", json={"role": "inviter"}).json() == {"error": "reporting_admin_required"}
    ok = boss.patch(f"/api/people/{pid('coordinator-1')}", json={"role": "inviter", "reports_to": pid("admin-2")})
    assert ok.status_code == 200 and ok.json()["reports_to"] == pid("admin-2")

    back = boss.patch(f"/api/people/{pid('coordinator-1')}", json={"role": "coordinator"})
    assert back.status_code == 200 and back.json()["reports_to"] is None


def test_nobody_can_be_their_own_reporting_admin(boss):
    admin = boss.post("/api/people", json=new("admin")).json()  # a new Admin has no Inviters, so the Role change itself is allowed

    refused = boss.patch(f"/api/people/{admin['id']}", json={"role": "inviter", "reports_to": admin["id"]})

    assert refused.status_code == 400 and refused.json() == {"error": "reporting_admin_required"}
    assert person_by_id(boss, admin["id"])["role"] == "admin"


def person_by_id(client, person_id):
    return next(p for p in client.get("/api/people").json()["people"] if p["id"] == person_id)


def test_change_the_reporting_admin_without_ending_sessions(boss, make_client):
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")
    changed = boss.patch(f"/api/people/{pid('inviter-1')}", json={"reports_to": pid("admin-2")})
    assert changed.status_code == 200 and changed.json()["reports_to"] == pid("admin-2")
    assert inviter.get("/api/my-access").status_code == 200

    assert boss.patch(f"/api/people/{pid('inviter-1')}", json={"reports_to": pid("inviter-2")}).status_code == 400
    assert boss.patch(f"/api/people/{pid('admin-1')}", json={"reports_to": pid("admin-2")}).json() == {"error": "reporting_admin_not_applicable"}


def test_no_second_super_admin_and_the_super_admin_cannot_be_changed_or_deactivated(boss):
    for role in ("super_admin", "guest", "nonsense"):
        refused = boss.patch(f"/api/people/{pid('admin-1')}", json={"role": role})
        assert refused.status_code == 400 and refused.json() == {"error": "role_not_assignable"}
    for call in (
        lambda: boss.patch(f"/api/people/{pid('super-admin')}", json={"role": "admin"}),
        lambda: boss.post(f"/api/people/{pid('super-admin')}/deactivate"),
    ):
        refused = call()
        assert refused.status_code == 409 and refused.json() == {"error": "super_admin_fixed"}
    assert person(boss, "super-admin")["role"] == "super_admin" and person(boss, "super-admin")["active"]


def test_an_admin_with_inviters_cannot_lose_the_role_or_be_deactivated_until_reassigned(boss):
    for call in (
        lambda: boss.patch(f"/api/people/{pid('admin-1')}", json={"role": "coordinator"}),
        lambda: boss.post(f"/api/people/{pid('admin-1')}/deactivate"),
    ):
        refused = call()
        assert refused.status_code == 409 and refused.json() == {"error": "admin_has_inviters"}
    assert person(boss, "admin-1")["role"] == "admin" and person(boss, "admin-1")["active"]

    for key in ("inviter-1", "inviter-2"):
        assert boss.patch(f"/api/people/{pid(key)}", json={"reports_to": pid("admin-2")}).status_code == 200
    assert boss.post(f"/api/people/{pid('admin-1')}/deactivate").status_code == 200


def test_unknown_person_and_bad_input(boss):
    missing = "00000000-0000-0000-0000-000000000000"
    assert boss.patch(f"/api/people/{missing}", json={"role": "admin"}).status_code == 404
    assert boss.post(f"/api/people/{missing}/deactivate").status_code == 404
    assert boss.post(f"/api/people/{missing}/reactivate").status_code == 404
    assert boss.patch(f"/api/people/{pid('admin-1')}", json={}).status_code == 422


# --- deactivation ---------------------------------------------------------------------------------

def test_deactivation_signs_out_every_device_and_reactivation_restores_sign_in(boss, make_client):
    phone, laptop = make_client(), make_client()
    sign_in_as(phone, "coordinator-1")
    sign_in_as(laptop, "coordinator-1")

    off = boss.post(f"/api/people/{pid('coordinator-1')}/deactivate")
    assert off.status_code == 200 and off.json()["active"] is False
    assert phone.get("/api/my-access").status_code == 401 and laptop.get("/api/my-access").status_code == 401
    assert person(boss, "coordinator-1")["name"] == "Divya Samplekar"  # history keeps the name

    on = boss.post(f"/api/people/{pid('coordinator-1')}/reactivate")
    assert on.status_code == 200 and on.json()["active"] is True
    back = make_client()
    sign_in_as(back, "coordinator-1")
    assert back.get("/api/my-access").status_code == 200


def test_reactivating_an_inviter_needs_an_active_admin(boss, dev_db):
    assert boss.post(f"/api/people/{pid('inviter-deactivated')}/reactivate").status_code == 200
    assert boss.post(f"/api/people/{pid('inviter-deactivated')}/deactivate").status_code == 200
    query(dev_db, f"UPDATE users SET active = false WHERE id = '{pid('admin-2')}'")
    refused = boss.post(f"/api/people/{pid('inviter-deactivated')}/reactivate")
    assert refused.status_code == 409 and refused.json() == {"error": "reporting_admin_inactive"}


def test_there_is_no_delete(boss):
    assert boss.delete(f"/api/people/{pid('coordinator-1')}").status_code == 405


# --- who may -------------------------------------------------------------------------------------

def test_everyone_but_the_super_admin_is_refused_and_nothing_changes(make_client, boss):
    calls = [
        ("post", "/api/people", new("coordinator")),
        ("patch", f"/api/people/{pid('inviter-1')}", {"role": "coordinator"}),
        ("post", f"/api/people/{pid('inviter-1')}/deactivate", None),
        ("post", f"/api/people/{pid('inviter-deactivated')}/reactivate", None),
    ]
    for key in ("admin-1", "inviter-1", "coordinator-1"):
        who = make_client()
        sign_in_as(who, key)
        for method, path, body in calls:
            r = getattr(who, method)(path, json=body) if body is not None else getattr(who, method)(path)
            assert r.status_code == 403 and r.json() == FORBIDDEN, (key, path)
    assert person(boss, "inviter-1")["role"] == "inviter" and person(boss, "inviter-1")["active"]
    assert person(boss, "inviter-deactivated")["active"] is False
    assert not [p for p in boss.get("/api/people").json()["people"] if p["name"] == "Asha Newperson"]


def test_signed_out_callers_get_a_bare_401(client):
    for r in (
        client.patch(f"/api/people/{pid('inviter-1')}", json={"role": "admin"}),
        client.post(f"/api/people/{pid('inviter-1')}/deactivate"),
        client.post(f"/api/people/{pid('inviter-1')}/reactivate"),
    ):
        assert r.status_code == 401 and r.content == b""
