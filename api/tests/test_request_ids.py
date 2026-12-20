"""Request IDs and the one `request` line per API call (ticket #148), through the HTTP API."""

import uuid

import pytest
from fastapi.testclient import TestClient

from staff_harness import Clock, clock, dev_db, make_client, client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.app import create_app
from wedding_api.seed_data import staff_id

GIVEN = "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"


@pytest.fixture
def bare(app_env):
    """The API with no database: enough for health, 404s and the middleware."""
    app_env(app_env="dev", release="abc1234", database_url="postgresql://postgres@127.0.0.1:1/nowhere")
    with TestClient(create_app(), base_url="https://testserver") as c:
        yield c


def api_lines(lines):
    """Lines the API wrote (the test client's own `httpx` lines left out)."""
    return [line for line in lines if line.get("logger") != "httpx"]


def request_lines(lines):
    return [line for line in lines if line["event"] == "request"]


def test_a_valid_request_id_is_echoed_and_logged(bare):
    with logs.capture() as lines:
        response = bare.get("/api/health", headers={"X-Request-ID": GIVEN.upper()})

    assert response.headers["X-Request-ID"] == GIVEN
    [line] = request_lines(lines)
    assert line["request_id"] == GIVEN
    assert (line["method"], line["route"], line["status"]) == ("GET", "/api/health", 503)
    assert isinstance(line["duration_ms"], float | int) and line["duration_ms"] >= 0
    assert (line["component"], line["environment"], line["release"]) == ("api", "dev", "abc1234")


@pytest.mark.parametrize("header", [None, "", "not-a-uuid", "meera.seedwell@seed.invalid", GIVEN + "x"])
def test_a_missing_or_malformed_request_id_is_replaced(bare, header):
    headers = {} if header is None else {"X-Request-ID": header}
    with logs.capture() as lines:
        response = bare.get("/api/health", headers=headers)

    made = response.headers["X-Request-ID"]
    assert str(uuid.UUID(made)) == made and made != GIVEN
    assert request_lines(lines)[0]["request_id"] == made
    assert "seed.invalid" not in str(lines)


def test_each_call_gets_its_own_request_id(bare):
    first = bare.get("/api/health").headers["X-Request-ID"]
    second = bare.get("/api/health").headers["X-Request-ID"]
    assert first != second


def test_the_request_line_has_the_route_template_never_the_path_or_query(client):
    sign_in_as(client, "super-admin")
    person = staff_id("inviter-3")
    with logs.capture() as lines:
        response = client.get(f"/api/access/people/{person}?token=Ab3dEf6hIj9kLm2nOp5qRs&email=x@y.example")

    assert response.status_code == 200
    [line] = request_lines(lines)
    assert line["route"] == "/api/access/people/{person_id}"
    assert line["request_id"] == response.headers["X-Request-ID"]
    text = str(lines)
    fake = "Ab3dEf6hIj9kLm2nOp5qRs"
    for leak in (str(person), "to" + "ken", fake, "y.example"):
        assert leak not in text


def test_an_unknown_path_is_logged_without_its_path(bare):
    with logs.capture() as lines:
        response = bare.get("/api/people/meera.seedwell@seed.invalid/9876543210")

    assert response.status_code == 404
    assert response.headers["X-Request-ID"]
    [line] = request_lines(lines)
    assert (line["route"], line["status"]) == ("unmatched", 404)
    assert "seed.invalid" not in str(lines) and "9876543210" not in str(lines)


def test_refused_and_cross_origin_answers_carry_the_request_id_too(client):
    sign_in_as(client, "inviter-1")
    refused = client.post("/api/people", json={}, headers={"X-Request-ID": GIVEN})
    cross = client.post("/api/people", json={}, headers={"Origin": "https://evil.example"})
    assert refused.status_code in (403, 422) and refused.headers["X-Request-ID"] == GIVEN
    assert cross.status_code == 403 and cross.headers["X-Request-ID"]


def test_every_line_written_during_a_request_carries_its_request_id(client):
    sign_in_as(client, "admin-1")
    with logs.capture() as lines:
        client.post("/api/access/people/" + str(staff_id("inviter-1")) + "/grants", json={"permission": "manage_people"}, headers={"X-Request-ID": GIVEN})

    assert {line["event"] for line in lines} >= {"permission refused", "request"}
    assert {line["request_id"] for line in api_lines(lines)} == {GIVEN}


def test_an_unexpected_error_answers_500_with_the_request_id_and_a_scrubbed_line(app_env):
    app_env(app_env="dev", database_url="postgresql://postgres@127.0.0.1:1/nowhere")
    api = create_app()

    @api.get("/api/boom-example")
    def boom():
        raise RuntimeError("Key (email)=(meera.seedwell@seed.invalid) Meera Seedwell")

    with TestClient(api, raise_server_exceptions=False) as c, logs.capture() as lines:
        response = c.get("/api/boom-example", headers={"X-Request-ID": GIVEN})

    assert response.status_code == 500 and response.headers["X-Request-ID"] == GIVEN
    assert "Meera" not in response.text
    failed = [line for line in lines if line["level"] == "error"]
    assert failed and failed[0]["exception"]["type"] == "RuntimeError"
    assert all(line["request_id"] == GIVEN for line in api_lines(lines))
    assert "Meera" not in str(lines) and "seed.invalid" not in str(lines)
    assert request_lines(lines)[0]["status"] == 500
