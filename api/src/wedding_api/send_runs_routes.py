"""Send Runs over HTTP (Spec 4.4, #217), over `send_runs.py`. Send to Circle for every route, and
every answer is cut to the caller's reach at that moment. A run belongs to the person who started it.

    GET  /api/send-runs/current          the caller's open run, or {"run": null}
    POST /api/send-runs                  {channel?, include_sent?, status?, proposer_id?} start one
    POST /api/send-runs/{id}/skip        {household_id}
    POST /api/send-runs/{id}/pause | resume | finish

Composing and recording a send are the Household's own routes (`dispatch_routes.py`); the record
names the run (`send_run_id`). Refusals: 401; the fixed 403; `404 not_found` for another person's
run; `409 run_open`, `409 nothing_to_send`, `409 run_finished`; `422` with a code per field.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .dispatch import PERSONAL_CHANNELS, Refused
from .dispatch_access import STATUSES
from .households import NotFound
from .route_policy import NOT_FOUND_BODY, parse_uuid, require
from .send_runs import InvitationItems, SendRuns

NEEDS = "send_to_circle"
_FILTERS = {"channel", "include_sent", "status", "proposer_id"}


def _filter(raw) -> tuple[dict, dict]:
    """(the filter, the errors by field)."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict) or set(raw) - _FILTERS:
        return {}, {"body": "unknown_field" if isinstance(raw, dict) else "invalid_body"}
    errors = {}
    channel, status, proposer = raw.get("channel"), raw.get("status"), raw.get("proposer_id")
    include_sent = raw.get("include_sent", False)
    if channel is not None and channel not in PERSONAL_CHANNELS:
        errors["channel"] = "invalid_channel"
    if status is not None and status not in STATUSES:
        errors["status"] = "invalid_invitation_status"
    if proposer not in (None, "none"):
        parsed = parse_uuid(proposer)
        if parsed is None:
            errors["proposer_id"] = "invalid_proposer"
        else:
            proposer = str(parsed)
    if not isinstance(include_sent, bool):
        errors["include_sent"] = "invalid_include_sent"
    elif status is not None:
        # A run over one status includes what that status means; those two are still to send.
        include_sent = status not in ("not_sent", "some_sent")
    return {"channel": channel, "status": status, "proposer_id": proposer, "include_sent": include_sent}, errors


def send_runs_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    runs = SendRuns(engine, clock, InvitationItems(engine, clock))

    def answer(action):
        try:
            return action()
        except NotFound:
            return JSONResponse(NOT_FOUND_BODY, status_code=404)
        except Refused as exc:
            return JSONResponse({"error": exc.code}, status_code=409)

    def reach(request: Request, actor):
        return request.app.state.access.reach(actor, NEEDS)

    def note(event: str, state: dict, actor) -> dict:
        logs.event(event, run=uuid.UUID(state["run"]["id"]), by=actor.id, count=state["run"]["total"])
        return state

    @router.get("/api/send-runs/current")
    def current(request: Request, actor=require(NEEDS)):
        return runs.current(actor.id, reach(request, actor))

    @router.post("/api/send-runs", status_code=201)
    def start(request: Request, raw=Body(None), actor=require(NEEDS)):
        filter, errors = _filter(raw)
        if errors:
            return JSONResponse({"error": "invalid_request", "fields": errors}, status_code=422)
        return answer(lambda: note("send run started", runs.start(actor.id, reach(request, actor), filter), actor))

    def change(run_id: str, action):
        found = parse_uuid(run_id)
        if found is None:
            return JSONResponse(NOT_FOUND_BODY, status_code=404)
        return answer(lambda: action(found))

    @router.post("/api/send-runs/{run_id}/skip")
    def skip(request: Request, run_id: str, raw=Body(None), actor=require(NEEDS)):
        item = parse_uuid(raw.get("household_id")) if isinstance(raw, dict) else None
        if item is None:
            return JSONResponse({"error": "invalid_request", "fields": {"household_id": "invalid_household"}}, status_code=422)

        def action(found):
            state, skipped = runs.skip(found, actor.id, reach(request, actor), item)
            if skipped:
                logs.event("send run household skipped", run=found, household=item, by=actor.id)
            return state

        return change(run_id, action)

    @router.post("/api/send-runs/{run_id}/pause")
    def pause(request: Request, run_id: str, actor=require(NEEDS)):
        return change(run_id, lambda found: note("send run paused", runs.pause(found, actor.id, reach(request, actor)), actor))

    @router.post("/api/send-runs/{run_id}/resume")
    def resume(request: Request, run_id: str, actor=require(NEEDS)):
        return change(run_id, lambda found: note("send run resumed", runs.resume(found, actor.id, reach(request, actor)), actor))

    @router.post("/api/send-runs/{run_id}/finish")
    def finish(request: Request, run_id: str, actor=require(NEEDS)):
        return change(run_id, lambda found: note("send run finished", runs.finish(found, actor.id, reach(request, actor)), actor))

    return router
