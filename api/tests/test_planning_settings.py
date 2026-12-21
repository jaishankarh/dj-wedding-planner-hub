"""Super Admin settings: the planning rules (Spec 1.2, #132 Size Cap, #135 Age Group bands, #137 Quotas),
through the HTTP API against a real PostgreSQL with the seed wedding."""

import json

import pytest

from conftest import query, roles_env
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, ops, permissions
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
    app_env(app_env="dev", **roles_env(empty_db))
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


def test_settings_changes_and_refusals_log_ids_and_counts_only(make_client, boss):
    admin = signed_in(make_client, "admin-1")

    with logs.capture() as lines:
        assert admin.put("/api/settings", json={"size_cap": 9}).status_code == 403
        assert boss.put("/api/settings", json={"size_cap": 9}).status_code == 200

    def logged(event, **fields):
        return any(line["event"] == event and all(line.get(k) == v for k, v in fields.items()) for line in lines)

    assert logged("permission refused", user=str(staff_id("admin-1")), permission="manage_settings", route="/api/settings")
    assert logged("settings changed", count=1, by=str(staff_id("super-admin")))
    text = json.dumps(lines)
    for secret in (KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "Arvind Seedwell", "admin-1@seed.invalid"):
        assert secret not in text, secret


# ---- #135: Age Group bands ----------------------------------------------------------------------

DEFAULT_BANDS = {"child_from": 5, "teen_from": 13, "adult_from": 18}


def age_group(who, age):
    return who.get(f"/api/planning-rules/age-group/{age}")


def test_a_fresh_migrate_without_seed_has_the_default_bands(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT child_from, teen_from, adult_from FROM planning_settings") == [(5, 13, 18)]


@pytest.mark.parametrize("key", ("super-admin",) + OTHERS)
def test_every_staff_role_reads_the_bands(make_client, key):
    person = signed_in(make_client, key)

    assert person.get("/api/planning-rules").json()["bands"] == DEFAULT_BANDS


@pytest.mark.parametrize(
    "age, group",
    [(0, "infant"), (4, "infant"), (5, "child"), (12, "child"), (13, "teen"), (17, "teen"), (18, "adult"), (95, "adult")],
)
def test_the_age_group_is_right_at_each_band_edge(make_client, age, group):
    coordinator = signed_in(make_client, "coordinator-1")

    answer = age_group(coordinator, age)

    assert answer.status_code == 200 and answer.json()["age_group"] == group
    assert answer.json()["label"] == group.capitalize()


@pytest.mark.parametrize("bad", ["-1", "abc", "131", "4.5"])
def test_an_impossible_age_is_refused(make_client, bad):
    assert age_group(signed_in(make_client, "admin-1"), bad).status_code == 422


def test_a_band_change_applies_on_the_next_request_and_is_in_the_history(boss, make_client):
    inviter = signed_in(make_client, "inviter-1")
    assert age_group(inviter, 12).json()["age_group"] == "child"

    changed = boss.put("/api/settings", json={"teen_from": 12, "adult_from": 21})

    assert changed.status_code == 200 and changed.json()["bands"] == {"child_from": 5, "teen_from": 12, "adult_from": 21}
    assert age_group(inviter, 12).json()["age_group"] == "teen"
    assert age_group(inviter, 20).json()["age_group"] == "teen"
    changes = boss.get("/api/settings/history").json()["changes"]
    assert sorted((c["setting"], c["old"], c["new"]) for c in changes) == [("adult_from", 18, 21), ("teen_from", 13, 12)]
    assert {c["setting_label"] for c in changes} == {"Teen from (age)", "Adult from (age)"}


@pytest.mark.parametrize(
    "bands, error",
    [
        ({"child_from": 0}, "no_infant_band"),
        ({"child_from": 13}, "bands_out_of_order"),  # overlaps Teen
        ({"teen_from": 4}, "bands_out_of_order"),  # runs backwards
        ({"teen_from": 18}, "bands_out_of_order"),
        ({"adult_from": 26}, "adult_from_out_of_range"),
        ({"child_from": 6, "teen_from": 5}, "bands_out_of_order"),
        ({"adult_from": "18"}, "invalid_request"),
    ],
)
def test_bad_bands_are_refused_with_the_rule_named_and_nothing_changes(boss, bands, error):
    refused = boss.put("/api/settings", json={**bands, "size_cap": 9})

    assert refused.status_code == 422 and refused.json() == {"error": error}
    after = boss.get("/api/settings").json()
    assert after["bands"] == DEFAULT_BANDS and after["size_cap"] == 8
    assert boss.get("/api/settings/history").json()["changes"] == []


def test_the_widest_bands_allowed_are_accepted(boss):
    assert boss.put("/api/settings", json={"child_from": 1, "teen_from": 2, "adult_from": 25}).status_code == 200


@pytest.mark.parametrize("key", OTHERS)
def test_only_the_super_admin_changes_the_bands(make_client, key, boss):
    person = signed_in(make_client, key)

    refused = person.put("/api/settings", json={"adult_from": 21})

    assert refused.status_code == 403 and refused.json() == FORBIDDEN
    assert boss.get("/api/settings").json()["bands"] == DEFAULT_BANDS


def test_a_signed_out_caller_cannot_ask_for_an_age_group(client):
    assert age_group(client, 10).status_code == 401


# ---- #137: Invitation Quotas ---------------------------------------------------------------------

SEED_OWN = {"super-admin": 100, "inviter-1": 40, "inviter-2": 16}  # seed_quotas.py; the deactivated Inviter's 12 is kept but never counted


def my_quota(person):
    return person.get("/api/my-quota").json()


def quota_of(boss, key):
    return next(p for p in boss.get("/api/settings/quotas").json()["people"] if p["id"] == str(staff_id(key)))


def set_quota(who, key, quota):
    return who.put(f"/api/settings/quotas/{staff_id(key)}", json={"quota": quota})


def clear_quota(who, key):
    return who.delete(f"/api/settings/quotas/{staff_id(key)}")


def test_a_fresh_migrate_without_seed_has_default_quotas_of_20_and_no_own_quotas(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert sorted(query(empty_db, "SELECT role, quota FROM default_quotas")) == [("admin", 20), ("inviter", 20), ("super_admin", 20)]
    assert query(empty_db, "SELECT count(*) FROM person_quotas") == [(0,)]


def test_the_seed_adds_invented_own_quotas(boss):
    assert quota_of(boss, "inviter-1") == {**quota_of(boss, "inviter-1"), "quota": 40, "source": "own"}
    assert quota_of(boss, "inviter-2")["quota"] == 16
    assert quota_of(boss, "admin-1")["source"] == "role_default"


def test_the_proposer_list_shows_each_active_proposer_with_quota_and_source_and_no_coordinators(boss):
    people = boss.get("/api/settings/quotas").json()["people"]

    keys = {p["id"] for p in people}
    assert keys == {str(staff_id(k)) for k in ("super-admin", "admin-1", "admin-2", "inviter-1", "inviter-2", "inviter-3")}
    assert all(set(p) >= {"id", "name", "role", "quota", "source"} for p in people)


def test_the_proposer_list_filters_by_role_and_searches_by_name(boss):
    inviters = boss.get("/api/settings/quotas?role=inviter").json()["people"]
    found = boss.get("/api/settings/quotas?q=pretend").json()["people"]

    assert {p["role"] for p in inviters} == {"inviter"} and len(inviters) == 3
    assert [p["name"] for p in found] == ["Shruti Pretendia"]
    assert boss.get("/api/settings/quotas?role=coordinator").status_code == 422


def test_default_quotas_change_and_apply_to_everyone_without_an_own_quota(boss, make_client):
    changed = boss.put("/api/settings", json={"default_quotas": {"inviter": 10, "admin": 30}})

    assert changed.status_code == 200 and changed.json()["default_quotas"] == {"super_admin": 20, "admin": 30, "inviter": 10}
    assert my_quota(signed_in(make_client, "inviter-3")) == {"quota": 10, "source": "role_default"}
    assert my_quota(signed_in(make_client, "inviter-1")) == {"quota": 40, "source": "own"}
    changes = boss.get("/api/settings/history").json()["changes"]
    assert sorted((c["setting"], c["old"], c["new"]) for c in changes) == [("default_quota_admin", 20, 30), ("default_quota_inviter", 20, 10)]


@pytest.mark.parametrize(
    "defaults, error",
    [({"inviter": -1}, "quota_out_of_range"), ({"admin": 1001}, "quota_out_of_range"), ({"coordinator": 5}, "not_a_proposing_role")],
)
def test_bad_default_quotas_are_refused_and_nothing_changes(boss, defaults, error):
    refused = boss.put("/api/settings", json={"default_quotas": defaults})

    assert refused.status_code == 422 and refused.json() == {"error": error}
    assert boss.get("/api/settings").json()["default_quotas"] == {"super_admin": 20, "admin": 20, "inviter": 20}


def test_the_super_admin_sets_and_clears_a_persons_own_quota_and_the_history_names_them(boss, make_client):
    inviter = signed_in(make_client, "inviter-3")

    assert set_quota(boss, "inviter-3", 0).status_code == 200
    assert my_quota(inviter) == {"quota": 0, "source": "own"}  # 0: may not propose, still active
    assert clear_quota(boss, "inviter-3").status_code == 200
    assert my_quota(inviter) == {"quota": 20, "source": "role_default"}

    changes = boss.get(f"/api/settings/history?person={staff_id('inviter-3')}").json()["changes"]
    assert [(c["setting"], c["old"], c["new"], c["person"]["name"]) for c in changes] == [
        ("person_quota", 0, None, "Rohan Makebelieve"),
        ("person_quota", None, 0, "Rohan Makebelieve"),
    ]
    assert changes[0]["setting_label"] == "Invitation Quota"


@pytest.mark.parametrize("quota", [-1, 1001, "5", 2.5])
def test_an_own_quota_out_of_range_is_refused(boss, quota):
    refused = set_quota(boss, "inviter-3", quota)

    assert refused.status_code == 422
    assert quota_of(boss, "inviter-3")["source"] == "role_default"


def test_coordinators_have_no_quota_and_cannot_be_given_one(boss, make_client):
    refused = set_quota(boss, "coordinator-1", 5)

    assert refused.status_code == 422 and refused.json() == {"error": "no_quota_for_coordinators"}
    assert my_quota(signed_in(make_client, "coordinator-1")) == {"quota": None, "source": None}


def test_setting_a_quota_for_someone_unknown_is_not_found(boss):
    assert boss.put("/api/settings/quotas/00000000-0000-0000-0000-000000000009", json={"quota": 5}).status_code == 404
    assert boss.put("/api/settings/quotas/nobody", json={"quota": 5}).status_code == 404


def test_an_own_quota_survives_a_role_change_and_a_coordinator_keeps_it_uncounted(boss, make_client):
    assert boss.patch(f"/api/people/{staff_id('inviter-1')}", json={"role": "admin"}).status_code == 200
    assert my_quota(signed_in(make_client, "inviter-1")) == {"quota": 40, "source": "own"}

    assert boss.patch(f"/api/people/{staff_id('inviter-2')}", json={"role": "coordinator"}).status_code == 200
    assert my_quota(signed_in(make_client, "inviter-2")) == {"quota": None, "source": None}
    assert boss.patch(f"/api/people/{staff_id('inviter-2')}", json={"role": "inviter", "reports_to": str(staff_id("admin-1"))}).status_code == 200
    assert my_quota(signed_in(make_client, "inviter-2")) == {"quota": 16, "source": "own"}


def test_the_worst_case_is_active_proposers_quotas_times_the_size_cap(boss):
    worst = boss.get("/api/settings").json()["worst_case"]

    expected_quotas = 20 * 3 + SEED_OWN["super-admin"] + SEED_OWN["inviter-1"] + SEED_OWN["inviter-2"]  # admin-1, admin-2, inviter-3 at the default
    assert worst == {"quotas": expected_quotas, "size_cap": 8, "guests": expected_quotas * 8}

    boss.put("/api/settings", json={"size_cap": 10})
    boss.post(f"/api/people/{staff_id('inviter-3')}/deactivate")
    assert boss.get("/api/settings").json()["worst_case"] == {"quotas": expected_quotas - 20, "size_cap": 10, "guests": (expected_quotas - 20) * 10}


def test_lowering_a_quota_below_use_is_allowed(boss):
    assert set_quota(boss, "inviter-1", 1).status_code == 200  # counting use and refusing proposals is Spec 2.2


@pytest.mark.parametrize("key", OTHERS)
def test_only_the_super_admin_sees_or_changes_anyones_quota(make_client, key):
    person = signed_in(make_client, key)

    for response in (
        person.get("/api/settings/quotas"),
        set_quota(person, "inviter-3", 99),
        clear_quota(person, "inviter-1"),
        person.put("/api/settings", json={"default_quotas": {"inviter": 99}}),
    ):
        assert response.status_code == 403 and response.json() == FORBIDDEN
    assert "default_quotas" not in person.get("/api/planning-rules").json()


def test_my_quota_never_returns_anyone_elses(make_client):
    inviter = signed_in(make_client, "inviter-3")

    body = inviter.get("/api/my-quota")

    assert body.json() == {"quota": 20, "source": "role_default"}
    assert inviter.get(f"/api/my-quota?person={staff_id('inviter-1')}").json() == {"quota": 20, "source": "role_default"}


def test_signed_out_callers_get_401_on_the_quota_routes(client):
    for response in (
        client.get("/api/my-quota"),
        client.get("/api/settings/quotas"),
        set_quota(client, "inviter-1", 5),
        clear_quota(client, "inviter-1"),
    ):
        assert response.status_code == 401


def test_quota_changes_log_ids_only(boss):
    with logs.capture() as lines:
        set_quota(boss, "inviter-3", 33)

    assert any(
        line["event"] == "quota set" and line["person"] == str(staff_id("inviter-3")) and line["by"] == str(staff_id("super-admin"))
        for line in lines
    )
    assert "Rohan" not in json.dumps(lines) and "Makebelieve" not in json.dumps(lines)
