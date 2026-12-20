"""The request ID middleware (ADR-021, ticket #148).

Outermost in the API, so every answer gets it: takes `X-Request-ID` when it is a UUID,
makes one up otherwise, sets it for every log line of the call (`logs.request_context`),
returns it on every response and writes one `request` line per call (but see `QUIET_ROUTES`): method, route
template, status and duration, never the raw path or query (ids and link tokens live
there). A call no route matched is logged with route `unmatched`.

An exception nothing else handled is logged as `unhandled error` (type and frames only)
and answered `500 {"error": "internal"}` with the request ID, which a person can quote.

It also stamps every response, whatever answered it (a route, a refusal, a 404, a 500), with
`Cache-Control: no-store` and `X-Content-Type-Options: nosniff` (#152), so no relative's data is
kept by a shared phone's browser or a proxy and no answer is read as another content type.
"""

from __future__ import annotations

import json
import time

from . import logs

HEADER = b"x-request-id"
# Set on every answer, replacing any other value (#152).
PRIVATE_HEADERS = ((b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"))
UNMATCHED = "unmatched"
# Calls from AWS itself that write their own one line (the warm ping, Spec 4.5): no `request` line besides.
QUIET_ROUTES = frozenset({"/events"})


class RequestIdMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        given = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == HEADER), None)
        started = time.perf_counter()
        status = {"code": 500, "sent": False}

        with logs.request_context(given) as request_id:

            async def send_with_id(message):
                if message["type"] == "http.response.start":
                    replaced = {HEADER, *(name for name, _ in PRIVATE_HEADERS)}
                    headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in replaced]
                    message = {**message, "headers": [*headers, (HEADER, request_id.encode()), *PRIVATE_HEADERS]}
                    status["code"], status["sent"] = message["status"], True
                await send(message)

            try:
                await self.app(scope, receive, send_with_id)
            except Exception as error:  # noqa: BLE001 - logged scrubbed, answered with the reference
                logs.event("unhandled error", level="error", exc=error)
                if not status["sent"]:
                    body = json.dumps({"error": "internal"}).encode()
                    await send_with_id(
                        {
                            "type": "http.response.start",
                            "status": 500,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
                        }
                    )
                    await send_with_id({"type": "http.response.body", "body": body})
                status["code"] = 500
            finally:
                route = getattr(scope.get("route"), "path", None) or UNMATCHED
                if route not in QUIET_ROUTES:
                    logs.event(
                        "request",
                        method=scope.get("method"),
                        route=route,
                        status=status["code"],
                        duration_ms=round((time.perf_counter() - started) * 1000, 1),
                    )
