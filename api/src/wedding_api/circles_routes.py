"""Admins manage Circles and Proposers (Spec 2.2, #131). Every route needs Manage Circles (Admin default;
the Super Admin holds every Permission): not Household-scoped, because an Admin may put any accepted
Household in any Inviter's Circle. Inviters and Coordinators get the fixed `403`, nobody signed in `401`.

    GET  /api/circles                                      who has a Circle or can take a Proposer, with Quota use
    GET  /api/circles/{person_id}                          one person's Circle: each Household with its reasons
    POST /api/circles/{person_id}/households               {household_id}  add an accepted Household (201)
    POST /api/circles/{person_id}/households/{household_id}/remove      end an entry
    POST /api/circles/{person_id}/own                      {household_id}  mark the Own Household (replaces the old one)
    POST /api/circles/households/{household_id}/proposer           {proposer_id}   change the Proposer (409 over_quota)

Only accepted Households (a Proposed one answers `404`). Errors: `422 {"error": "invalid_request",
"fields": {...}}`; `409` `already_in_circle`, `already_own`, `not_an_entry`, `already_proposer`,
`person_inactive`, `over_quota`. Everything applies on the Inviter's next request. Log lines carry ids
only (ADR-021).
"""

from __future__ import annotations

import types
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .circles import Circles
from .households import Conflict, Invalid, NotFound
from .route_policy import parse_uuid, require

NEEDS = "manage_circles"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def circles_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    circles = Circles(engine, clock)

    def may_propose(request: Request):
        access = request.app.state.access
        return lambda person_id: access.may(types.SimpleNamespace(id=person_id), "propose_households")

    def run(action, actor, *args):
        try:
            return action(*args)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            if exc.code == "over_quota":
                logs.event("quota refused", by=actor.id, quota=exc.details["quota"], used=exc.details["used"])
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    @router.get("/api/circles")
    def people(request: Request, actor=require(NEEDS)):
        return circles.people(may_propose(request))

    @router.get("/api/circles/{person_id}")
    def view(person_id: str, actor=require(NEEDS)):
        pid = parse_uuid(person_id)
        return run(circles.view, actor, pid) if pid else _not_found()

    @router.post("/api/circles/{person_id}/households", status_code=201)
    def add(person_id: str, raw=Body(None), actor=require(NEEDS)):
        pid = parse_uuid(person_id)
        result = run(circles.add, actor, actor.id, pid, _body(raw)) if pid else _not_found()
        if isinstance(result, dict):
            logs.event("circle entry added", person=pid, household=parse_uuid(_body(raw)["household_id"]), by=actor.id)
            return JSONResponse(result, status_code=201)
        return result

    @router.post("/api/circles/{person_id}/own")
    def own(person_id: str, raw=Body(None), actor=require(NEEDS)):
        pid = parse_uuid(person_id)
        result = run(circles.mark_own, actor, actor.id, pid, _body(raw)) if pid else _not_found()
        if isinstance(result, dict):
            logs.event("own household marked", person=pid, household=parse_uuid(_body(raw)["household_id"]), by=actor.id)
        return result

    @router.post("/api/circles/{person_id}/households/{household_id}/remove")
    def remove(person_id: str, household_id: str, actor=require(NEEDS)):
        pid, hid = parse_uuid(person_id), parse_uuid(household_id)
        result = run(circles.remove, actor, actor.id, pid, hid) if pid and hid else _not_found()
        if isinstance(result, dict):
            logs.event("circle entry removed", person=pid, household=hid, by=actor.id)
        return result

    @router.post("/api/circles/households/{household_id}/proposer")
    def change_proposer(request: Request, household_id: str, raw=Body(None), actor=require(NEEDS)):
        hid = parse_uuid(household_id)
        result = run(circles.change_proposer, actor, actor.id, hid, _body(raw), may_propose(request)) if hid else _not_found()
        if isinstance(result, dict):
            logs.event("proposer changed", household=hid, to=parse_uuid(result["proposer"]["id"]), by=actor.id)
        return result

    return router
