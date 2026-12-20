"""The request ID middleware (ADR-021, ticket #148).

Outermost in the API, so every answer gets it: takes `X-Request-ID` when it is a UUID,
makes one up otherwise, sets it for every log line of the call (`logs.request_context`),
returns it on every response and writes one `request` line per call: method, route
template, status and duration, never the raw path or query (ids and link tokens live
there). A call no route matched is logged with route `unmatched`.

An exception nothing else handled is logged as `unhandled error` (type and frames only)
and answered `500 {"error": "internal"}` with the request ID, which a person can quote.
"""

from __future__ import annotations

import json
import time

from . import logs

HEADER = b"x-request-id"
UNMATCHED = "unmatched"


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
                    headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != HEADER]
                    message = {**message, "headers": [*headers, (HEADER, request_id.encode())]}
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
                route = scope.get("route")
                logs.event(
                    "request",
                    method=scope.get("method"),
                    route=getattr(route, "path", None) or UNMATCHED,
                    status=status["code"],
                    duration_ms=round((time.perf_counter() - started) * 1000, 1),
                )
