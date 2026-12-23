"""The Error Alarms' metric filters match lines the logging module really writes (#151).

The patterns live in `infra/modules/alarms/filters.json`, which OpenTofu reads too. Each is
run (a small evaluator for the one pattern form we use) against lines produced by the real
code paths: an unhandled error, a client error report, a failed email send. An ordinary
line (a request, a warning, a refusal, an info event) must match none of them.
"""

import json
import pathlib
import re

import pytest
from fastapi.testclient import TestClient

from staff_harness import Clock, clock, dev_db, make_client, client  # noqa: F401
from wedding_api import logs
from wedding_api.app import create_app
from wedding_api.providers import ProviderError
from wedding_api.providers.email_failures import FailureLoggingEmailSender

FILTERS = json.loads(
    (pathlib.Path(__file__).resolve().parents[2] / "infra" / "modules" / "alarms" / "filters.json").read_text()
)
PATTERNS = {name: value for name, value in FILTERS.items() if not name.startswith("_")}
TERM = re.compile(r'^\$\.([A-Za-z_]+)\s*(=|!=)\s*"([^"]*)"$')


def matches(pattern: str, line: dict) -> bool:
    """CloudWatch's JSON pattern `{ $.a = "x" && $.b != "y" }`, the only form we use."""
    inner = pattern.strip()
    assert inner.startswith("{") and inner.endswith("}"), pattern
    result = True
    for term in inner[1:-1].split("&&"):
        found = TERM.match(term.strip())
        assert found, f"unsupported term {term!r}: keep to $.key = \"value\" joined by &&"
        key, operator, value = found.groups()
        equal = line.get(key) == value
        result = result and (equal if operator == "=" else not equal)
    return result


def firing(line: dict) -> set[str]:
    return {name for name, pattern in PATTERNS.items() if matches(pattern, line)}


class ExplodingSender:
    provider = "ses"

    def send(self, stream, to, subject, text, html=None, unsubscribe_line=None):
        raise ProviderError("boom for someone@example.org")


def test_the_three_filters_are_the_ones_the_alarms_need():
    assert set(PATTERNS) == {"api_errors", "email_send_failed", "client_errors"}


def test_an_unhandled_api_error_line_matches_only_the_api_errors_filter(app_env):
    app_env(app_env="dev", database_url="postgresql://postgres@127.0.0.1:1/nowhere")
    api = create_app()

    @api.get("/api/boom-for-alarm-test")
    def boom():
        raise RuntimeError("secret value")

    with TestClient(api, raise_server_exceptions=False) as c, logs.capture() as lines:
        assert c.get("/api/boom-for-alarm-test").status_code == 500
    errors = [line for line in lines if line["event"] == "unhandled error"]
    assert errors and errors[0]["level"] == "error" and errors[0]["component"] == "api"
    assert firing(errors[0]) == {"api_errors"}


def test_a_client_error_line_matches_only_the_client_errors_filter(client):
    with logs.capture() as lines:
        reply = client.post("/api/client-errors", json={
            "kind": "error", "app": "web", "screen": "people", "release": "9f4148b", "error_type": "TypeError",
            "frames": [],
        })
    assert reply.status_code == 204
    line = next(line for line in lines if line["event"] == "client error")
    assert (line["level"], line["component"]) == ("error", "web")
    # Not counted as an API error: the line is at error level, but its component is the browser's.
    assert firing(line) == {"client_errors"}


def test_a_failed_email_send_line_matches_only_the_send_failed_filter():
    sender = FailureLoggingEmailSender(ExplodingSender())
    with logs.capture() as lines, pytest.raises(ProviderError):
        sender.send("codes", "someone@example.org", "Your sign-in code", "123456")
    line = next(line for line in lines if line["event"] == "email send failed")
    assert line["stream"] == "codes" and line["level"] == "warning"
    assert firing(line) == {"email_send_failed"}
    assert "someone@example.org" not in json.dumps(line)
    assert "123456" not in json.dumps(line)


@pytest.mark.parametrize("level", ["info", "warning"])
def test_an_ordinary_api_line_matches_nothing(level):
    with logs.capture() as lines:
        logs.event("permission refused", level=level, permission="manage_people", route="/api/people")
    assert firing(lines[0]) == set()


def test_ordinary_lines_match_nothing(client):
    with logs.capture() as lines:
        client.get("/api/health")
        logs.event("sign-in code not sent", level="warning", stream="codes")
        logs.event("staging email refused", level="warning", stream="codes")
        logs.event("signed in", user=1)
    assert len(lines) >= 4
    assert [firing(line) for line in lines] == [set()] * len(lines)


def test_a_client_error_at_a_lower_level_or_an_ops_error_line_is_not_an_api_error():
    ops_error = {"level": "error", "component": "ops", "event": "ops command"}
    assert firing(ops_error) == set()
    assert not matches(PATTERNS["api_errors"], {"level": "ERROR", "component": "api"}), "levels are lower case"


def test_a_line_that_is_not_json_matches_nothing():
    # CloudWatch's JSON patterns skip lines that aren't JSON; the evaluator mirrors that with an empty dict.
    assert firing({}) == set()
