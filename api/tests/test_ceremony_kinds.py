"""Ceremony Kinds: the Super Admin changes a default city (Spec 3.1, #182), through the HTTP API against
a real PostgreSQL with the seed wedding. admin-2 holds Manage Setup in the seed."""

import json

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, permissions
from wedding_api.seed_data import KNOWN_SEED_STAFF, staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def kind_cities(person):
    return {k["key"]: k["default_city"] for k in person.get("/api/ceremony-kinds").json()["kinds"]}


def test_set_ceremony_kind_city_is_registered_never_grantable_and_in_no_roles_bundle():
    entry = permissions.REGISTRY["set_ceremony_kind_city"]

    assert (entry.group, entry.grantable_by, entry.default_roles) == ("Setup", (), frozenset())


def test_it_cannot_be_granted(boss):
    made = boss.post(f"/api/access/people/{staff_id('admin-2')}/grants", json={"permission": "set_ceremony_kind_city"})

    assert made.status_code == 400 and made.json() == {"error": "not_grantable"}


def test_the_super_admin_changes_a_default_city_and_only_new_ceremonies_take_it(boss):
    before = {c["id"]: c["city"] for c in boss.get("/api/ceremonies").json()["ceremonies"]}

    changed = boss.patch("/api/ceremony-kinds/reception_party", json={"default_city": "  Chennai "})

    assert changed.status_code == 200
    assert changed.json() == {"key": "reception_party", "label": "Reception & Party", "default_city": "Chennai"}
    assert kind_cities(boss) == {"marriage": "Bengaluru", "reception_party": "Chennai"}
    after = {c["id"]: c["city"] for c in boss.get("/api/ceremonies").json()["ceremonies"]}
    assert after == before  # nothing existing moved
    made = boss.post("/api/ceremonies", json={"name": "After party", "kind": "reception_party"}).json()
    assert made["city"] == "Chennai"


def test_every_change_is_in_the_history_newest_first_and_saving_the_same_city_records_nothing(boss):
    boss.patch("/api/ceremony-kinds/reception_party", json={"default_city": "Chennai"})
    boss.patch("/api/ceremony-kinds/marriage", json={"default_city": "Mysuru"})
    same = boss.patch("/api/ceremony-kinds/marriage", json={"default_city": "Mysuru"})

    assert same.status_code == 200
    changes = boss.get("/api/ceremony-kinds/history").json()["changes"]
    assert [(c["kind"], c["kind_label"], c["old"], c["new"]) for c in changes] == [
        ("marriage", "Marriage", "Bengaluru", "Mysuru"),
        ("reception_party", "Reception & Party", "Puducherry", "Chennai"),
    ]
    assert all(c["by"] == KNOWN_SEED_STAFF["name"] and c["at"] for c in changes)


@pytest.mark.parametrize("bad", ["", "   ", "x" * 61, 5, None])
def test_a_city_must_be_1_to_60_characters_and_is_never_echoed(boss, bad):
    refused = boss.patch("/api/ceremony-kinds/marriage", json={"default_city": bad})

    assert refused.status_code == 422 and refused.json() == {"error": "invalid_city"}
    assert kind_cities(boss)["marriage"] == "Bengaluru"


def test_an_unknown_kind_is_404_and_an_unexpected_field_is_invalid(boss):
    assert boss.patch("/api/ceremony-kinds/cocktails", json={"default_city": "Goa"}).json() == {"error": "not_found"}
    assert boss.patch("/api/ceremony-kinds/marriage", json={"default_city": "Goa", "label": "X"}).json() == {"error": "invalid_request"}


def test_city_suggestions_hold_the_default_cities_and_every_city_in_use_once_whatever_its_case(boss, dev_db):
    from conftest import query

    query(dev_db, "UPDATE ceremonies SET city = 'bengaluru' WHERE name = 'Haldi'")
    query(dev_db, "UPDATE ceremonies SET city = 'Mysuru' WHERE name = 'Muhurtham'")

    suggestions = boss.get("/api/ceremony-kinds").json()["city_suggestions"]

    assert suggestions == ["Bengaluru", "Puducherry", "Mysuru"]


@pytest.mark.parametrize("key", ["admin-2", "admin-1", "inviter-1", "coordinator-1"])
def test_everyone_else_even_a_manage_setup_holder_is_refused_with_no_data(make_client, key, boss):
    boss.patch("/api/ceremony-kinds/marriage", json={"default_city": "Mysuru"})
    person = signed_in(make_client, key)

    for response in (
        person.patch("/api/ceremony-kinds/marriage", json={"default_city": "Hosur"}),
        person.get("/api/ceremony-kinds/history"),
    ):
        assert response.status_code == 403 and response.json() == FORBIDDEN
        assert "Mysuru" not in response.text and "Bengaluru" not in response.text

    assert kind_cities(boss)["marriage"] == "Mysuru"


def test_a_signed_out_caller_gets_401(client):
    for response in (
        client.patch("/api/ceremony-kinds/marriage", json={"default_city": "Hosur"}),
        client.get("/api/ceremony-kinds/history"),
    ):
        assert response.status_code == 401


def test_kind_changes_log_ids_and_the_kind_only_never_a_city(boss):
    with logs.capture() as lines:
        boss.patch("/api/ceremony-kinds/marriage", json={"default_city": "Zebracornpur"})

    assert any(
        line["event"] == "ceremony kind city changed" and line.get("kind") == "marriage" and line.get("by") == str(staff_id("super-admin"))
        for line in lines
    )
    text = json.dumps(lines)
    for secret in ("Zebracornpur", "Bengaluru"):
        assert secret not in text
