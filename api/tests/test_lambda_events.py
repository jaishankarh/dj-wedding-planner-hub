"""The ops function's event server (Spec 0.1, #100).

The API image carries the Lambda Web Adapter, which Lambda starts as an extension in
every function made from the image, the ops function included. So the ops function
can't use a second runtime client: its image command (`wedding_api.ops_lambda.handler`)
starts this small server instead, and the adapter hands it each invocation's event as
a POST to its pass-through path (`/events`). Tested over real HTTP, as the adapter
calls it, against a real PostgreSQL.
"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from wedding_api import lambda_events
from wedding_api.db import script_directory  # noqa: E402

HEAD = script_directory().get_current_head()

from conftest import roles_env


@pytest.fixture
def serve():
    servers = []

    def start(handler_path: str) -> str:
        server = lambda_events.make_server(handler_path, host="127.0.0.1", port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def post(url: str, event) -> tuple[int, dict]:
    request = urllib.request.Request(url, data=json.dumps(event).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as failure:
        return failure.code, json.loads(failure.read())


@pytest.fixture
def dev_db(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    return empty_db


def test_an_event_runs_the_handler_and_answers_with_its_report(serve, dev_db):
    base = serve("wedding_api.ops_lambda.handler")

    status, report = post(f"{base}/events", {"command": "migrate"})

    assert status == 200
    assert report == {"command": "migrate", "result": "upgraded", "from": None, "to": HEAD}


def test_a_failed_command_answers_500_with_the_report(serve, dev_db):
    # The ops function sets AWS_LWA_ERROR_STATUS_CODES=500, so the adapter fails the
    # invocation (FunctionError) and the deploy step stops without parsing the payload.
    base = serve("wedding_api.ops_lambda.handler")

    status, report = post(f"{base}/events", {"command": "drop-everything"})

    assert status == 500
    assert report["result"] == "unknown-command"


def test_an_unexpected_error_answers_500_without_its_message(serve, app_env):
    # No database configured at all in dev: the error could carry a connection URL,
    # so only its type is reported.
    app_env(app_env="dev", database_url="postgresql://wedding:s3cret@127.0.0.1:1/nowhere")
    base = serve("wedding_api.ops_lambda.handler")

    status, report = post(f"{base}/events", {"command": "migrate"})

    assert status == 500
    assert report["result"] == "error"
    assert "s3cret" not in json.dumps(report)


def test_the_adapter_readiness_check_gets_an_answer(serve):
    base = serve("wedding_api.ops_lambda.handler")

    with urllib.request.urlopen(f"{base}/", timeout=10) as response:
        assert response.status == 200


def test_a_handler_that_does_not_exist_is_refused_at_start():
    with pytest.raises(SystemExit):
        lambda_events.make_server("wedding_api.ops_lambda.nope", host="127.0.0.1", port=0)
