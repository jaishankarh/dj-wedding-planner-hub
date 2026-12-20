"""The smoke check, seen from outside: a stub stack over real HTTP, then the CLI's exit code.

The real dev stack is covered by web/e2e/smoke.e2e.ts.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from wedding_api import smoke_check

SHELL = "<!doctype html><html><body><div id=\"root\"></div></body></html>"


class Stack:
    """A fake web + API stack. `routes` maps a path to (status, headers, body)."""

    def __init__(self, environment="staging", release="abc1234", noindex=True):
        health = {"environment": environment, "release": release, "schema_revision": "0002", "database": "ok"}
        config = {"environment": environment, "release": release, "apiBase": "/api"}
        page_headers = {"Content-Type": "text/html"}
        if noindex:
            page_headers["X-Robots-Tag"] = "noindex, nofollow"
        self.routes = {
            "/config.json": (200, {"Content-Type": "application/json"}, json.dumps(config)),
            "/api/health": (200, {"Content-Type": "application/json"}, json.dumps(health)),
            "/": (200, page_headers, SHELL),
        }
        stack = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                status, headers, body = stack.routes.get(self.path, (404, {}, "not found"))
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def set_json(self, path, status=200, **body):
        self.routes[path] = (status, {"Content-Type": "application/json"}, json.dumps(body))

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stack():
    made = []

    def make(**kwargs):
        made.append(Stack(**kwargs))
        return made[-1]

    yield make
    for s in made:
        s.close()


def run(stack, capsys, environment="staging", release="abc1234"):
    code = smoke_check.main(["--base-url", stack.url, "--environment", environment, "--release", release])
    return code, capsys.readouterr().out


def test_passes_when_environment_and_release_match(stack, capsys):
    code, out = run(stack(), capsys)

    assert code == 0
    assert not [l for l in out.splitlines() if l.startswith("FAIL ")]
    assert "config.json" in out and "api/health" in out and "page shell" in out and "noindex" in out


def test_fails_on_a_mismatched_release_in_config_and_health(stack, capsys):
    code, out = run(stack(release="old0000"), capsys)

    assert code == 1
    assert "FAIL config.json: release is 'old0000', expected 'abc1234'" in out
    assert "FAIL api/health: release is 'old0000', expected 'abc1234'" in out


def test_fails_on_a_mismatched_environment(stack, capsys):
    code, out = run(stack(environment="production"), capsys, environment="staging")

    assert code == 1
    assert "FAIL config.json: environment is 'production', expected 'staging'" in out
    assert "FAIL api/health: environment is 'production', expected 'staging'" in out


def test_fails_when_the_database_is_unreachable(stack, capsys):
    s = stack()
    s.set_json("/api/health", status=503, environment="staging", release="abc1234", schema_revision=None, database="unreachable")

    code, out = run(s, capsys)

    assert code == 1
    assert "FAIL api/health: database is unreachable (HTTP 503)" in out


def test_staging_fails_without_the_noindex_header(stack, capsys):
    code, out = run(stack(noindex=False), capsys)

    assert code == 1
    assert "FAIL noindex: the page has no X-Robots-Tag noindex header (required on staging)" in out


def test_production_and_dev_do_not_need_noindex(stack, capsys):
    for environment in ("production", "dev"):
        code, out = run(stack(environment=environment, noindex=False), capsys, environment=environment)
        assert code == 0, out
        assert "noindex" not in out


def test_fails_when_the_page_shell_does_not_load(stack, capsys):
    s = stack()
    s.routes["/"] = (200, {"Content-Type": "text/html", "X-Robots-Tag": "noindex"}, "<html>CloudFront error</html>")

    code, out = run(s, capsys)

    assert code == 1
    assert "FAIL page shell: / did not return the app (no #root element)" in out


def test_fails_clearly_when_config_json_is_not_json(stack, capsys):
    s = stack()
    s.routes["/config.json"] = (200, {"Content-Type": "text/html"}, SHELL)

    code, out = run(s, capsys)

    assert code == 1
    assert "FAIL config.json: not JSON" in out


def test_reports_every_failure_not_only_the_first(stack, capsys):
    code, out = run(stack(release="old0000", noindex=False), capsys)

    assert code == 1
    assert [l for l in out.splitlines() if l.startswith("FAIL ")].__len__() == 3


def test_fails_clearly_when_the_stack_is_unreachable(capsys):
    code = smoke_check.main(["--base-url", "http://127.0.0.1:1", "--environment", "dev", "--release", "x", "--timeout", "2"])
    out = capsys.readouterr().out

    assert code == 1
    assert "FAIL config.json: could not reach http://127.0.0.1:1/config.json" in out


def test_usage_errors_exit_2(capsys):
    with pytest.raises(SystemExit) as exit_:
        smoke_check.main(["--base-url", "http://x"])
    assert exit_.value.code == 2


def test_names_the_status_and_start_of_the_body_when_health_is_not_json(stack, capsys):
    # CloudFront answers a crashed API function with 502 and a plain-text body.
    s = stack()
    s.routes["/api/health"] = (502, {"Content-Type": "application/json"}, "Internal Server Error")

    code, out = run(s, capsys)

    assert code == 1
    assert "FAIL api/health: HTTP 502, not JSON: Internal Server Error" in out
