"""Households endpoints (Spec 2.1, #134). Every route needs `manage_households` and keeps the
Household id in its path, so Spec 2.2's Household reach (#126) is one check on it.

    POST  /api/households                                   create (optional Guests)
    GET   /api/households?q=&side=&language=&limit=&offset=  list and search
    GET   /api/households/{household_id}                    read
    PATCH /api/households/{household_id}                    edit
    POST  /api/households/{household_id}/guests             pre-list a Guest
    PATCH /api/households/{household_id}/guests/{guest_id}  edit a Guest
    GET   /api/households/{household_id}/history            Household history, newest first

The Households module (`households.py`) does all the work. Errors: `404 not_found` for an id
that isn't there (or a Guest of another Household), `422 {"error": "invalid_request", "fields":
{field: code}}` with no submitted value. Log lines carry ids and outcome only (ADR-021).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse

from .households import Households, Invalid, NotFound
from .route_policy import parse_uuid, require

log = logging.getLogger("wedding_api.households")

NEEDS = "manage_households"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _invalid(exc: Invalid) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def households_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    def run(action, *args):
        try:
            return action(*args)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return _invalid(exc)

    @router.post("/api/households", status_code=201)
    def create(raw=Body(None), actor=require(NEEDS)):
        result = run(households.create, actor.id, _body(raw))
        if isinstance(result, dict):
            log.info("household created id=%s guests=%d by=%s", result["id"], len(result["guests"]), actor.id)
        return result

    @router.get("/api/households")
    def search(
        q: str | None = None, side: str | None = None, language: str | None = None,
        limit: int = 50, offset: int = 0, actor=require(NEEDS),
    ):
        return run(households.search, q, side, language, limit, offset)

    @router.get("/api/households/{household_id}")
    def read(household_id: str, actor=require(NEEDS)):
        hid = parse_uuid(household_id)
        found = households.get(hid) if hid else None
        return found if found else _not_found()

    @router.patch("/api/households/{household_id}")
    def change(household_id: str, raw=Body(None), actor=require(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(households.update, actor.id, hid, _body(raw))
        if isinstance(result, dict):
            log.info("household changed id=%s by=%s", hid, actor.id)
        return result

    @router.post("/api/households/{household_id}/guests", status_code=201)
    def add_guest(household_id: str, raw=Body(None), actor=require(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(households.add_guest, actor.id, hid, _body(raw))
        if isinstance(result, dict):
            log.info("guest added household=%s by=%s", hid, actor.id)
        return result

    @router.patch("/api/households/{household_id}/guests/{guest_id}")
    def change_guest(household_id: str, guest_id: str, raw=Body(None), actor=require(NEEDS)):
        hid, gid = parse_uuid(household_id), parse_uuid(guest_id)
        if hid is None or gid is None:
            return _not_found()
        result = run(households.update_guest, actor.id, hid, gid, _body(raw))
        if isinstance(result, dict):
            log.info("guest changed household=%s guest=%s by=%s", hid, gid, actor.id)
        return result

    @router.get("/api/households/{household_id}/history")
    def history(household_id: str, limit: int = 50, offset: int = 0, actor=require(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        return run(households.history, hid, limit, offset)

    return router
