"""My Circle and Contact correction endpoints (Spec 2.2, #130). Every route needs Fix Contacts
(Household-scoped: Inviter default) and the Household in the caller's reach; one outside it answers
`404 not_found` exactly like a missing id (`require_household`), and the list joins the same reach.

    GET   /api/circle                                        My Circle: Households in reach with their reasons
    GET   /api/circle/{household_id}                         the Circle Household view
    POST  /api/circle/{household_id}/contacts                add a Contact
    PATCH /api/circle/{household_id}/contacts/{contact_id}   fix it
    POST  /api/circle/{household_id}/contacts/{contact_id}/remove   remove it from this Household
    GET   /api/households/{household_id}/contact-corrections  the correction record (Manage Households)

Contact rules, errors (`409`, `422` per field) are Spec 2.1's. Log lines carry ids and the kind of
change only: never a Contact value or a name (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .circle import Circle
from .dispatch_access import status_access
from .households import Conflict, Invalid, NotFound
from .route_policy import parse_uuid, require, require_household

NEEDS = "fix_contacts"
RECORD_NEEDS = "manage_households"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def circle_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    circle = Circle(engine, clock)

    def reach(request: Request, actor, permission: str = NEEDS):
        return request.app.state.access.reach(actor, permission)

    def run(action, *args):
        try:
            return action(*args)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    @router.get("/api/circle")
    def mine(request: Request, limit: int = 100, offset: int = 0, invitation_status: str | None = None, actor=require(NEEDS)):
        status_reach, refused = status_access(request, actor, invitation_status)
        if refused is not None:
            return refused
        return circle.list(reach(request, actor), limit, offset, status_reach, invitation_status)

    @router.get("/api/circle/{household_id}")
    def view(request: Request, household_id: str, actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        found = circle.view(reach(request, actor), hid) if hid else None
        return found if found else _not_found()

    @router.post("/api/circle/{household_id}/contacts", status_code=201)
    def add_contact(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(circle.add_contact, reach(request, actor), actor.id, hid, _body(raw))
        if isinstance(result, dict):
            logs.event("contact corrected", household=hid, id=parse_uuid(result["contact"]["id"]), outcome="added", by=actor.id)
        return result

    @router.patch("/api/circle/{household_id}/contacts/{contact_id}")
    def fix_contact(request: Request, household_id: str, contact_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(contact_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(circle.update_contact, reach(request, actor), actor.id, hid, cid, _body(raw))
        if isinstance(result, dict):
            logs.event("contact corrected", household=hid, id=cid, outcome="fixed", by=actor.id)
        return result

    @router.post("/api/circle/{household_id}/contacts/{contact_id}/remove")
    def remove_contact(request: Request, household_id: str, contact_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(contact_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(circle.remove_contact, reach(request, actor), actor.id, hid, cid, _body(raw or {}))
        if isinstance(result, dict):
            logs.event("contact corrected", household=hid, id=cid, outcome="removed", by=actor.id)
        return result

    @router.get("/api/households/{household_id}/contact-corrections")
    def corrections(request: Request, household_id: str, limit: int = 50, offset: int = 0, actor=require_household(RECORD_NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        return run(circle.corrections, reach(request, actor, RECORD_NEEDS), hid, limit, offset)

    return router
