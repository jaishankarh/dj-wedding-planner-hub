"""Ceremonies and Ceremony Kinds (Spec 3.1, #181), through the HTTP API against a real PostgreSQL
with the seed wedding. admin-2 holds Manage Setup in the seed; admin-1 does not."""

import json
import uuid

import pytest

from conftest import query, roles_env
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, ops
from wedding_api.seed_data import staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
SCHEDULE_FIELDS = ("date", "start_time", "venue", "city")


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


@pytest.fixture
def setup_holder(make_client):
    return signed_in(make_client, "admin-2")


def add(person, name="Sangeet night", kind="marriage"):
    return person.post("/api/ceremonies", json={"name": name, "kind": kind})


def names(person):
    return [c["name"] for c in person.get("/api/ceremonies").json()["ceremonies"]]


# ---- Kinds ---------------------------------------------------------------------------------------


def test_a_fresh_migrate_without_seed_has_both_kinds_and_no_ceremonies(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT key, label, default_city FROM ceremony_kinds ORDER BY key") == [
        ("marriage", "Marriage", "Bengaluru"),
        ("reception_party", "Reception & Party", "Puducherry"),
    ]
    assert query(empty_db, "SELECT count(*) FROM ceremonies") == [(0,)]


@pytest.mark.parametrize("key", ["super-admin", "admin-1", "inviter-1", "coordinator-1"])
def test_every_staff_role_reads_the_kinds_with_their_default_cities(make_client, key):
    kinds = signed_in(make_client, key).get("/api/ceremony-kinds")

    assert kinds.status_code == 200
    assert [(k["key"], k["label"], k["default_city"]) for k in kinds.json()["kinds"]] == [
        ("marriage", "Marriage", "Bengaluru"),
        ("reception_party", "Reception & Party", "Puducherry"),
    ]


# ---- Adding a Ceremony ---------------------------------------------------------------------------


def test_a_manage_setup_holder_adds_a_ceremony_with_the_kinds_city_and_nothing_announced(setup_holder):
    made = add(setup_holder, "Sangeet night", "reception_party")

    assert made.status_code == 201
    body = made.json()
    assert uuid.UUID(body["id"])
    assert (body["name"], body["kind"], body["kind_label"], body["city"]) == ("Sangeet night", "reception_party", "Reception & Party", "Puducherry")
    assert (body["date"], body["start_time"], body["venue"], body["dated"]) == (None, None, None, False)
    assert "Sangeet night" in names(setup_holder)


def test_the_super_admin_holds_manage_setup_and_adds_one_too(boss):
    assert add(boss, "Haldi at home").status_code == 201


def test_names_are_trimmed_and_must_be_1_to_80_characters_without_echoing_them(setup_holder):
    assert add(setup_holder, "  Mehendi  ").json()["name"] == "Mehendi"
    for bad in ("", "   ", "x" * 81):
        refused = add(setup_holder, bad)
        assert refused.status_code == 422 and refused.json() == {"error": "invalid_name"}
    assert add(setup_holder, "x" * 80).status_code == 201


def test_an_unknown_kind_is_refused(setup_holder):
    refused = add(setup_holder, "Party", "cocktails")

    assert refused.status_code == 422 and refused.json() == {"error": "unknown_kind"}


@pytest.mark.parametrize("field,value", [("date", "2027-02-14"), ("start_time", "09:30"), ("venue", "Secret Garden Hall"), ("city", "Mysuru")])
def test_a_schedule_field_in_a_create_is_refused_and_nothing_is_added(setup_holder, field, value):
    before = names(setup_holder)

    refused = setup_holder.post("/api/ceremonies", json={"name": "Sneaky", "kind": "marriage", field: value})

    assert refused.status_code == 422 and refused.json() == {"error": "schedule_change_required"}
    assert value not in refused.text
    assert names(setup_holder) == before


def test_an_unexpected_field_or_a_non_object_body_is_an_invalid_request(setup_holder):
    assert setup_holder.post("/api/ceremonies", json={"name": "A", "kind": "marriage", "colour": "red"}).json() == {"error": "invalid_request"}
    assert setup_holder.post("/api/ceremonies", json=["A"]).status_code == 422
    assert setup_holder.post("/api/ceremonies", json={"name": 5, "kind": "marriage"}).json() == {"error": "invalid_name"}


# ---- Editing a Ceremony --------------------------------------------------------------------------


def test_renaming_keeps_everything_else(setup_holder):
    made = add(setup_holder, "Mehendi").json()

    renamed = setup_holder.patch(f"/api/ceremonies/{made['id']}", json={"name": "Mehendi & Sangeet"})

    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Mehendi & Sangeet"
    assert (renamed.json()["kind"], renamed.json()["city"]) == ("marriage", "Bengaluru")


def test_changing_the_kind_never_moves_the_city_and_says_when_they_differ(setup_holder):
    made = add(setup_holder, "Cocktails", "marriage").json()

    moved = setup_holder.patch(f"/api/ceremonies/{made['id']}", json={"kind": "reception_party"})

    assert moved.status_code == 200
    assert (moved.json()["kind"], moved.json()["city"], moved.json()["kind_city_differs"]) == ("reception_party", "Bengaluru", True)
    back = setup_holder.patch(f"/api/ceremonies/{made['id']}", json={"kind": "marriage"})
    assert back.json()["kind_city_differs"] is False


@pytest.mark.parametrize("field,value", [("date", "2027-02-14"), ("start_time", "09:30"), ("venue", "Secret Garden Hall"), ("city", "Mysuru")])
def test_a_schedule_field_in_an_edit_is_refused_and_nothing_changes(setup_holder, field, value):
    made = add(setup_holder, "Haldi").json()

    refused = setup_holder.patch(f"/api/ceremonies/{made['id']}", json={"name": "Renamed", field: value})

    assert refused.status_code == 422 and refused.json() == {"error": "schedule_change_required"}
    detail = setup_holder.get(f"/api/ceremonies/{made['id']}").json()
    assert (detail["name"], detail[field]) == ("Haldi", made[field])


def test_editing_an_unknown_ceremony_is_404(setup_holder):
    for target in (uuid.uuid4(), "not-a-uuid"):
        missing = setup_holder.patch(f"/api/ceremonies/{target}", json={"name": "X"})
        assert missing.status_code == 404 and missing.json() == {"error": "not_found"}


def test_an_empty_edit_is_nothing_to_change(setup_holder):
    made = add(setup_holder).json()

    assert setup_holder.patch(f"/api/ceremonies/{made['id']}", json={}).json() == {"error": "nothing_changes"}


# ---- Reading ---------------------------------------------------------------------------------------


def undate_the_seed(dev_db):
    query(dev_db, "UPDATE ceremonies SET date = NULL, start_time = NULL")


def test_the_list_is_in_programme_order_dated_by_date_and_time_then_to_be_announced(setup_holder, dev_db):
    undate_the_seed(dev_db)
    late, early_evening, early_morning, undated = (add(setup_holder, n).json()["id"] for n in ("Late", "Evening", "Morning", "Later"))
    # The schedule is only ever written by a confirmed Schedule Change (#184); set it here directly to test the order.
    query(dev_db, f"UPDATE ceremonies SET date = '2027-03-02' WHERE id = '{late}'")
    query(dev_db, f"UPDATE ceremonies SET date = '2027-03-01', start_time = '18:00' WHERE id = '{early_evening}'")
    query(dev_db, f"UPDATE ceremonies SET date = '2027-03-01', start_time = '07:30', city = 'Mysuru' WHERE id = '{early_morning}'")

    listing = setup_holder.get("/api/ceremonies").json()
    order = [c["name"] for c in listing["ceremonies"]]

    assert order[:3] == ["Morning", "Evening", "Late"]
    assert order.index("Later") > 2
    assert all(c["date"] is None for c in listing["ceremonies"][3:])
    morning = listing["ceremonies"][0]
    assert (morning["date"], morning["start_time"], morning["city"], morning["dated"]) == ("2027-03-01", "07:30", "Mysuru", True)
    assert listing["first_ceremony_date"] == "2027-03-01"
    assert listing["undated_count"] == len(listing["ceremonies"]) - 3
    assert undated


def test_with_nothing_dated_there_is_no_first_ceremony_date(setup_holder, dev_db):
    undate_the_seed(dev_db)
    listing = setup_holder.get("/api/ceremonies").json()

    assert listing["first_ceremony_date"] is None
    assert listing["undated_count"] == len(listing["ceremonies"]) > 0


@pytest.mark.parametrize("key", ["super-admin", "admin-1", "inviter-1", "coordinator-1"])
def test_every_staff_role_reads_the_list_and_a_ceremony(make_client, key, setup_holder):
    made = add(setup_holder, "Muhurtham feast").json()
    person = signed_in(make_client, key)

    assert "Muhurtham feast" in names(person)
    detail = person.get(f"/api/ceremonies/{made['id']}")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Muhurtham feast" and detail.json()["history"] == []


def test_reading_an_unknown_ceremony_is_404(setup_holder):
    for target in (uuid.uuid4(), "nope"):
        assert setup_holder.get(f"/api/ceremonies/{target}").json() == {"error": "not_found"}


# ---- Access --------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["admin-1", "inviter-1", "coordinator-1"])
def test_people_without_manage_setup_are_refused_every_write_with_the_fixed_body_and_nothing_changes(make_client, key, setup_holder):
    made = add(setup_holder, "Haldi").json()
    person = signed_in(make_client, key)
    before = names(setup_holder)

    for response in (
        add(person, "Intruder"),
        person.patch(f"/api/ceremonies/{made['id']}", json={"name": "Intruder"}),
    ):
        assert response.status_code == 403 and response.json() == FORBIDDEN

    assert names(setup_holder) == before


def test_an_inviter_granted_manage_setup_may_add_one(boss, make_client):
    granted = boss.post(f"/api/access/people/{staff_id('inviter-1')}/grants", json={"permission": "manage_setup"})
    assert granted.status_code in (200, 201)

    assert add(signed_in(make_client, "inviter-1"), "Inviter's pick").status_code == 201


def test_a_signed_out_caller_gets_401_on_every_ceremony_route_and_no_data(client, boss):
    made = add(boss, "Haldi").json()
    for response in (
        client.get("/api/ceremonies"),
        client.get(f"/api/ceremonies/{made['id']}"),
        client.get("/api/ceremony-kinds"),
        client.post("/api/ceremonies", json={"name": "X", "kind": "marriage"}),
        client.patch(f"/api/ceremonies/{made['id']}", json={"name": "X"}),
    ):
        assert response.status_code == 401
        assert "Haldi" not in response.text


def test_every_route_is_declared_in_the_route_inventory(dev_db):
    from wedding_api.app import create_app
    from wedding_api.route_policy import undeclared_routes

    assert undeclared_routes(create_app()) == []


# ---- Seed and logs -------------------------------------------------------------------------------


def test_the_seed_has_ceremonies_of_both_kinds_and_a_second_seed_adds_none(dev_db):
    kinds = {k for (k,) in query(dev_db, "SELECT kind FROM ceremonies")}
    count = query(dev_db, "SELECT count(*) FROM ceremonies")[0][0]

    assert kinds == {"marriage", "reception_party"}
    assert ops.main(["seed"]) == 0
    assert query(dev_db, "SELECT count(*) FROM ceremonies")[0][0] == count


def test_ceremony_writes_log_ids_and_outcomes_only_never_names(setup_holder, make_client):
    seed_name = names(setup_holder)[0]

    with logs.capture() as lines:
        made = add(setup_holder, "Zebracorn Haldi").json()
        setup_holder.patch(f"/api/ceremonies/{made['id']}", json={"name": "Zebracorn Mehendi", "kind": "reception_party"})
        add(signed_in(make_client, "inviter-1"), "Zebracorn Refused")
        setup_holder.get("/api/ceremonies")

    def logged(event, **fields):
        return any(line["event"] == event and all(line.get(k) == v for k, v in fields.items()) for line in lines)

    assert logged("ceremony added", ceremony=made["id"], by=str(staff_id("admin-2")))
    assert logged("ceremony edited", ceremony=made["id"], count=2, by=str(staff_id("admin-2")))
    text = json.dumps(lines)
    for secret in ("Zebracorn", seed_name, "Bengaluru", "Puducherry"):
        assert secret not in text, secret
