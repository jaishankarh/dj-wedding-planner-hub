"""The Help Number (Spec 5.1, #273): set once by Manage Setup holders, read by anyone stuck,
through the HTTP API against a real PostgreSQL with the seed wedding."""

import json

import pytest

from conftest import query, roles_env
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, ops
from wedding_api.seed_data import SEED_HELP_NUMBER

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def test_a_fresh_migrate_without_seed_has_no_help_number(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT name, phone FROM help_number") == [(None, None)]


def test_the_seed_wedding_has_an_invented_help_number_anyone_can_read(client):
    answer = client.get("/api/help-number")

    assert answer.status_code == 200
    assert answer.json() == {"name": SEED_HELP_NUMBER["name"], "phone": SEED_HELP_NUMBER["phone"]}


def test_a_manage_setup_holder_sets_it_the_phone_is_stored_e164_and_everyone_sees_it_next(make_client, client):
    holder = signed_in(make_client, "admin-2")  # holds Manage Setup in the seed

    saved = holder.put("/api/settings/help-number", json={"name": "  Ravi Helpkumar ", "phone": "098450 12345"})

    assert saved.status_code == 200
    assert saved.json() == {"name": "Ravi Helpkumar", "phone": "+919845012345"}
    assert client.get("/api/help-number").json() == {"name": "Ravi Helpkumar", "phone": "+919845012345"}
    assert holder.get("/api/settings/help-number").json() == {"name": "Ravi Helpkumar", "phone": "+919845012345"}


def test_clearing_it_leaves_an_empty_answer(boss, client):
    cleared = boss.put("/api/settings/help-number", json={"name": None, "phone": None})

    assert cleared.status_code == 200 and cleared.json() == {}
    assert client.get("/api/help-number").json() == {}


def test_every_change_is_in_the_settings_history_with_old_and_new(boss):
    boss.put("/api/settings/help-number", json={"name": "Ravi Helpkumar", "phone": "+91 98450 12345"})
    boss.put("/api/settings/help-number", json={"name": "Ravi Helpkumar", "phone": "+91 98450 12345"})  # no change
    boss.put("/api/settings/help-number", json={"name": None, "phone": None})

    changes = boss.get("/api/settings/history").json()["changes"]

    assert [(c["setting"], c["old"], c["new"]) for c in changes] == [
        ("help_number_phone", "+919845012345", None),
        ("help_number_name", "Ravi Helpkumar", None),
        ("help_number_phone", SEED_HELP_NUMBER["phone"], "+919845012345"),
        ("help_number_name", SEED_HELP_NUMBER["name"], "Ravi Helpkumar"),
    ]
    assert {c["setting_label"] for c in changes} == {"Help Number name", "Help Number phone"}


def test_an_invalid_phone_is_refused_without_echoing_it_and_nothing_changes(boss, client):
    refused = boss.put("/api/settings/help-number", json={"name": "Ravi Helpkumar", "phone": "12-NOT-A-PHONE"})

    assert refused.status_code == 422 and refused.json() == {"error": "invalid_phone"}
    assert "NOT-A-PHONE" not in refused.text
    assert client.get("/api/help-number").json()["phone"] == SEED_HELP_NUMBER["phone"]


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"name": "", "phone": "9845012345"}, "invalid_name"),
        ({"name": "x" * 81, "phone": "9845012345"}, "invalid_name"),
        ({"name": "Ravi", "phone": None}, "name_and_phone_needed"),
        ({"name": None, "phone": "9845012345"}, "name_and_phone_needed"),
    ],
)
def test_a_name_and_a_phone_go_together(boss, body, error):
    refused = boss.put("/api/settings/help-number", json=body)

    assert refused.status_code == 422 and refused.json() == {"error": error}


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1", "admin-1"])
def test_people_without_manage_setup_are_refused_with_the_fixed_body(make_client, key):
    person = signed_in(make_client, key)

    assert person.get("/api/settings/help-number").status_code == 403
    refused = person.put("/api/settings/help-number", json={"name": "X", "phone": "9845012345"})
    assert refused.status_code == 403 and refused.json() == FORBIDDEN


def test_signed_out_callers_get_401_from_the_staff_routes(client):
    assert client.get("/api/settings/help-number").status_code == 401
    assert client.put("/api/settings/help-number", json={"name": "X", "phone": "9845012345"}).status_code == 401


def test_the_public_read_is_rate_limited_per_client_address(dev_db, app_env, clock):
    from fastapi.testclient import TestClient

    from wedding_api.app import create_app

    app_env(app_env="dev", **roles_env(dev_db), help_number_reads_per_minute="3")
    reader = TestClient(create_app(clock=clock), base_url="https://testserver")

    answers = [reader.get("/api/help-number").status_code for _ in range(4)]
    assert answers == [200, 200, 200, 429]
    assert reader.get("/api/help-number").json() == {"error": "rate_limited"}
    clock.advance(minutes=1, seconds=1)
    assert reader.get("/api/help-number").status_code == 200


def test_the_help_numbers_name_and_phone_never_appear_in_a_log_line(boss, client):
    with logs.capture() as lines:
        boss.put("/api/settings/help-number", json={"name": "Ravi Helpkumar", "phone": "98450 12345"})
        boss.put("/api/settings/help-number", json={"name": "Ravi Helpkumar", "phone": "12-NOT-A-PHONE"})
        client.get("/api/help-number")
        boss.put("/api/settings/help-number", json={"name": None, "phone": None})

    text = json.dumps(lines).lower()
    assert lines, "expected the changes to be logged"
    for secret in ("ravi helpkumar", "helpkumar", "9845012345", "98450 12345", "not-a-phone", SEED_HELP_NUMBER["name"].lower()):
        assert secret not in text
    assert any(line["event"] == "help number changed" for line in lines)
