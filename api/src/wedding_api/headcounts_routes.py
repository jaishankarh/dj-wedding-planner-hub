"""Headcount routes (Spec 6c.1, #300). `headcounts.py` does the work. All need Manage Headcounts.

    GET/POST     /api/ceremonies/{ceremony_id}/headcount-items
    PATCH/DELETE /api/headcount-items/{item_id}
    GET          /api/headcount-items/{item_id}/proposal   `?ai=false` leaves the AI suggestion out
    GET/PUT      /api/settings/headcounts     the rules baseline's rates, as whole percents, and
                                              `ai_fallback` (changed by the Super Admin only)

A proposal's `ai` is null (not asked, nothing to ask, or no model set up), `{number, explanation}` or
`{unavailable: reason}`. The page reads the numbers with `?ai=false` first, so they never wait.

Errors are `{"error": code}` (422 may add `fields`), never echoing a value; an unknown or removed
Item or Ceremony is `404 not_found`. Logs carry ids and counts only, never names.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import headcounts, logs
from .households import WEDDING_TZ
from .providers import HeadcountEstimator, HeadcountSuggestion, HeadcountUnavailable
from .route_policy import SUPER_ADMIN, parse_uuid, refuse, require
from .setup_routes import read_json

logs.register_field("code", "enum")
logs.register_field("ceremony", "id")
logs.register_field("headcount_item", "id")

NEEDS = "manage_headcounts"


def headcounts_router(engine: sa.Engine, clock: Callable[[], datetime], estimator: HeadcountEstimator) -> APIRouter:
    router = APIRouter()

    def refused(error: headcounts.HeadcountError, actor) -> JSONResponse:
        logs.event("headcount refused", code=error.code, by=actor.id)
        body = {"error": error.code, **({"fields": error.fields} if error.fields else {})}
        return JSONResponse(body, status_code=error.status)

    @router.get("/api/ceremonies/{ceremony_id}/headcount-items")
    def list_items(ceremony_id: str, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                return {"items": headcounts.items(conn, parse_uuid(ceremony_id))}
        except headcounts.HeadcountError as error:
            return refused(error, actor)

    @router.post("/api/ceremonies/{ceremony_id}/headcount-items")
    async def add_item(ceremony_id: str, request: Request, actor=require(NEEDS)):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                item = headcounts.add_item(conn, parse_uuid(ceremony_id), body, actor.id, clock())
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        logs.event("headcount item added", headcount_item=item["id"], ceremony=item["ceremony_id"], by=actor.id)
        return JSONResponse(item, status_code=201)

    @router.patch("/api/headcount-items/{item_id}")
    async def edit_item(item_id: str, request: Request, actor=require(NEEDS)):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                item = headcounts.edit_item(conn, parse_uuid(item_id), body)
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        logs.event("headcount item edited", headcount_item=item["id"], ceremony=item["ceremony_id"], count=len(body), by=actor.id)
        return item

    @router.delete("/api/headcount-items/{item_id}")
    def remove_item(item_id: str, actor=require(NEEDS)):
        try:
            with engine.begin() as conn:
                item = headcounts.remove_item(conn, parse_uuid(item_id), actor.id, clock())
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        logs.event("headcount item removed", headcount_item=item["id"], ceremony=item["ceremony_id"], by=actor.id)
        return Response(status_code=204)

    @router.get("/api/headcount-items/{item_id}/proposal")
    def proposal(item_id: str, ai: bool = True, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                found, question = headcounts.proposal_and_question(
                    conn, parse_uuid(item_id), clock().astimezone(WEDDING_TZ).date()
                )
                allow_fallback = headcounts.ai_fallback(conn)
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        logs.event(
            "headcount proposed", headcount_item=found["item"]["id"], ceremony=found["item"]["ceremony_id"],
            count=found["maximum"], by=actor.id,
        )
        if ai and question is not None:  # the database connection is closed: the model may take seconds
            found["ai"] = _suggestion(estimator.suggest(question, allow_fallback))
        return found

    def settings(conn) -> dict:
        return {**asdict(headcounts.rates(conn)), "ai_fallback": headcounts.ai_fallback(conn)}

    @router.get("/api/settings/headcounts")
    def read_rates(actor=require(NEEDS)):
        with engine.connect() as conn:
            return settings(conn)

    @router.put("/api/settings/headcounts")
    async def write_rates(request: Request, actor=require(NEEDS)):
        body = await read_json(request)
        body = body if isinstance(body, dict) else {}
        switch = "ai_fallback" in body
        if switch and actor.role != SUPER_ADMIN:  # by identity, never a Permission (ADR-018, ADR-022)
            return refuse(request, actor, "super_admin_only")
        rest = {key: value for key, value in body.items() if key != "ai_fallback"}
        switched = False
        try:
            with engine.begin() as conn:
                if switch and not isinstance(body["ai_fallback"], bool):
                    raise headcounts.HeadcountError("invalid_request", 422, {"ai_fallback": "invalid"})
                changed = headcounts.change_rates(conn, rest, actor) if rest or not switch else []
                if switch:
                    switched = headcounts.change_ai_fallback(conn, body["ai_fallback"], actor)
                result = settings(conn)
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        if changed:
            logs.event("headcount rates changed", count=len(changed), by=actor.id)
        if switched:
            logs.event("headcount ai fallback changed", outcome="on" if result["ai_fallback"] else "off", by=actor.id)
        return result

    return router


def _suggestion(found: HeadcountSuggestion | HeadcountUnavailable) -> dict | None:
    if isinstance(found, HeadcountUnavailable):
        return None if found.reason == "not_set_up" else {"unavailable": found.reason}
    return {"number": found.number, "explanation": found.explanation}
