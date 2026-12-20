"""Client error reports (Spec 0.2, ticket #149), through the HTTP API: `POST /api/client-errors`
is public, takes an allow-listed body, answers nothing back and writes one scrubbed
`client error` line with component `web`."""

import json

import pytest

from staff_harness import Clock, clock, dev_db, make_client, client, sign_in_as  # noqa: F401
from wedding_api import client_errors, logs
from wedding_api.seed_data import KNOWN_SEED_GUEST
from conftest import seed_details_in

LAST_CALL = "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"
PATH = "/api/client-errors"


def report(**changes):
    body = {
        "kind": "error",
        "app": "web",
        "screen": "people",
        "release": "dev-1a2b3c4",
        "request_id": LAST_CALL,
        "error_type": "TypeError",
        "frames": [
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345},
            {"file": "src/People.tsx", "line": 88, "column": 12},
        ],
    }
    body.update(changes)
    return {k: v for k, v in body.items() if v is not None}


def client_error_lines(lines):
    return [line for line in lines if line["event"] == "client error"]


def post(client, body, address="203.0.113.7", **headers):
    data = body if isinstance(body, bytes | str) else json.dumps(body)
    return client.post(
        PATH,
        content=data,
        headers={"Content-Type": "application/json", "CloudFront-Viewer-Address": f"{address}:443", **headers},
    )


def test_a_report_without_sign_in_is_written_as_one_web_error_line(client):
    with logs.capture() as lines:
        response = post(client, report())

    assert response.status_code == 204
    assert response.content == b""
    [line] = client_error_lines(lines)
    assert line["level"] == "error"
    assert (line["component"], line["release"], line["environment"]) == ("web", "dev-1a2b3c4", "dev")
    assert line["request_id"] == LAST_CALL
    assert (line["kind"], line["app"], line["screen"]) == ("error", "web", "people")
    assert line["exception"] == {
        "type": "TypeError",
        "frames": [
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345},
            {"file": "src/People.tsx", "line": 88, "column": 12},
        ],
    }
    # The call's own request line stays the API's, under its own request ID.
    [request] = [line for line in lines if line["event"] == "request"]
    assert (request["component"], request["route"], request["status"]) == ("api", PATH, 204)
    assert request["request_id"] == response.headers["X-Request-ID"]


@pytest.mark.parametrize("kind", ["error", "unhandled_rejection", "csp_violation"])
def test_each_kind_of_report_is_accepted(client, kind):
    with logs.capture() as lines:
        assert post(client, report(kind=kind, error_type="script-src-elem" if kind == "csp_violation" else "Error")).status_code == 204
    assert client_error_lines(lines)[0]["kind"] == kind


def test_a_report_without_a_last_request_is_logged_under_the_reports_own_call(client):
    with logs.capture() as lines:
        response = post(client, report(request_id=None, frames=None))

    assert response.status_code == 204
    [line] = client_error_lines(lines)
    assert line["request_id"] == response.headers["X-Request-ID"]
    assert line["exception"]["frames"] == []


def test_unknown_fields_are_dropped(client):
    planted = report(message="Cannot read name of Priya Testwani", url="https://x.example/r/abc?email=a@b.c", stack="at x", form={"name": "Priya"})
    with logs.capture() as lines:
        assert post(client, planted).status_code == 204

    [line] = client_error_lines(lines)
    assert not {"message", "url", "stack", "form"} & set(line)
    assert "Priya" not in json.dumps(lines)


def test_a_screen_not_in_the_web_apps_route_table_is_logged_as_unknown(client):
    with logs.capture() as lines:
        assert post(client, report(screen="r-abcdef")).status_code == 204
    assert client_error_lines(lines)[0]["screen"] == "unknown"


def test_an_error_type_outside_the_allow_list_is_logged_as_other(client):
    with logs.capture() as lines:
        assert post(client, report(error_type="PriyaTestwani")).status_code == 204
    assert client_error_lines(lines)[0]["exception"]["type"] == "Other"


def test_frames_outside_the_apps_bundle_are_dropped(client):
    frames = [
        {"file": "src/App.tsx", "line": 3, "column": 4},
        {"file": "chrome-extension/inject.js?x=1", "line": 1, "column": 1},
        {"file": "https://other.example/evil.js", "line": 1, "column": 1},
    ]
    with logs.capture() as lines:
        assert post(client, report(frames=frames)).status_code == 204
    assert client_error_lines(lines)[0]["exception"]["frames"] == [{"file": "src/App.tsx", "line": 3, "column": 4}]


def test_the_known_seed_guest_planted_in_every_field_never_reaches_a_log_line(client):
    guest = KNOWN_SEED_GUEST
    details = [guest["name"], guest["email"], guest["phone"], guest["address"], guest["name"].lower(), guest["email"].upper()]
    with logs.capture() as lines:
        for detail in details:
            planted = {
                key: detail
                for key in ("kind", "app", "screen", "release", "request_id", "error_type", "message", "url", "query", "typed")
            }
            post(client, planted)
            post(client, report(screen=detail, error_type=detail, frames=[{"file": detail, "line": 1, "column": 1}], message=detail))
            post(client, report(frames=[{"file": f"src/{detail}.tsx", "line": 1, "column": 1}]))

    written = json.dumps(lines)
    assert seed_details_in(written) == []


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[1, 2]",
        json.dumps(report(kind="sync_failure")),
        json.dumps(report(kind="Priya Testwani")),
        json.dumps(report(app="coordinator")),
        json.dumps(report(request_id="priya.testwani@seed.invalid")),
        json.dumps(report(release="Priya Testwani")),
        json.dumps(report(frames=[{"file": "src/App.tsx", "line": "x", "column": 1}])),
        json.dumps(report(frames=[{"file": "src/App.tsx", "line": 1, "column": 1}] * 21)),
        json.dumps({k: v for k, v in report().items() if k != "kind"}),
    ],
)
def test_a_malformed_report_is_refused_with_no_echo(client, body):
    with logs.capture() as lines:
        response = post(client, body)

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_request"}
    assert client_error_lines(lines) == []
    assert "Priya" not in json.dumps(lines)


def test_a_report_over_8_kb_is_refused_with_no_echo(client):
    big = json.dumps(report(padding="Priya Testwani " * 600)).encode()
    assert len(big) > client_errors.MAX_BODY_BYTES
    with logs.capture() as lines:
        response = post(client, big)

    assert response.status_code == 413
    assert response.json() == {"error": "too_large"}
    assert client_error_lines(lines) == []


def test_reports_are_limited_to_30_a_minute_per_client_address(client, clock):
    for _ in range(30):
        assert post(client, report()).status_code == 204
    with logs.capture() as lines:
        refused = post(client, report())
    assert refused.status_code == 429
    assert refused.json() == {"error": "rate_limited"}
    assert client_error_lines(lines) == []

    # Another address is counted on its own, and a minute later the first may report again.
    assert post(client, report(), address="198.51.100.9").status_code == 204
    clock.advance(seconds=61)
    assert post(client, report()).status_code == 204


def test_the_client_address_is_never_stored(client, dev_db):
    from conftest import query

    post(client, report(), address="203.0.113.7")
    rows = query(dev_db, "SELECT key_hash FROM client_error_hits")
    assert len(rows) == 1 and "203.0.113.7" not in rows[0][0]


# --- Access: a report never reads anything back --------------------------------------


@pytest.mark.parametrize("caller", ["signed out", "super-admin", "admin-1", "with a link token"])
def test_a_report_answers_204_with_no_body_for_every_caller(make_client, caller):
    c = make_client()
    headers = {}
    if caller == "with a link token":
        headers["X-Link-Token"] = "Zx9" * 15
    elif caller != "signed out":
        sign_in_as(c, caller)
    response = post(c, report(), **headers)

    assert response.status_code == 204
    assert response.content == b""
    assert "set-cookie" not in response.headers


def test_the_endpoint_is_in_the_route_policys_public_list():
    from wedding_api.route_policy import PUBLIC

    assert ("POST", PATH) in PUBLIC


def test_the_api_knows_every_screen_in_the_web_apps_route_table():
    from pathlib import Path

    table = json.loads((Path(__file__).resolve().parents[2] / "web" / "src" / "screens.json").read_text())
    assert set(table.values()) | {"unknown"} == client_errors.SCREENS
