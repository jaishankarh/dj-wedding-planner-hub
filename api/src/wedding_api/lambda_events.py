"""Serves a Lambda handler to the Lambda Web Adapter (Spec 0.1, #100).

The API image carries the Web Adapter in `/opt/extensions`, so Lambda starts it in
every function made from the image, the ops function included, and the adapter is
that function's runtime client. A second client (such as `awslambdaric`) would fight
it for invocations. So when the image is started with a handler as its command (the
ops function: `wedding_api.ops_lambda.handler`, set in infra/modules/app), the
entrypoint runs this server instead of the API:

    python -m wedding_api.lambda_events wedding_api.ops_lambda.handler

The adapter POSTs each non-HTTP event (`{"command": "migrate"}`) to its pass-through
path, `/events`. The handler's return value comes back as 200 JSON, which Lambda
returns as the invocation's payload. Any exception answers 500, which the ops function's
`AWS_LWA_ERROR_STATUS_CODES=500` (infra/modules/app) turns into a failed invocation (FunctionError):
`OpsFailed` carries its JSON report, anything else only its type, because its message
could hold a connection URL. Any GET answers 200, for the adapter's readiness check.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer

DEFAULT_PORT = 8080  # the adapter's default AWS_LWA_PORT


def load_handler(handler_path: str) -> Callable:
    module_name, _, attribute = handler_path.rpartition(".")
    try:
        handler = getattr(importlib.import_module(module_name), attribute)
    except (ImportError, AttributeError, ValueError):
        raise SystemExit(f"no Lambda handler {handler_path!r}") from None
    if not callable(handler):
        raise SystemExit(f"no Lambda handler {handler_path!r}")
    return handler


def _report_for(failure: Exception) -> dict:
    message = str(failure)
    try:
        report = json.loads(message)  # OpsFailed: its message is the JSON report
    except ValueError:
        report = None
    if isinstance(report, dict):
        return report
    return {"result": "error", "error": type(failure).__name__}


def make_server(handler_path: str, host: str = "127.0.0.1", port: int = DEFAULT_PORT) -> HTTPServer:
    handler = load_handler(handler_path)

    class EventRequest(BaseHTTPRequestHandler):
        def do_GET(self):  # the adapter's readiness check
            self._answer(200, {"ready": True})

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            try:
                event = json.loads(self.rfile.read(length) or b"null")
                status, body = 200, handler(event, None)
            except Exception as failure:  # noqa: BLE001 - every failure must fail the invocation
                status, body = 500, _report_for(failure)
            self._answer(status, body)

        def _answer(self, status: int, body) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):  # noqa: A002 - no request lines in the logs
            pass

    return HTTPServer((host, port), EventRequest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wedding_api.lambda_events", description=__doc__.split("\n\n")[0])
    parser.add_argument("handler", help="dotted path of the handler, e.g. wedding_api.ops_lambda.handler")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    port = int(os.environ.get("AWS_LWA_PORT") or os.environ.get("PORT") or DEFAULT_PORT)
    server = make_server(args.handler, host="127.0.0.1", port=port)
    print(f"serving {args.handler} on port {port}", flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
