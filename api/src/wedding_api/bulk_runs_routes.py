"""Bulk send endpoints (Spec 4.5, #191), over `bulk_runs.py`. Every route needs `bulk_send`
(Household-scoped: every accepted Household with Reach every Household, else the caller's Circle).

    GET  /api/bulk-runs/options            the filters' choices, the Sending Account and whether it is ready
    POST /api/bulk-runs/preview            {side?, inviter_id?, ceremony_id?, has_email?, send_again?}: who gets it,
                                           who has no email or is bouncing, today/later and one sample; no link made
    POST /api/bulk-runs                    {preview_token, keep_ready?}: 201, or 200 for a preview already confirmed
                                           (409 preview_stale, account_not_ready, nothing_to_send)
    GET  /api/bulk-runs                    the runs: who, when, filters, counts by status
    GET  /api/bulk-runs/{run_id}           each Household's addresses and status
    POST /api/bulk-runs/{run_id}/cancel    withdraw the still-queued emails

Refusals: 401; the fixed 403; `404 not_found` for a run or preview that isn't the caller's to see;
`422` with a code per field. Log lines carry ids and counts only (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import hot_periods, logs
from .bulk_runs import BulkError, BulkRuns, Invalid
from .households import NotFound
from .providers import Scheduler
from .route_policy import NOT_FOUND_BODY, parse_uuid, require
from .sending_account import SendingAccount

NEEDS = "bulk_send"
KEEP_READY = timedelta(hours=6)
NUDGE = 25  # handed over within the Confirm request; the worker's schedule takes the rest

logs.register_field("bulk_run", "id")
logs.register_field("cancelled_count", "count")


def bulk_runs_router(
    engine: sa.Engine, sending: SendingAccount, scheduler: Scheduler, clock: Callable[[], datetime],
    public_address: Callable[[str], str], wedding_domain_ready: bool,
) -> APIRouter:
    router = APIRouter()
    runs = BulkRuns(engine, clock, public_address)

    def reach(request: Request, actor):
        return request.app.state.access.reach(actor, NEEDS)

    def account(conn: sa.Connection) -> tuple[str, bool]:
        """The chosen Sending Account and whether it can send now."""
        overview = sending.overview(conn, wedding_domain_ready)
        ready = next(a["ready"] for a in overview["accounts"] if a["id"] == overview["account"])
        return overview["account"], ready

    def run(action):
        try:
            return action()
        except NotFound:
            return JSONResponse(NOT_FOUND_BODY, status_code=404)
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except BulkError as exc:
            logs.event("bulk send refused", outcome=exc.code)
            return JSONResponse({"error": exc.code}, status_code=exc.status)

    def with_account(body: dict) -> dict:
        with engine.connect() as conn:
            chosen, ready = account(conn)
        return {**body, "account": chosen, "account_ready": ready}

    @router.get("/api/bulk-runs/options")
    def options(request: Request, actor=require(NEEDS)):
        return with_account(runs.options(reach(request, actor)))

    @router.post("/api/bulk-runs/preview")
    def preview(request: Request, raw=Body(None), actor=require(NEEDS)):
        def seen():
            found = runs.preview(actor, reach(request, actor), {} if raw is None else raw, sending)
            logs.event("bulk send previewed", count=found["emails"], by=actor.id)
            return with_account(found)

        return run(seen)

    def keep_ready(actor) -> tuple[str, str | None]:
        """Spec 4.5: a Hot Period of the next hours, so relatives opening their links aren't kept waiting."""
        now = clock()
        body = {
            "name": f"Bulk send {now.astimezone(hot_periods.IST):%d %b %H:%M}",
            "starts_at": now.isoformat(), "ends_at": (now + KEEP_READY).isoformat(),
        }
        try:
            made = hot_periods.add(engine, scheduler, body, actor, now)
        except Exception as failure:  # noqa: BLE001 - the Bulk Run is already made; say so instead of failing
            logs.event("bulk hot period failed", level="warning", by=actor.id, exc=failure)
            return "failed", None
        return "added" if made["schedule"] == "in_place" else "not_in_place", made["id"]

    @router.post("/api/bulk-runs", status_code=201)
    def confirm(request: Request, raw=Body(None), actor=require(NEEDS)):
        def make():
            body = raw if isinstance(raw, dict) else {}
            wanted = body.get("keep_ready", False)
            if set(body) - {"preview_token", "keep_ready"} or not isinstance(wanted, bool):
                raise Invalid({"body": "invalid_body"})
            if not isinstance(body.get("preview_token"), str):
                raise Invalid({"preview_token": "required"})
            within = reach(request, actor)
            run_id, created = runs.confirm(actor, within, body["preview_token"], sending, lambda conn: account(conn)[1])
            hot_period = None
            if created:
                made = runs.summary_of(actor, within, run_id)
                logs.event("bulk run started", bulk_run=run_id, count=made["emails"], by=actor.id)
                if wanted:
                    hot_period, hot_period_id = keep_ready(actor)
                    if hot_period_id:
                        runs.set_hot_period(run_id, hot_period_id)
                try:
                    sending.nudge(limit=NUDGE)
                except Exception as failure:  # noqa: BLE001 - the schedule hands them over within 5 minutes
                    logs.event("bulk nudge failed", level="warning", bulk_run=run_id, exc=failure)
            return JSONResponse(
                {**runs.summary_of(actor, within, run_id), "hot_period": hot_period}, status_code=201 if created else 200
            )

        return run(make)

    @router.get("/api/bulk-runs")
    def listed(request: Request, actor=require(NEEDS)):
        return {"runs": runs.list(actor, reach(request, actor))}

    @router.get("/api/bulk-runs/{run_id}")
    def detail(request: Request, run_id: str, actor=require(NEEDS)):
        def read():
            rid = parse_uuid(run_id)
            if rid is None:
                raise NotFound
            return runs.detail(actor, reach(request, actor), rid)

        return run(read)

    @router.post("/api/bulk-runs/{run_id}/cancel")
    def cancel(request: Request, run_id: str, actor=require(NEEDS)):
        def stop():
            rid = parse_uuid(run_id)
            if rid is None:
                raise NotFound
            withdrawn = runs.cancel(actor, reach(request, actor), rid)
            logs.event("bulk run cancelled", bulk_run=rid, cancelled_count=withdrawn, by=actor.id)
            return {**runs.summary_of(actor, reach(request, actor), rid), "cancelled": withdrawn}

        return run(stop)

    return router
