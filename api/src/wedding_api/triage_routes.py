"""Triage Inbox endpoints (Spec 5.3, #287). Every route needs Handle Replies (`handle_replies`).

    GET  /api/replies?state=&match=        the Inbox: Unread first, with counts
    GET  /api/replies/summary              counts for the Inbox badge and the Planning Digest
    GET  /api/replies/{reply_id}           one Reply (marks it Read)
    POST /api/replies/{reply_id}/resolve   Resolved
    POST /api/replies/{reply_id}/unresolve Unread again

A Reply names its Household (name, Side, Inviter) to every holder; the Household's id comes back only
when the caller reaches that Household for Manage Households (the one access check), so a Coordinator
sees whose it is but can't open it. These routes take no `{household_id}`: the Household-scoped
routes of later tickets (`/api/households/{household_id}/replies`, attach) join the staff
cross-Household catalogue. Log lines carry ids, match and state only (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .route_policy import parse_uuid, require
from .triage import MATCH_FILTERS, STATES, Triage

NEEDS = "handle_replies"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _reaches(request: Request, actor) -> Callable:
    access = request.app.state.access
    return lambda household_id: access.may(actor, "manage_households", household=household_id)


def triage_router(engine: sa.Engine, clock: Callable[[], datetime], storage=None) -> APIRouter:
    router = APIRouter()
    triage = Triage(engine, clock, storage)

    @router.get("/api/replies")
    def inbox(state: str | None = None, match: str | None = None, actor=require(NEEDS)):
        fields = {}
        if state is not None and state not in STATES:
            fields["state"] = "invalid_state"
        if match is not None and match not in MATCH_FILTERS:
            fields["match"] = "invalid_match"
        if fields:
            return JSONResponse({"error": "invalid_request", "fields": fields}, status_code=422)
        return triage.list(state, match)

    @router.get("/api/replies/summary")
    def summary(actor=require(NEEDS)):
        return triage.summary()

    @router.get("/api/replies/{reply_id}")
    def read(request: Request, reply_id: str, actor=require(NEEDS)):
        rid = parse_uuid(reply_id)
        found = triage.read(rid, _reaches(request, actor)) if rid else None
        return found if found else _not_found()

    @router.post("/api/replies/{reply_id}/resolve")
    def resolve(request: Request, reply_id: str, actor=require(NEEDS)):
        rid = parse_uuid(reply_id)
        found = triage.resolve(rid, actor.id, _reaches(request, actor)) if rid else None
        return found if found else _not_found()

    @router.post("/api/replies/{reply_id}/unresolve")
    def unresolve(request: Request, reply_id: str, actor=require(NEEDS)):
        rid = parse_uuid(reply_id)
        found = triage.unresolve(rid, actor.id, _reaches(request, actor)) if rid else None
        return found if found else _not_found()

    return router
