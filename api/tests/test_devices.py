"""Devices, sign out others and the ops sign-out command (Spec 0.4, #90).

Sessions module operations are exercised only through the HTTP API (seam 1) and
the ops entrypoint (seam 2)."""

import json

import pytest
from fastapi.testclient import TestClient

from wedding_api import ops
from wedding_api.app import create_app
from wedding_api.seed_data import KNOWN_SEED_STAFF

from conftest import query, roles_env
from test_staff_sign_in import COOKIE, EMAIL, Clock, last_code, request_code

PHONE = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
LAPTOP = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def dev_db(empty_db, app_env, tmp_path):
    app_env(app_env="dev", **roles_env(empty_db), fake_provider_dir=str(tmp_path / "fakes"))
    assert ops.main(["migrate"]) == 0
    assert ops.main(["seed"]) == 0
    return empty_db


@pytest.fixture
def device(dev_db, clock):
    """Signs in a new device with the given user agent and returns its client."""
    opened = []

    def sign_in_on(user_agent):
        client = TestClient(create_app(clock=clock), base_url="https://testserver", headers={"user-agent": user_agent})
        opened.append(client)
        assert request_code(client).status_code == 200
        assert client.post("/api/auth/verify", json={"email": EMAIL, "code": last_code(client)}).status_code == 200
        return client

    yield sign_in_on
    for client in opened:
        client.close()


def test_my_devices_lists_each_signed_in_device_with_a_plain_label_and_marks_this_one(device, clock):
    phone = device(PHONE)
    clock.advance(hours=2)
    laptop = device(LAPTOP)

    listed = laptop.get("/api/auth/sessions")

    assert listed.status_code == 200
    devices = listed.json()["sessions"]
    assert [(d["device_label"], d["current"]) for d in devices] == [("Safari on Mac", True), ("Chrome on Android", False)]
    assert devices[0]["signed_in_at"] == "2027-01-04T11:00:00Z"
    assert devices[1]["signed_in_at"] == "2027-01-04T09:00:00Z"
    assert all(set(d) == {"id", "device_label", "signed_in_at", "last_used_at", "current"} for d in devices)
    assert [d["current"] for d in phone.get("/api/auth/sessions").json()["sessions"]] == [False, True]


def test_the_device_list_is_a_bare_401_when_signed_out_and_never_cached(dev_db, clock):
    with TestClient(create_app(clock=clock), base_url="https://testserver") as client:
        response = client.get("/api/auth/sessions")
    assert response.status_code == 401
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"


def test_signing_out_other_devices_takes_effect_on_the_very_next_request_and_keeps_this_one(device):
    phone = device(PHONE)
    tablet = device(PHONE)
    laptop = device(LAPTOP)

    response = laptop.post("/api/auth/sign-out-others")

    assert response.status_code == 200
    assert response.json() == {"ended": 2}
    assert phone.get("/api/auth/me").status_code == 401
    assert tablet.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 200
    assert [d["device_label"] for d in laptop.get("/api/auth/sessions").json()["sessions"]] == ["Safari on Mac"]


def test_signing_out_others_with_no_other_device_ends_nothing(device):
    assert device(PHONE).post("/api/auth/sign-out-others").json() == {"ended": 0}


def test_sign_out_others_needs_a_session(dev_db, clock):
    with TestClient(create_app(clock=clock), base_url="https://testserver") as client:
        assert client.post("/api/auth/sign-out-others").status_code == 401


def test_a_signed_out_expired_or_deactivated_session_is_not_listed(device, clock, dev_db):
    gone = device(PHONE)
    gone.post("/api/auth/sign-out")
    clock.advance(days=29)
    old = device(PHONE)
    clock.advance(days=1, hours=1)  # the first (signed-out) is past 30 days too; `old` is 1 day 1 hour old
    fresh = device(LAPTOP)

    assert [d["device_label"] for d in fresh.get("/api/auth/sessions").json()["sessions"]] == ["Safari on Mac", "Chrome on Android"]
    assert old.get("/api/auth/me").status_code == 200


def test_last_used_is_updated_at_most_every_fifteen_minutes(device, clock):
    phone = device(PHONE)

    def last_used():
        return phone.get("/api/auth/sessions").json()["sessions"][0]["last_used_at"]

    assert last_used() == "2027-01-04T09:00:00Z"
    clock.advance(minutes=14)
    assert last_used() == "2027-01-04T09:00:00Z"
    clock.advance(minutes=1)
    assert last_used() == "2027-01-04T09:15:00Z"
    clock.advance(minutes=5)
    assert last_used() == "2027-01-04T09:15:00Z"


def test_sign_out_others_from_another_origin_is_refused(device):
    phone = device(PHONE)
    laptop = device(LAPTOP)

    response = laptop.post("/api/auth/sign-out-others", headers={"origin": "https://evil.example"})

    assert response.status_code == 403
    assert phone.get("/api/auth/me").status_code == 200


# --- the ops command (seam 2) ---------------------------------------------


def run_ops(capsys, *argv):
    code = ops.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_the_ops_command_ends_every_session_of_a_person_and_reports_a_count_only(device, capsys):
    phone = device(PHONE)
    laptop = device(LAPTOP)

    code, report = run_ops(capsys, "sign-out-person", "--email", EMAIL)

    assert code == 0
    assert report == {"command": "sign-out-person", "result": "signed-out", "sessions_ended": 2}
    assert phone.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 401
    assert EMAIL not in json.dumps(report)


def test_the_ops_command_is_safe_to_run_again(device, capsys):
    phone = device(PHONE)
    assert run_ops(capsys, "sign-out-person", "--email", EMAIL)[1]["sessions_ended"] == 1

    code, report = run_ops(capsys, "sign-out-person", "--email", EMAIL.upper())

    assert (code, report["sessions_ended"]) == (0, 0)
    assert phone.get("/api/auth/me").status_code == 401


def test_the_ops_command_for_an_unknown_address_ends_nothing_and_says_so_in_the_same_shape(dev_db, capsys):
    code, report = run_ops(capsys, "sign-out-person", "--email", "nobody@seed.invalid")

    assert code == 0
    assert report == {"command": "sign-out-person", "result": "signed-out", "sessions_ended": 0}
    assert "nobody" not in json.dumps(report)


def test_the_ops_command_also_works_for_a_deactivated_person(device, dev_db, capsys):
    phone = device(PHONE)
    query(dev_db, "UPDATE users SET active = false")

    assert run_ops(capsys, "sign-out-person", "--email", EMAIL)[1]["sessions_ended"] == 1
    assert phone.get("/api/auth/me").status_code == 401


def test_the_ops_command_needs_an_email(dev_db):
    with pytest.raises(SystemExit):
        ops.main(["sign-out-person"])


def test_the_ops_lambda_handler_runs_it_with_the_email_in_the_event(device, capsys):
    from wedding_api import ops_lambda

    phone = device(PHONE)

    report = ops_lambda.handler({"command": "sign-out-person", "email": EMAIL})

    assert report == {"command": "sign-out-person", "result": "signed-out", "sessions_ended": 1}
    assert phone.get("/api/auth/me").status_code == 401


def test_the_ops_lambda_handler_refuses_sign_out_without_an_email_and_never_echoes_one(dev_db):
    from wedding_api import ops_lambda

    with pytest.raises(ops_lambda.OpsFailed) as failed:
        ops_lambda.handler({"command": "sign-out-person", "email": 5})
    assert "missing-email" in str(failed.value)


def test_the_ops_report_and_logs_carry_no_address(device, capsys):
    from wedding_api import logs

    device(PHONE)
    with logs.capture() as lines:
        run_ops(capsys, "sign-out-person", "--email", EMAIL)

    assert [(line["component"], line["command"], line["result"]) for line in lines if line["event"] == "ops command"] == [
        ("ops", "sign-out-person", "signed-out")
    ]
    assert EMAIL not in json.dumps(lines)
    assert KNOWN_SEED_STAFF["name"] not in json.dumps(lines)
