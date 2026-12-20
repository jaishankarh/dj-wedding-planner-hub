"""Super Admin settings: the planning rules (Spec 1.2, #132 Size Cap, #135 Age Group bands, #137 Quotas),
through the HTTP API against a real PostgreSQL with the seed wedding."""

import logging

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import ops, permissions
from wedding_api.seed_data import KNOWN_SEED_STAFF, staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
OTHERS = ("admin-1", "inviter-1", "coordinator-1")


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


# ---- #132: the Household Size Cap --------------------------------------------------------------


def test_a_fresh_migrate_without_seed_has_the_default_size_cap(empty_db, app_env):
    app_env(app_env="dev", database_url=empty_db)
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT household_size_cap FROM planning_settings") == [(8,)]


def test_the_super_admin_sees_and_changes_the_size_cap_and_it_applies_on_the_next_request(boss, make_client):
    assert boss.get("/api/settings").json()["size_cap"] == 8

    changed = boss.put("/api/settings", json={"size_cap": 10})

    assert changed.status_code == 200 and changed.json()["size_cap"] == 10
    admin = signed_in(make_client, "admin-1")
    assert admin.get("/api/planning-rules").json()["size_cap"] == 10


@pytest.mark.parametrize("bad", [0, -1, 51, 1000])
def test_a_size_cap_out_of_range_is_refused_with_the_rule_named_and_nothing_changes(boss, bad):
    refused = boss.put("/api/settings", json={"size_cap": bad})

    assert refused.status_code == 422 and refused.json() == {"error": "size_cap_out_of_range"}
    assert boss.get("/api/settings").json()["size_cap"] == 8
    assert boss.get("/api/settings/history").json()["changes"] == []


@pytest.mark.parametrize("edge", [1, 50])
def test_the_size_cap_edges_are_allowed(boss, edge):
    assert boss.put("/api/settings", json={"size_cap": edge}).json()["size_cap"] == edge


def test_every_change_is_in_the_history_with_who_old_and_new(boss):
    boss.put("/api/settings", json={"size_cap": 10})
    boss.put("/api/settings", json={"size_cap": 6})
    boss.put("/api/settings", json={"size_cap": 6})  # no change, no entry

    changes = boss.get("/api/settings/history").json()["changes"]

    assert [(c["setting"], c["old"], c["new"]) for c in changes] == [("size_cap", 10, 6), ("size_cap", 8, 10)]
    assert all(c["by"] == KNOWN_SEED_STAFF["name"] and c["at"] for c in changes)
    assert all(c["setting_label"] == "Household Size Cap" for c in changes)


def test_manage_settings_is_registered_never_grantable_and_in_no_roles_bundle():
    entry = permissions.REGISTRY["manage_settings"]

    assert entry.grantable_by == () and entry.default_roles == frozenset()


def test_manage_settings_cannot_be_granted(boss):
    made = boss.post(f"/api/access/people/{staff_id('admin-1')}/grants", json={"permission": "manage_settings"})

    assert made.status_code == 400 and made.json() == {"error": "not_grantable"}


@pytest.mark.parametrize("key", OTHERS)
def test_everyone_else_is_refused_the_settings_with_the_fixed_body_and_nothing_changes(make_client, key, boss):
    person = signed_in(make_client, key)

    for response in (
        person.get("/api/settings"),
        person.put("/api/settings", json={"size_cap": 20}),
        person.get("/api/settings/history"),
    ):
        assert response.status_code == 403 and response.json() == FORBIDDEN

    assert boss.get("/api/settings").json()["size_cap"] == 8


def test_a_signed_out_caller_gets_401_on_every_settings_route(client):
    for response in (
        client.get("/api/settings"),
        client.put("/api/settings", json={"size_cap": 20}),
        client.get("/api/settings/history"),
        client.get("/api/planning-rules"),
    ):
        assert response.status_code == 401


@pytest.mark.parametrize("key", ("super-admin",) + OTHERS)
def test_every_staff_role_reads_the_planning_rules_which_carry_no_quotas(make_client, key):
    person = signed_in(make_client, key)

    rules = person.get("/api/planning-rules")

    assert rules.status_code == 200
    assert rules.json()["size_cap"] == 8
    assert "quota" not in rules.text.lower()


def test_settings_changes_and_refusals_log_ids_and_setting_names_only(make_client, boss, caplog):
    caplog.set_level(logging.DEBUG)
    admin = signed_in(make_client, "admin-1")

    assert admin.put("/api/settings", json={"size_cap": 9}).status_code == 403
    assert boss.put("/api/settings", json={"size_cap": 9}).status_code == 200

    lines = [r.getMessage() for r in caplog.records if r.name.startswith("wedding_api")]
    assert f"permission refused user={staff_id('admin-1')} permission=manage_settings route=/api/settings" in lines
    assert f"settings changed settings=size_cap by={staff_id('super-admin')}" in lines
    for secret in (KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "Arvind Seedwell", "admin-1@seed.invalid"):
        assert secret not in caplog.text, secret
