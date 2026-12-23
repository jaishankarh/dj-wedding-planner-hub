"""Households endpoints (Spec 2.1, #134, #136, #138). Every route needs `manage_households` and keeps the
Household id in its path, so Spec 2.2's Household reach (#126) is one check on it.

    POST  /api/households                                   create (optional Guests)
    GET   /api/households?q=&side=&language=&unreachable=&over_cap=&not_invited=&limit=&offset=  list and search
    GET   /api/households/{household_id}                    read
    PATCH /api/households/{household_id}                    edit
    POST  /api/households/{household_id}/remove             soft removal (409 already_removed)
    POST  /api/households/{household_id}/contacts           add a Contact (409 already_linked)
    PATCH /api/households/{household_id}/contacts/{contact_id}         correct or change it
    POST  /api/households/{household_id}/contacts/{contact_id}/remove  unlink it here only
    POST  /api/households/{household_id}/guests             pre-list a Guest (409 household_full: the Size Cap, #141)
    PATCH /api/households/{household_id}/guests/{guest_id}  edit a Guest and their details
    POST  /api/households/{household_id}/guests/{guest_id}/remove  soft removal of a Guest
    GET   /api/households/{household_id}/history            Household history, newest first

Household reach (Spec 2.2, #126): `manage_households` is Household-scoped. Each `{household_id}`
route takes `require_household`, so a Household outside the caller's reach answers `404 not_found`
exactly like a missing one, and every call goes through `households.within(reach)`, so the list,
reads and "shared with" lists hold only reachable, accepted Households.

The Households module (`households.py`) does all the work. Errors: `404 not_found` for an id
that isn't there (or a Guest or Contact of another Household), `409 {"error": code}`, `422 {"error": "invalid_request", "fields":
{field: code}}` with no submitted value. Log lines carry ids and outcome only (ADR-021).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from .dispatch_access import status_access
from .households import Conflict, Households, Invalid, NeedsEnterRsvps, NotFound
from .route_policy import FORBIDDEN_BODY, may_enter_rsvps, parse_uuid, refuse, require, require_household

log = logging.getLogger("wedding_api.households")

NEEDS = "manage_households"


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _invalid(exc: Invalid) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def _scoped(request: Request, households: Households, actor) -> Households:
    """The Households module limited to what `actor` reaches for Manage Households (the one access check)."""
    return households.within(request.app.state.access.reach(actor, NEEDS))


def households_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    def run(action, *args, request: Request | None = None, actor=None):
        try:
            return action(*args)
        except NeedsEnterRsvps:  # a birth date, an age or a minor's details without Enter RSVPs: the one fixed 403
            refuse(request, actor, "enter_rsvps")
            return JSONResponse(FORBIDDEN_BODY, status_code=403)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return _invalid(exc)
        except Conflict as exc:
            if exc.code == "over_quota" and actor is not None:  # ids and counts only (ADR-021)
                log.info("quota refused by=%s quota=%s used=%s", actor.id, exc.details["quota"], exc.details["used"])
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    @router.post("/api/households", status_code=201)
    def create(request: Request, raw=Body(None), actor=require(NEEDS)):
        result = run(_scoped(request, households, actor).create, actor.id, _body(raw), may_enter_rsvps(request, actor), request=request, actor=actor)
        if isinstance(result, dict):
            log.info("household created id=%s guests=%d by=%s", result["id"], len(result["guests"]), actor.id)
        return result

    @router.get("/api/households")
    def search(
        request: Request,
        q: str | None = None, side: str | None = None, language: str | None = None,
        unreachable: str | None = None, over_cap: str | None = None, not_invited: str | None = None,
        invitation_status: str | None = None,
        limit: int = 50, offset: int = 0, actor=require(NEEDS),
    ):
        flags = {"true": True, "false": False, None: None}
        if unreachable not in flags:
            return _invalid(Invalid({"unreachable": "invalid_unreachable"}))
        if over_cap not in flags:
            return _invalid(Invalid({"over_cap": "invalid_over_cap"}))
        if not_invited not in flags:
            return _invalid(Invalid({"not_invited": "invalid_not_invited"}))
        status_reach, refused = status_access(request, actor, invitation_status)
        if refused is not None:
            return refused
        return run(lambda: _scoped(request, households, actor).search(
            q, side, language, limit, offset, unreachable=flags[unreachable], over_cap=flags[over_cap], not_invited=flags[not_invited],
            status_reach=status_reach, invitation_status=invitation_status,
        ))

    @router.get("/api/households/{household_id}")
    def read(request: Request, household_id: str, actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        found = _scoped(request, households, actor).get(hid) if hid else None
        return found if found else _not_found()

    @router.patch("/api/households/{household_id}")
    def change(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).update, actor.id, hid, _body(raw))
        if isinstance(result, dict):
            log.info("household changed id=%s by=%s", hid, actor.id)
        return result

    @router.post("/api/households/{household_id}/remove")
    def remove(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).remove, actor.id, hid, _body(raw or {}))
        if isinstance(result, dict):
            log.info("household removed id=%s by=%s", hid, actor.id)
        return result

    @router.post("/api/households/{household_id}/contacts", status_code=201)
    def add_contact(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).add_contact, actor.id, hid, _body(raw))
        if isinstance(result, dict):
            contact = result["contact"]
            log.info(
                "contact added household=%s contact=%s kind=%s shared=%d by=%s",
                hid, contact["id"], contact["kind"], len(contact["shared_with"]), actor.id,
            )
        return result

    @router.patch("/api/households/{household_id}/contacts/{contact_id}")
    def change_contact(request: Request, household_id: str, contact_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(contact_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).update_contact, actor.id, hid, cid, _body(raw))
        if isinstance(result, dict):
            log.info("contact changed household=%s contact=%s by=%s", hid, cid, actor.id)
        return result

    @router.post("/api/households/{household_id}/contacts/{contact_id}/remove")
    def remove_contact(request: Request, household_id: str, contact_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(contact_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).remove_contact, actor.id, hid, cid, _body(raw or {}))
        if isinstance(result, dict):
            log.info("contact removed household=%s contact=%s by=%s", hid, cid, actor.id)
        return result

    @router.post("/api/households/{household_id}/guests", status_code=201)
    def add_guest(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).add_guest, actor.id, hid, _body(raw), may_enter_rsvps(request, actor), request=request, actor=actor)
        if isinstance(result, dict):
            log.info("guest added household=%s by=%s", hid, actor.id)
        return result

    @router.patch("/api/households/{household_id}/guests/{guest_id}")
    def change_guest(request: Request, household_id: str, guest_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, gid = parse_uuid(household_id), parse_uuid(guest_id)
        if hid is None or gid is None:
            return _not_found()
        result = run(
            _scoped(request, households, actor).update_guest, actor.id, hid, gid, _body(raw), may_enter_rsvps(request, actor), request=request, actor=actor
        )
        if isinstance(result, dict):
            log.info("guest changed household=%s guest=%s by=%s", hid, gid, actor.id)
        return result

    @router.post("/api/households/{household_id}/guests/{guest_id}/remove")
    def remove_guest(request: Request, household_id: str, guest_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, gid = parse_uuid(household_id), parse_uuid(guest_id)
        if hid is None or gid is None:
            return _not_found()
        result = run(_scoped(request, households, actor).remove_guest, actor.id, hid, gid, _body(raw or {}))
        if isinstance(result, dict):
            log.info("guest removed household=%s guest=%s by=%s", hid, gid, actor.id)
        return result

    @router.get("/api/households/{household_id}/history")
    def history(request: Request, household_id: str, limit: int = 50, offset: int = 0, actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        return run(_scoped(request, households, actor).history, hid, limit, offset)

    return router
