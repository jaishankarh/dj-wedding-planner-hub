"""Vendors and Vehicle Types (Spec 6.1, #306), through the HTTP API against a real PostgreSQL with the seed
wedding. admin-1 holds Manage Bookings only; admin-2 holds Manage Setup (no View Costs); the Super Admin holds
every Permission."""

import json
import logging

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_my_access import grant
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
VENDOR = {"name": "Lognot Florists", "kind": "decorator", "cities": ["Puducherry", "Chennai"], "contact_phone": "+91 99999 11111", "contact_email": "lognot@example.com"}
CAB = {"name": "Minibus", "seats": 8, "step_free": True, "cities": ["Chennai"]}


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def setup_holder(make_client):
    return signed_in(make_client, "admin-2")


@pytest.fixture
def booker(make_client):
    return signed_in(make_client, "admin-1")


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def by_name(rows, name):
    return next(r for r in rows if r["name"] == name)


# ---- seed ------------------------------------------------------------------------------------------


def test_the_seed_has_invented_vendors_and_the_three_vehicle_types(boss):
    vendors = boss.get("/api/vendors").json()["vendors"]
    assert {"caterer", "cab_agency"} <= {v["kind"] for v in vendors}
    types = boss.get("/api/vehicle-types").json()["vehicle_types"]
    assert {(t["name"], t["seats"]) for t in types} == {("Sedan", 4), ("SUV", 6), ("Tempo Traveller", 12)}
    assert by_name(types, "Tempo Traveller")["wheelchair_ready"] is True


# ---- vendors ---------------------------------------------------------------------------------------


def test_a_manage_setup_holder_adds_edits_filters_and_deactivates_a_vendor(setup_holder):
    made = setup_holder.post("/api/vendors", json=VENDOR)
    assert made.status_code == 201
    vendor = made.json()
    assert vendor["active"] is True and vendor["cities"] == ["Puducherry", "Chennai"] and vendor["all_cities"] is False
    assert setup_holder.get(f"/api/vendors/{vendor['id']}").json() == vendor

    changed = setup_holder.patch(f"/api/vendors/{vendor['id']}", json={"note": "Invented", "all_cities": True})
    assert changed.status_code == 200
    assert changed.json()["note"] == "Invented" and changed.json()["all_cities"] is True and changed.json()["cities"] == []

    mine = setup_holder.get("/api/vendors", params={"kind": "decorator", "city": "mysuru"}).json()["vendors"]
    assert vendor["id"] in {v["id"] for v in mine}  # all cities reaches every city

    off = setup_holder.patch(f"/api/vendors/{vendor['id']}", json={"active": False})
    assert off.json()["active"] is False
    assert vendor["id"] not in {v["id"] for v in setup_holder.get("/api/vendors", params={"active": "true"}).json()["vendors"]}
    assert setup_holder.get(f"/api/vendors/{vendor['id']}").status_code == 200  # never deleted
    assert setup_holder.delete(f"/api/vendors/{vendor['id']}").status_code == 405


def test_vendor_validation_names_the_field_and_never_echoes_the_value(setup_holder):
    for bad in ({**VENDOR, "kind": "spaceport"}, {**VENDOR, "name": "  "}, {**VENDOR, "cities": "Chennai"}, {**VENDOR, "contact_email": "no-at-sign-lognot"}, {"kind": "caterer"}):
        answer = setup_holder.post("/api/vendors", json=bad)
        assert answer.status_code == 422 and answer.json()["error"] == "invalid_request"
        assert "lognot" not in answer.text.lower() and "spaceport" not in answer.text
    assert setup_holder.get("/api/vendors/not-a-uuid").status_code == 404


def test_a_booker_reads_but_cannot_write(booker, setup_holder):
    vendor = setup_holder.post("/api/vendors", json=VENDOR).json()
    assert booker.get("/api/vendors").status_code == 200
    assert booker.get(f"/api/vendors/{vendor['id']}").status_code == 200
    assert booker.post("/api/vendors", json=VENDOR).status_code == 403
    assert booker.patch(f"/api/vendors/{vendor['id']}", json={"active": False}).json() == FORBIDDEN


@pytest.mark.parametrize("who", ["coordinator-1", "inviter-1"])
def test_coordinators_and_inviters_are_refused_every_route(make_client, setup_holder, who):
    vendor = setup_holder.post("/api/vendors", json=VENDOR).json()
    cab = setup_holder.post("/api/vehicle-types", json=CAB).json()
    person = signed_in(make_client, who)
    for method, path in (
        ("get", "/api/vendors"), ("post", "/api/vendors"), ("get", f"/api/vendors/{vendor['id']}"), ("patch", f"/api/vendors/{vendor['id']}"),
        ("get", "/api/vehicle-types"), ("post", "/api/vehicle-types"), ("get", f"/api/vehicle-types/{cab['id']}"), ("patch", f"/api/vehicle-types/{cab['id']}"),
    ):
        answer = getattr(person, method)(path, **({} if method == "get" else {"json": {}}))
        assert answer.status_code == 403 and answer.json() == FORBIDDEN, (method, path)


# ---- vehicle types ---------------------------------------------------------------------------------


def test_seats_must_be_at_least_one_and_wheelchair_ready_implies_step_free(setup_holder):
    zero = setup_holder.post("/api/vehicle-types", json={**CAB, "seats": 0})
    assert zero.status_code == 422 and zero.json()["error"] == "seats_below_one"
    assert setup_holder.post("/api/vehicle-types", json={**CAB, "seats": "six"}).json()["error"] == "invalid_request"

    chair = setup_holder.post("/api/vehicle-types", json={**CAB, "step_free": False, "wheelchair_ready": True})
    assert chair.status_code == 422 and chair.json()["error"] == "wheelchair_needs_step_free"

    made = setup_holder.post("/api/vehicle-types", json={**CAB, "wheelchair_ready": True}).json()
    assert made["step_free"] and made["wheelchair_ready"]
    # Clearing step-free while it stays wheelchair-ready is the same refusal; clearing both is fine.
    assert setup_holder.patch(f"/api/vehicle-types/{made['id']}", json={"step_free": False}).json()["error"] == "wheelchair_needs_step_free"
    both = setup_holder.patch(f"/api/vehicle-types/{made['id']}", json={"step_free": False, "wheelchair_ready": False})
    assert both.status_code == 200 and both.json()["step_free"] is False
    assert setup_holder.patch(f"/api/vehicle-types/{made['id']}", json={"seats": 0}).json()["error"] == "seats_below_one"


def test_prices_are_absent_without_view_costs_and_refused_on_write(setup_holder, boss, dev_db):
    made = setup_holder.post("/api/vehicle-types", json=CAB)
    assert made.status_code == 201 and "usual_price_per_trip" not in made.json()
    for body in ({**CAB, "usual_price_per_trip": 100}, {**CAB, "usual_price_per_trip": None}):
        refused = setup_holder.post("/api/vehicle-types", json=body)
        assert refused.status_code == 422 and refused.json() == {"error": "price_needs_view_costs"}
    cab_id = made.json()["id"]
    assert setup_holder.patch(f"/api/vehicle-types/{cab_id}", json={"usual_price_per_trip": 5}).json()["error"] == "price_needs_view_costs"
    for answer in (setup_holder.get("/api/vehicle-types").text, setup_holder.get(f"/api/vehicle-types/{cab_id}").text):
        assert "usual_price" not in answer

    priced = boss.post("/api/vehicle-types", json={**CAB, "name": "Priced", "usual_price_per_trip": 3200})
    assert priced.status_code == 201 and priced.json()["usual_price_per_trip"] == 3200
    assert by_name(boss.get("/api/vehicle-types").json()["vehicle_types"], "SUV")["usual_price_per_trip"] == 4000
    assert boss.patch(f"/api/vehicle-types/{priced.json()['id']}", json={"usual_price_per_trip": None}).json()["usual_price_per_trip"] is None
    assert "usual_price" not in setup_holder.get(f"/api/vehicle-types/{priced.json()['id']}").text  # still hidden for them
    assert boss.post("/api/vehicle-types", json={**CAB, "usual_price_per_trip": -1}).json()["error"] == "invalid_request"

    grant(dev_db, "admin-2", "view_costs")  # a grant takes effect at once
    assert "usual_price_per_trip" in setup_holder.get(f"/api/vehicle-types/{cab_id}").json()


def test_a_vehicle_type_is_deactivated_and_filtered_by_city(setup_holder):
    cab = setup_holder.post("/api/vehicle-types", json=CAB).json()
    assert cab["id"] in {t["id"] for t in setup_holder.get("/api/vehicle-types", params={"city": "chennai"}).json()["vehicle_types"]}
    assert cab["id"] not in {t["id"] for t in setup_holder.get("/api/vehicle-types", params={"city": "Hosur"}).json()["vehicle_types"]}
    setup_holder.patch(f"/api/vehicle-types/{cab['id']}", json={"active": False})
    assert cab["id"] not in {t["id"] for t in setup_holder.get("/api/vehicle-types", params={"active": "true"}).json()["vehicle_types"]}
    assert setup_holder.get("/api/vehicle-types", params={"active": "maybe"}).status_code == 422


# ---- logs and the database's own rules ---------------------------------------------------------------


def test_contacts_names_and_the_known_guest_never_reach_a_log_line(setup_holder, caplog):
    caplog.set_level(logging.DEBUG)
    with logs.capture() as lines:
        made = setup_holder.post("/api/vendors", json=VENDOR).json()
        setup_holder.patch(f"/api/vendors/{made['id']}", json={"note": "lognot note", "contact_phone": "+91 88888 22222"})
        setup_holder.post("/api/vendors", json={**VENDOR, "kind": "nope"})
        setup_holder.post("/api/vehicle-types", json={**CAB, "name": "Lognot Van", "seats": 0})
    written = json.dumps(lines) + "\n".join(r.getMessage() for r in caplog.records if r.name != "httpx")
    for secret in ("Lognot", "lognot", "99999", "88888", KNOWN_SEED_GUEST["name"]):
        assert secret not in written
    assert any(line.get("event") == "vendor added" for line in lines)


def test_the_database_enforces_seats_and_wheelchair_rules(dev_db):
    import sqlalchemy as sa

    insert = "INSERT INTO vehicle_types (id, name, seats, step_free, wheelchair_ready) VALUES (gen_random_uuid(), 'X', {s}, {f}, {w})"
    for bad in (insert.format(s=0, f="false", w="false"), insert.format(s=4, f="false", w="true")):
        with pytest.raises(sa.exc.IntegrityError):
            query(dev_db, bad)
    with pytest.raises(sa.exc.IntegrityError):
        query(dev_db, "INSERT INTO vendors (id, name, kind) VALUES (gen_random_uuid(), 'X', 'spaceport')")
