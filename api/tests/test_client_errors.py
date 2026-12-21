"""Client error reports (Spec 0.2, ticket #149 as changed on 2026-12-20), through the HTTP API:
`POST /api/client-errors` is public, takes an allow-listed body, answers nothing back and writes
one scrubbed `client error` line with component `web`: the message after the pattern net, the
path without query or fragment, browser, OS and the full stack."""

import json
import secrets

import pytest

from staff_harness import Clock, clock, dev_db, make_client, client, sign_in_as  # noqa: F401
from wedding_api import client_errors, logs
from wedding_api.seed_data import KNOWN_SEED_GUEST
from conftest import seed_details_in

FAKE_LINK = "A1" + secrets.token_urlsafe(24)  # made at run time, so no credential-shaped literal is committed
FAKE_JWT = ".".join("A1" + secrets.token_urlsafe(n) for n in (12, 24, 32))
LAST_CALL = "3f2b8f0e-6c1d-4d7a-9c3e-1a2b3c4d5e6f"
PATH = "/api/client-errors"


def report(**changes):
    body = {
        "kind": "error",
        "app": "web",
        "screen": "people",
        "path": "/people",
        "release": "dev-1a2b3c4",
        "request_id": LAST_CALL,
        "error_type": "TypeError",
        "message": "Cannot read properties of undefined (reading 'household')",
        "browser": "Chrome 126",
        "os": "Android 14",
        "frames": [
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345, "function": "RsvpForm"},
            {"file": "https://127.0.0.1:5173/node_modules/.vite/deps/react-dom_client.js", "line": 88, "column": 12},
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
    assert (line["kind"], line["app"], line["screen"], line["path"]) == ("error", "web", "people", "/people")
    assert line["message"] == "Cannot read properties of undefined (reading 'household')"
    assert (line["browser"], line["os"]) == ("Chrome 126", "Android 14")
    assert line["exception"] == {
        "type": "TypeError",
        "frames": [
            {"file": "assets/index-B3kZ9aQx.js", "line": 1, "column": 2345, "function": "RsvpForm"},
            {"file": "https://127.0.0.1:5173/node_modules/.vite/deps/react-dom_client.js", "line": 88, "column": 12},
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
    planted = report(url="https://x.example/r/abc?email=a@b.c", page_text="Priya Testwani", form={"name": "Priya"}, query="q=Priya")
    with logs.capture() as lines:
        assert post(client, planted).status_code == 204

    [line] = client_error_lines(lines)
    assert not {"url", "page_text", "form", "query"} & set(line)
    assert "Priya" not in json.dumps(lines)


def test_the_path_is_logged_without_its_query_or_fragment(client):
    with logs.capture() as lines:
        post(client, report(path=f"/r/welcome?q=priya#{FAKE_LINK}"))
        post(client, report(path="/r/welcome#t=abc"))

    assert [line["path"] for line in client_error_lines(lines)] == ["/r/welcome", "/r/welcome"]
    assert FAKE_LINK not in json.dumps(lines) and "priya" not in json.dumps(lines)


@pytest.mark.parametrize(
    "secret",
    [
        KNOWN_SEED_GUEST["email"],
        KNOWN_SEED_GUEST["phone"],
        FAKE_LINK,  # shaped like a Magic Link or Session token
        FAKE_JWT,
    ],
    ids=["email", "phone", "link-token", "jwt"],  # fixed names: the tokens differ per run, and parallel workers must list the same tests
)
def test_an_email_phone_or_token_in_a_message_never_reaches_the_log_line(client, secret):
    with logs.capture() as lines:
        post(
            client,
            report(
                message=f"Failed to load /r/{secret} for {secret}",
                frames=[{"file": f"https://cdn.example/{secret}.js?k={secret}", "line": 1, "column": 1, "function": secret}],
                browser=secret,
                os=secret,
            ),
        )

    [line] = client_error_lines(lines)
    assert line["message"].startswith("Failed to load ") and line["message"].endswith("[masked]")
    assert secret.lower() not in json.dumps(lines).lower()
    assert not seed_details_in(json.dumps(lines))


def test_a_long_message_is_cut_to_1000_characters_after_the_scrub(client):
    with logs.capture() as lines:
        post(client, report(message=KNOWN_SEED_GUEST["email"] + " " + "y" * 3000))

    [line] = client_error_lines(lines)
    assert line["message"].startswith("[masked] yyy") and len(line["message"]) == 1000


def test_a_screen_not_in_the_web_apps_route_table_is_logged_as_unknown(client):
    with logs.capture() as lines:
        assert post(client, report(screen="r-abcdef")).status_code == 204
    assert client_error_lines(lines)[0]["screen"] == "unknown"


def test_every_frame_of_the_stack_is_kept_up_to_fifty(client):
    frames = [{"file": "https://cdn.example/lib.js", "line": n, "column": 1} for n in range(60)]
    with logs.capture() as lines:
        assert post(client, report(frames=frames[:50])).status_code == 204
        assert post(client, report(frames=frames)).status_code == 422
    assert len(client_error_lines(lines)[0]["exception"]["frames"]) == 50


def test_the_known_seed_guest_planted_in_every_field_never_reaches_a_log_line(client):
    """Names and addresses can't be recognised in free text (ADR-021, 2026-12-20), so the message,
    path, browser, OS and frames get only what the pattern net catches (emails, phones, tokens);
    every other field gets every detail and must drop or refuse it."""
    guest = KNOWN_SEED_GUEST
    every = [guest["name"], guest["email"], guest["phone"], guest["address"], guest["name"].lower(), guest["email"].upper()]
    detectable = [guest["email"], guest["phone"], guest["email"].upper(), "+919000000001"]
    free_text = ("path", "message", "browser", "os")
    with logs.capture() as lines:
        for detail in every:
            planted = {key: detail for key in ("kind", "app", "screen", "release", "request_id", "error_type", "url", "query", "typed")}
            post(client, planted)
            post(client, report(**{key: detail for key in ("screen", "error_type", "url", "query", "typed", "form")}))
        for detail in detectable:
            post(client, report(**{key: detail for key in free_text}, frames=[{"file": detail, "line": 1, "column": 1, "function": detail}]))
            post(client, report(path=f"/r/x?email={detail}#{detail}"))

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
        json.dumps(report(frames=[{"file": "src/App.tsx", "line": 1, "column": 1}] * 51)),
        json.dumps(report(message=["Priya Testwani"])),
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


def test_a_report_over_16_kb_is_refused_with_no_echo(client):
    big = json.dumps(report(padding="Priya Testwani " * 1200)).encode()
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
        headers["X-Link-Token"] = FAKE_LINK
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
