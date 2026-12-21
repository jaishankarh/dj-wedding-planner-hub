"""Hot Periods with warm pings (Spec 4.5, #185), through the HTTP API against a real PostgreSQL
with the seed wedding and the fake scheduler. The test clock says 4 Jan 2027, 09:00 UTC (14:30 in
India). admin-1 holds Manage Hot Periods by Role; inviter-1 does not."""

import pytest
from fastapi.testclient import TestClient

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs, permissions
from wedding_api.app import create_app
from wedding_api.route_policy import FORBIDDEN_BODY, undeclared_routes
from wedding_api.seed_data import staff_id

EVENING = {"name": "Bulk send evening", "starts_at": "2027-01-05T18:00", "ends_at": "2027-01-06T00:00"}


@pytest.fixture
def admin(make_client):
    person = make_client()
    sign_in_as(person, "admin-1")
    for seeded in person.get("/api/hot-periods").json()["hot_periods"]:  # the Ceremony defaults have their own tests (#193)
        assert person.delete(f"/api/hot-periods/{seeded['id']}").status_code == 204
    return person


def scheduler(person):
    return person.app.state.providers.scheduler


def add(person, **changes):
    return person.post("/api/hot-periods", json={**EVENING, **changes})


def listed(person):
    return person.get("/api/hot-periods").json()["hot_periods"]


# ---- Add, edit, switch off, delete change the schedules ------------------------------------------


def test_adding_a_hot_period_creates_one_five_minute_schedule_in_india_time(admin):
    made = add(admin)

    assert made.status_code == 201
    body = made.json()
    assert body["name"] == "Bulk send evening"
    assert (body["state"], body["schedule"], body["enabled"]) == ("upcoming", "in_place", True)
    [(name, schedule)] = scheduler(admin).schedules().items()
    assert name == body["schedule_name"]
    assert schedule["expression"] == "rate(5 minutes)"
    assert schedule["timezone"] == "Asia/Kolkata"
    assert schedule["starts_at"] == "2027-01-05T12:30:00+00:00"  # 18:00 in India
    assert schedule["ends_at"] == "2027-01-05T18:30:00+00:00"
    assert schedule["payload"] == {"command": "warm-ping"}
    assert listed(admin) == [body]


def test_a_hot_period_in_progress_is_active_and_one_that_ends_before_now_is_refused(admin):
    active = add(admin, starts_at="2027-01-04T12:00", ends_at="2027-01-04T23:00")
    assert active.json()["state"] == "active"

    past = add(admin, starts_at="2027-01-03T12:00", ends_at="2027-01-04T08:00")
    assert past.status_code == 422
    assert past.json() == {"error": "ends_in_the_past"}
    assert len(scheduler(admin).schedules()) == 1


@pytest.mark.parametrize(
    "bad, code",
    [
        ({"name": "  "}, "invalid_name"),
        ({"name": "x" * 81}, "invalid_name"),
        ({"starts_at": "next tuesday"}, "invalid_time"),
        ({"ends_at": "2027-01-05T18:00"}, "ends_before_start"),
        ({"ends_at": "2027-02-20T18:00"}, "too_long"),
    ],
)
def test_an_invalid_hot_period_is_refused_and_schedules_nothing(admin, bad, code):
    refused = add(admin, **bad)

    assert refused.status_code == 422
    assert refused.json() == {"error": code}
    assert scheduler(admin).schedules() == {}
    assert listed(admin) == []


def test_editing_moves_the_schedule_to_the_new_times(admin):
    made = add(admin).json()

    edited = admin.patch(
        f"/api/hot-periods/{made['id']}", json={"name": "Dinner", "starts_at": "2027-01-06T19:00", "ends_at": "2027-01-06T23:30"}
    )

    assert edited.status_code == 200
    assert (edited.json()["name"], edited.json()["schedule"]) == ("Dinner", "in_place")
    [schedule] = scheduler(admin).schedules().values()
    assert (schedule["starts_at"], schedule["ends_at"]) == ("2027-01-06T13:30:00+00:00", "2027-01-06T18:00:00+00:00")


def test_switching_off_removes_the_schedule_and_switching_on_puts_it_back(admin):
    made = add(admin).json()

    off = admin.patch(f"/api/hot-periods/{made['id']}", json={"enabled": False})
    assert off.json()["state"] == "off"
    assert off.json()["schedule"] == "deleted"
    assert scheduler(admin).schedules() == {}

    on = admin.patch(f"/api/hot-periods/{made['id']}", json={"enabled": True})
    assert (on.json()["state"], on.json()["schedule"]) == ("upcoming", "in_place")
    assert len(scheduler(admin).schedules()) == 1


def test_deleting_removes_the_row_and_the_schedule(admin):
    made = add(admin).json()

    gone = admin.delete(f"/api/hot-periods/{made['id']}")

    assert gone.status_code == 204
    assert listed(admin) == []
    assert scheduler(admin).schedules() == {}
    assert admin.delete(f"/api/hot-periods/{made['id']}").status_code == 404


def test_an_ended_hot_period_keeps_its_row_and_loses_its_schedule(admin, clock):
    add(admin)
    assert len(scheduler(admin).schedules()) == 1

    clock.advance(days=3)  # 7 Jan: the period ended on the 6th

    [ended] = listed(admin)
    assert (ended["state"], ended["schedule"]) == ("ended", "deleted")
    assert scheduler(admin).schedules() == {}
    renamed = admin.patch(f"/api/hot-periods/{ended['id']}", json={"name": "Too late"})
    assert (renamed.status_code, renamed.json()) == (409, {"error": "already_ended"})


# ---- A scheduler failure leaves "not in place"; Retry fixes it -------------------------------------


def test_a_scheduler_failure_leaves_it_not_in_place_and_retry_puts_it_in_place(admin):
    scheduler(admin).failing = True

    made = add(admin)

    assert made.status_code == 201  # the Hot Period is saved; its schedule is not
    assert made.json()["schedule"] == "not_in_place"
    assert scheduler(admin).schedules() == {}

    still = admin.post(f"/api/hot-periods/{made.json()['id']}/retry")
    assert still.json()["schedule"] == "not_in_place"

    scheduler(admin).failing = False
    fixed = admin.post(f"/api/hot-periods/{made.json()['id']}/retry")
    assert fixed.status_code == 200
    assert fixed.json()["schedule"] == "in_place"
    assert len(scheduler(admin).schedules()) == 1


def test_a_failed_edit_leaves_not_in_place_and_a_failed_delete_keeps_the_row(admin):
    made = add(admin).json()
    scheduler(admin).failing = True

    edited = admin.patch(f"/api/hot-periods/{made['id']}", json={"ends_at": "2027-01-06T01:00"})
    assert edited.json()["schedule"] == "not_in_place"

    refused = admin.delete(f"/api/hot-periods/{made['id']}")
    assert (refused.status_code, refused.json()) == (502, {"error": "scheduler_unavailable"})
    [kept] = listed(admin)
    assert (kept["enabled"], kept["schedule"]) == (False, "not_in_place")  # switched off, schedule still to remove

    scheduler(admin).failing = False
    assert admin.post(f"/api/hot-periods/{made['id']}/retry").json()["schedule"] == "deleted"
    assert admin.delete(f"/api/hot-periods/{made['id']}").status_code == 204
    assert scheduler(admin).schedules() == {}


def test_failures_are_logged_by_code_only(admin):
    scheduler(admin).failing = True
    with logs.capture() as lines:
        add(admin)

    [line] = [line for line in lines if line["event"] == "hot period schedule failed"]
    assert line["level"] == "warning"
    assert set(line) - {"time", "level", "environment", "component", "release", "request_id", "event"} == {"id", "by", "code"}


# ---- Permission ------------------------------------------------------------------------------------


def test_the_permission_is_registered_for_admins_and_the_super_admin(make_client):
    entry = permissions.REGISTRY["manage_hot_periods"]
    assert (entry.group, entry.default_roles) == ("Setup", frozenset({"admin"}))
    for key in ("super-admin", "admin-1"):
        person = make_client()
        sign_in_as(person, key)
        assert person.get("/api/hot-periods").status_code == 200


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_without_the_permission_every_route_is_403_with_no_data(make_client, admin, key):
    made = add(admin).json()
    person = make_client()
    sign_in_as(person, key)
    calls = [
        person.get("/api/hot-periods"),
        person.post("/api/hot-periods", json=EVENING),
        person.patch(f"/api/hot-periods/{made['id']}", json={"enabled": False}),
        person.post(f"/api/hot-periods/{made['id']}/retry"),
        person.delete(f"/api/hot-periods/{made['id']}"),
    ]

    for response in calls:
        assert (response.status_code, response.json()) == (403, FORBIDDEN_BODY)
    assert len(listed(admin)) == 1  # nothing changed
    assert len(scheduler(admin).schedules()) == 1


def test_signed_out_is_401(client):
    assert client.get("/api/hot-periods").status_code == 401
    assert client.post("/api/hot-periods", json=EVENING).status_code == 401


def test_the_route_inventory_covers_the_hot_period_routes(dev_db):
    assert undeclared_routes(create_app()) == []


def test_a_grant_of_the_permission_lets_an_inviter_in(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")
    granted = boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "manage_hot_periods"})
    assert granted.status_code == 201
    person = make_client()
    sign_in_as(person, "inviter-1")

    assert person.get("/api/hot-periods").status_code == 200


# ---- The warm ping ---------------------------------------------------------------------------------


def test_the_warm_ping_reaches_the_api_runs_the_cheap_check_and_logs_one_line(client):
    with logs.capture() as lines:
        response = client.post("/events", json={"command": "warm-ping"})

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    [line] = [line for line in lines if line.get("event") == "warm ping"]
    assert line["result"] == "ok"
    assert set(line) - {"time", "level", "environment", "component", "release", "request_id", "event"} == {"result"}
    # One line: the ping's own, and not the generic per-request line besides it.
    assert [line["event"] for line in lines if line["event"] in ("warm ping", "request")] == ["warm ping"]


def test_the_warm_ping_touches_no_household_data(client):
    client_query = client.app.state.engine
    statements = []

    from sqlalchemy import event

    event.listen(client_query, "before_cursor_execute", lambda conn, cur, statement, *rest: statements.append(statement))
    client.post("/events", json={"command": "warm-ping"})

    assert [s.strip().lower() for s in statements] == ["select 1"]


def test_an_unknown_event_is_refused(client):
    assert client.post("/events", json={"command": "something-else"}).status_code == 400
    assert client.post("/events", content=b"not json").status_code == 400


def test_the_warm_ping_reports_an_unreachable_database_without_details(dev_db, make_client, monkeypatch):
    person = make_client()
    monkeypatch.setattr(person.app.state, "engine", None)
    with logs.capture() as lines:
        response = person.post("/events", json={"command": "warm-ping"})

    assert response.status_code == 503
    [line] = [line for line in lines if line.get("event") == "warm ping"]
    assert line["result"] == "database-unreachable"


def test_the_table_has_a_nullable_ceremony_id_for_ceremony_defaults(dev_db):
    columns = {row[0]: row[1] for row in query(dev_db, "SELECT column_name, is_nullable FROM information_schema.columns WHERE table_name = 'hot_periods'")}

    assert columns["ceremony_id"] == "YES"
    assert {"name", "starts_at", "ends_at", "enabled", "schedule_name", "schedule_state", "created_by", "updated_by"} <= set(columns)
