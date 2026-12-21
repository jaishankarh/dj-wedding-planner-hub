"""Invitation endpoints (Spec 3.3). Every route needs Manage Invitations (Household-scoped: Admin
default) and the Household in the caller's reach: one outside it answers `404 not_found` exactly
like a missing id (`require_household`), and every call goes through `Invitations.within(reach)`.

    GET   /api/households/{household_id}/invitations                    every Ceremony: invited?, per Guest
    POST  /api/households/{household_id}/invitations                    {"ceremony_id", "how"?}: 201, or 200 already_invited
    POST  /api/households/{household_id}/invitations/{ceremony_id}/end  end it (409 not_invited)

The Invitations module (`invitations.py`) does the work. Errors: `404 not_found` (a Household
outside reach, removed or Proposed; an unknown Ceremony), `409 {"error": code}`, `422 {"error":
"invalid_request", "fields": {field: code}}`. Log lines carry ids and outcome only (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .households import Conflict, Invalid, NotFound
from .invitations import Invitations
from .route_policy import parse_uuid, require_household

NEEDS = "manage_invitations"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def invitations_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    invitations = Invitations(engine, clock)

    def scoped(request: Request, actor) -> Invitations:
        return invitations.within(request.app.state.access.reach(actor, NEEDS))

    def run(action, *args):
        try:
            return action(*args)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    @router.get("/api/households/{household_id}/invitations")
    def read(request: Request, household_id: str, actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        return run(scoped(request, actor).view, hid) if hid else _not_found()

    @router.post("/api/households/{household_id}/invitations")
    def invite(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(scoped(request, actor).invite, actor.id, hid, _body(raw))
        if isinstance(result, JSONResponse):
            return result
        view, created = result
        logs.event(
            "invitation added", household=hid, ceremony=parse_uuid(_body(raw).get("ceremony_id")),
            outcome="created" if created else "already_invited", by=actor.id,
        )
        return JSONResponse({**view, "already_invited": not created}, status_code=201 if created else 200)

    @router.post("/api/households/{household_id}/invitations/{ceremony_id}/end")
    def end(request: Request, household_id: str, ceremony_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(ceremony_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(scoped(request, actor).end, actor.id, hid, cid, _body(raw or {}))
        if isinstance(result, dict):
            logs.event("invitation ended", household=hid, ceremony=cid, outcome="ended", by=actor.id)
        return result

    return router
