"""Headcount routes (Spec 6c.1, #300). `headcounts.py` does the work. All need Manage Headcounts.

    GET/POST     /api/ceremonies/{ceremony_id}/headcount-items
    PATCH/DELETE /api/headcount-items/{item_id}
    GET          /api/headcount-items/{item_id}/proposal   `?ai=false` leaves the AI suggestion out
    GET/PUT      /api/headcount-items/{item_id}/headcount  the saved number; PUT revises or finalizes
    GET          /api/headcount-items/{item_id}/history    the changes since first finalizing
    GET          /api/vendors/{vendor_id}/sheet?ceremony=  the Vendor sheet (#325); `&format=csv`
    GET/PUT      /api/settings/headcounts     the rules baseline's rates, as whole percents, and
                                              `ai_fallback` (changed by the Super Admin only)

A proposal's `ai` is null (not asked, nothing to ask, or no model set up), `{number, explanation}` or
`{unavailable: reason}`. The page reads the numbers with `?ai=false` first, so they never wait.

Errors are `{"error": code}` (422 may add `fields`), never echoing a value; an unknown or removed
Item or Ceremony is `404 not_found`. Saving an overridden Headcount, or editing or removing its Item, by
anyone but the Super Admin is `409 overridden`; removing a finalized Item, or changing it other than
by linking its first Vendor, `409 finalized`. Logs carry ids and counts only, never
names or notes.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import headcounts, logs, override_lock, vendor_sheet_csv, vendors
from .households import WEDDING_TZ
from .providers import HeadcountEstimator, HeadcountSuggestion, HeadcountUnavailable
from .route_policy import SUPER_ADMIN, parse_uuid, refuse, require
from .setup_routes import read_json

logs.register_field("code", "enum")
logs.register_field("ceremony", "id")
logs.register_field("headcount_item", "id")
logs.register_field("vendor", "id")

NEEDS = "manage_headcounts"


def headcounts_router(engine: sa.Engine, clock: Callable[[], datetime], estimator: HeadcountEstimator) -> APIRouter:
    router = APIRouter()

    def refused(error: headcounts.HeadcountError, actor) -> JSONResponse:
        logs.event("headcount refused", code=error.code, by=actor.id)
        body = {"error": error.code, **({"fields": error.fields} if error.fields else {})}
        return JSONResponse(body, status_code=error.status)

    def today():
        return clock().astimezone(WEDDING_TZ).date()

    @router.get("/api/ceremonies/{ceremony_id}/headcount-items")
    def list_items(ceremony_id: str, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                ceremony = parse_uuid(ceremony_id)
                found = headcounts.items(conn, ceremony)  # 404 first
                states = headcounts.status(conn, today(), ceremony)
                marks = override_lock.status(conn, headcounts.OVERRIDE, [s["item_id"] for s in states])
                return {
                    "items": found,
                    "vendors": vendors.serving(conn, ceremony),
                    "status": {
                        s["item_id"]: {
                            **{key: s[key] for key in ("finalized", "number", "moved_since_finalized")},
                            "override": marks.get(s["item_id"]),
                        }
                        for s in states
                    },
                }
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
                item = headcounts.edit_item(conn, parse_uuid(item_id), body, actor)
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        except override_lock.Overridden:
            return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)
        logs.event("headcount item edited", headcount_item=item["id"], ceremony=item["ceremony_id"], count=len(body), by=actor.id)
        return item

    @router.delete("/api/headcount-items/{item_id}")
    def remove_item(item_id: str, actor=require(NEEDS)):
        try:
            with engine.begin() as conn:
                item = headcounts.remove_item(conn, parse_uuid(item_id), actor, clock())
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        except override_lock.Overridden:
            return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)
        logs.event("headcount item removed", headcount_item=item["id"], ceremony=item["ceremony_id"], by=actor.id)
        return Response(status_code=204)

    @router.get("/api/headcount-items/{item_id}/proposal")
    def proposal(item_id: str, ai: bool = True, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                found, question = headcounts.proposal_and_question(
                    conn, parse_uuid(item_id), today()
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

    @router.get("/api/headcount-items/{item_id}/headcount")
    def read_headcount(item_id: str, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                return headcounts.headcount(conn, parse_uuid(item_id), today())
        except headcounts.HeadcountError as error:
            return refused(error, actor)

    @router.put("/api/headcount-items/{item_id}/headcount")
    async def save_headcount(item_id: str, request: Request, actor=require(NEEDS)):
        body = await read_json(request)
        found_id = parse_uuid(item_id)
        try:
            with engine.begin() as conn:
                what, ceremony, number = headcounts.save(conn, found_id, body, actor, clock())
                result = headcounts.headcount(conn, found_id, today())
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        except override_lock.Overridden:
            return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)
        if what:
            logs.event(f"headcount {what}", headcount_item=str(found_id), ceremony=ceremony, count=number, by=actor.id)
        return result

    @router.get("/api/headcount-items/{item_id}/history")
    def read_history(item_id: str, actor=require(NEEDS)):
        try:
            with engine.connect() as conn:
                return {"events": headcounts.history(conn, parse_uuid(item_id))}
        except headcounts.HeadcountError as error:
            return refused(error, actor)

    @router.get("/api/vendors/{vendor_id}/sheet")
    def read_sheet(vendor_id: str, ceremony: str = "", format: str = "json", actor=require(NEEDS)):
        if format not in ("json", "csv"):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        try:
            with engine.connect() as conn:
                sheet = headcounts.vendor_sheet(conn, parse_uuid(vendor_id), parse_uuid(ceremony))
        except headcounts.HeadcountError as error:
            return refused(error, actor)
        logs.event(
            "vendor sheet read", vendor=sheet["vendor"]["id"], ceremony=sheet["ceremony"]["id"],
            count=len(sheet["items"]), by=actor.id,
        )
        if format == "json":
            return sheet
        return Response(
            vendor_sheet_csv.render(sheet), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="vendor-sheet.csv"'},
        )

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
