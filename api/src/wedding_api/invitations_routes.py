"""Invitation endpoints (Spec 3.3). Every write needs Manage Invitations (Household-scoped: Admin
default); the read also opens to Send to Circle (Household-scoped: Inviter default, #175), so an
Inviter sees their Circle's Invitations read-only. The Household must be in the caller's reach: one
outside it answers `404 not_found` exactly like a missing id (`require_household`), and every call
goes through `Invitations.within(reach)`.

    GET   /api/households/{household_id}/invitations                    every Ceremony: invited?, per Guest
    POST  /api/households/{household_id}/invitations                    {"ceremony_id", "how"?}: 201, or 200 already_invited
    POST  /api/households/{household_id}/invitations/{ceremony_id}/end  end it and its Exclusions (409 not_invited)
    POST  /api/households/{household_id}/invitations/{ceremony_id}/exclusions   {"guest_id"}: 201, or 200 already_excluded
          (409 not_invited, all_excluded)
    POST  /api/households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end   (409 not_excluded)
    POST  /api/households/{household_id}/guests/{guest_id}/invitation-review   {"ceremony_id"}: clears "added after
          the Invitation" (409 not_flagged)
    POST  /api/households/{household_id}/guests/{guest_id}/individual-invitations   {"ceremony_id"}: 201, or 200
          already_individually_invited (409 already_invited, excluded)
    POST  /api/households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end  (409 not_invited)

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
READ_TOO = "send_to_circle"  # Inviters: their Circle's Invitations, read-only (#175)


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def invitations_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    invitations = Invitations(engine, clock)

    def scoped(request: Request, actor, *permissions: str) -> Invitations:
        """The module within the caller's reach for the first of these Permissions they hold."""
        access = request.app.state.access
        held = next((p for p in permissions or (NEEDS,) if access.may(actor, p)), NEEDS)
        return invitations.within(access.reach(actor, held))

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
    def read(request: Request, household_id: str, actor=require_household(NEEDS, READ_TOO)):
        hid = parse_uuid(household_id)
        return run(scoped(request, actor, NEEDS, READ_TOO).view, hid) if hid else _not_found()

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

    @router.post("/api/households/{household_id}/invitations/{ceremony_id}/exclusions")
    def exclude(request: Request, household_id: str, ceremony_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid = parse_uuid(household_id), parse_uuid(ceremony_id)
        if hid is None or cid is None:
            return _not_found()
        result = run(scoped(request, actor).exclude, actor.id, hid, cid, _body(raw))
        if isinstance(result, JSONResponse):
            return result
        view, created = result
        logs.event(
            "exclusion added", household=hid, ceremony=cid, id=parse_uuid(_body(raw).get("guest_id")),
            outcome="created" if created else "already_excluded", by=actor.id,
        )
        return JSONResponse({**view, "already_excluded": not created}, status_code=201 if created else 200)

    @router.post("/api/households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end")
    def end_exclusion(request: Request, household_id: str, ceremony_id: str, guest_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, cid, gid = parse_uuid(household_id), parse_uuid(ceremony_id), parse_uuid(guest_id)
        if hid is None or cid is None or gid is None:
            return _not_found()
        result = run(scoped(request, actor).end_exclusion, actor.id, hid, cid, gid, _body(raw or {}))
        if isinstance(result, dict):
            logs.event("exclusion ended", household=hid, ceremony=cid, id=gid, outcome="ended", by=actor.id)
        return result

    @router.post("/api/households/{household_id}/guests/{guest_id}/invitation-review")
    def review(request: Request, household_id: str, guest_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, gid = parse_uuid(household_id), parse_uuid(guest_id)
        if hid is None or gid is None:
            return _not_found()
        result = run(scoped(request, actor).review, actor.id, hid, gid, _body(raw))
        if isinstance(result, dict):
            logs.event("invitation reviewed", household=hid, ceremony=parse_uuid(_body(raw).get("ceremony_id")), id=gid, outcome="reviewed", by=actor.id)
        return result

    @router.post("/api/households/{household_id}/guests/{guest_id}/individual-invitations")
    def invite_guest(request: Request, household_id: str, guest_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, gid = parse_uuid(household_id), parse_uuid(guest_id)
        if hid is None or gid is None:
            return _not_found()
        result = run(scoped(request, actor).invite_guest, actor.id, hid, gid, _body(raw))
        if isinstance(result, JSONResponse):
            return result
        view, created = result
        logs.event(
            "individual invitation added", household=hid, ceremony=parse_uuid(_body(raw).get("ceremony_id")), id=gid,
            outcome="created" if created else "already_individually_invited", by=actor.id,
        )
        return JSONResponse({**view, "already_individually_invited": not created}, status_code=201 if created else 200)

    @router.post("/api/households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end")
    def end_guest(request: Request, household_id: str, guest_id: str, ceremony_id: str, raw=Body(None), actor=require_household(NEEDS)):
        hid, gid, cid = parse_uuid(household_id), parse_uuid(guest_id), parse_uuid(ceremony_id)
        if hid is None or gid is None or cid is None:
            return _not_found()
        result = run(scoped(request, actor).end_guest, actor.id, hid, gid, cid, _body(raw or {}))
        if isinstance(result, dict):
            logs.event("individual invitation ended", household=hid, ceremony=cid, id=gid, outcome="ended", by=actor.id)
        return result

    return router
