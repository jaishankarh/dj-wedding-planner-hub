"""Events AWS delivers to the API function itself (Spec 4.5, #185).

An EventBridge Scheduler schedule invokes the API function with a JSON payload. The Lambda Web
Adapter forwards a payload that isn't an HTTP request to its pass-through path, `POST /events`
(its default), so the API receives it as an ordinary request. Only AWS can send one: the function's
URL needs an AWS-signed request and CloudFront routes only `/api/*` and the web app. The body is
`{"command": "<name>"}`; each command has one handler in `HANDLERS`, and a later job registers its own
with `register`.

**warm-ping** (Hot Periods): runs the cheap database check (`SELECT 1`, the part of `/api/health`
that proves the connection works), touches no Household data and writes **one** scrubbed log line
(`warm ping`, result `ok` or `database-unreachable`). The generic `request` line is skipped for
this route (`request_ids.QUIET_ROUTES`), so a ping costs one line.
"""

from __future__ import annotations

from collections.abc import Callable

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import logs

Handler = Callable[[Request], JSONResponse]
HANDLERS: dict[str, Handler] = {}


def register(command: str, handler: Handler) -> None:
    if command in HANDLERS:
        raise ValueError(f"event command {command!r} is already registered")
    HANDLERS[command] = handler


def warm_ping(request: Request) -> JSONResponse:
    engine = request.app.state.engine
    try:
        if engine is None:
            raise RuntimeError("no database")
        with engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))
    except Exception:  # noqa: BLE001 - the line says the database didn't answer, nothing more
        logs.event("warm ping", level="warning", result="database-unreachable")
        return JSONResponse({"ok": False}, status_code=503)
    logs.event("warm ping", result="ok")
    return JSONResponse({"ok": True})


register("warm-ping", warm_ping)


def events_router() -> APIRouter:
    router = APIRouter()

    @router.post("/events")
    async def deliver(request: Request):
        try:
            body = await request.json()
        except ValueError:
            body = None
        command = body.get("command") if isinstance(body, dict) else None
        handler = HANDLERS.get(command) if isinstance(command, str) else None
        if handler is None:
            return JSONResponse({"error": "unknown_event"}, status_code=400)
        return handler(request)

    return router
