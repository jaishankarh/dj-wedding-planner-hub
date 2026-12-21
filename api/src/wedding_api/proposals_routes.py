"""Proposals and the Acceptance Queue endpoints (Spec 2.2, #127). The Planning module (`planning.py`) does the work.

    POST  /api/proposals                                  propose a Household (Propose Households)
    GET   /api/proposals/mine                             My proposals, with the "nothing sent yet" notice
    GET   /api/proposals/contact-check?kind=&value=       the live duplicate warning while typing a Contact
    GET   /api/proposals/{household_id}                   my proposal (only what I added while Proposed)
    PATCH /api/proposals/{household_id}                   edit my own Contacts and Guests while Proposed (409 not_proposed)
    POST  /api/proposals/{household_id}/withdraw          withdraw while Proposed
    GET   /api/quota-usage                                Quota usage: my proposers (Admin) or everyone (Super Admin)
    GET   /api/acceptance-queue                           Proposed Households I may accept for, oldest first
    GET   /api/acceptance-queue/{household_id}            details, notes, history, earlier Rejections
    PATCH /api/acceptance-queue/{household_id}            edit before deciding
    POST  /api/acceptance-queue/{household_id}/accept     {"proposer_id": one of its proposers I may accept for}
    POST  /api/acceptance-queue/{household_id}/reject     {"note"?: what the proposers read}

Proposal reach is the one access check (`access.py`): a proposer reaches their own proposals; the
Accept Households holder the Proposed ones with a proposer they may accept for; Accept for Anyone all.
Outside reach is `404 not_found` exactly like a missing id (`require_proposal`). Errors: `422
{"error": "invalid_request", "fields": {...}}` with no submitted value; `409 {"error": code}`
(`not_proposed`, `household_full`, `already_proposed`, `split_first`). Log lines carry ids only (ADR-021): never a note or a Contact.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .households import Conflict, Invalid, NeedsEnterRsvps, NotFound
from .planning import Planning
from .route_policy import FORBIDDEN_BODY, parse_uuid, refuse, require, require_any, require_proposal


def _not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def _body(raw) -> dict:
    return raw if isinstance(raw, dict) else {"__not_an_object__": True}


def proposals_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    planning = Planning(engine, clock)

    def run(action, request: Request, actor, *args, **kwargs):
        try:
            return action(*args, **kwargs)
        except NeedsEnterRsvps:  # a birth date or an age without Enter RSVPs: the one fixed 403
            refuse(request, actor, "enter_rsvps")
            return JSONResponse(FORBIDDEN_BODY, status_code=403)
        except NotFound:
            return _not_found()
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            if exc.code == "over_quota":  # ids and counts only (ADR-021)
                logs.event("quota refused", by=actor.id, quota=exc.details["quota"], used=exc.details["used"])
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    def may_enter(request: Request, actor) -> bool:
        return request.app.state.access.may(actor, "enter_rsvps")

    def reach(request: Request, actor):
        return request.app.state.access.accept_reach(actor)

    # --- the proposer's side ---------------------------------------------------------------

    @router.post("/api/proposals", status_code=201)
    def propose(request: Request, raw=Body(None), actor=require("propose_households")):
        done = run(planning.propose_detailed, request, actor, actor.id, _body(raw), may_enter(request, actor))
        if isinstance(done, JSONResponse):
            return done
        made, merged = done
        logs.event("household merged" if merged else "household proposed", household=made, by=actor.id)
        return JSONResponse(planning.view_own(actor.id, made), status_code=201)

    @router.get("/api/proposals/mine")
    def my_proposals(actor=require("propose_households")):
        return planning.mine(actor.id)

    @router.get("/api/proposals/contact-check")
    def contact_check(request: Request, kind: str = "", value: str = "", actor=require("propose_households")):
        found = run(planning.contact_check, request, actor, kind, value)
        return found if isinstance(found, JSONResponse) else {"matches": found}

    @router.get("/api/proposals/{household_id}")
    def my_proposal(household_id: str, actor=require_proposal("own")):
        hid = parse_uuid(household_id)
        return run(planning.view_own, None, actor, actor.id, hid) if hid else _not_found()

    @router.patch("/api/proposals/{household_id}")
    def edit_mine(request: Request, household_id: str, raw=Body(None), actor=require_proposal("own")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        done = run(planning.edit, request, actor, actor.id, hid, _body(raw), may_enter(request, actor))
        if isinstance(done, JSONResponse):
            return done
        logs.event("proposal edited", household=hid, by=actor.id)
        return planning.view_own(actor.id, hid)

    @router.post("/api/proposals/{household_id}/withdraw")
    def withdraw(request: Request, household_id: str, actor=require_proposal("own")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        done = run(planning.withdraw, request, actor, actor.id, hid)
        if isinstance(done, JSONResponse):
            return done
        logs.event("proposal withdrawn", household=hid, by=actor.id)
        return planning.view_own(actor.id, hid)

    @router.get("/api/quota-usage")
    def quota_usage(request: Request, actor=require("accept_households")):
        # Admins: themselves and the Inviters reporting to them now. Accept for Anyone (the Super Admin): everyone.
        return planning.quota_usage(actor, request.app.state.access.may(actor, "accept_for_anyone"))

    # --- the acceptor's side ---------------------------------------------------------------

    @router.get("/api/acceptance-queue")
    def queue(request: Request, actor=require_any("accept_households", "accept_for_anyone")):
        return planning.queue(reach(request, actor))

    @router.get("/api/acceptance-queue/{household_id}")
    def detail(request: Request, household_id: str, actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        return run(planning.detail, request, actor, reach(request, actor), hid) if hid else _not_found()

    @router.patch("/api/acceptance-queue/{household_id}")
    def edit_before_deciding(request: Request, household_id: str, raw=Body(None), actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        scope = reach(request, actor)
        done = run(planning.edit, request, actor, actor.id, hid, _body(raw), may_enter(request, actor), scope)
        if isinstance(done, JSONResponse):
            return done
        logs.event("proposal edited", household=hid, by=actor.id)
        return planning.detail(scope, hid)

    @router.post("/api/acceptance-queue/{household_id}/accept")
    def accept(request: Request, household_id: str, raw=Body(None), actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        body = _body(raw)
        done = run(planning.accept, request, actor, actor.id, hid, body, reach(request, actor))
        if isinstance(done, JSONResponse):
            return done
        logs.event("household accepted", household=hid, by=actor.id, person=parse_uuid(body.get("proposer_id")))
        return {"id": str(hid), "status": "accepted"}

    @router.post("/api/acceptance-queue/{household_id}/reject")
    def reject(request: Request, household_id: str, raw=Body(None), actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        done = run(planning.reject, request, actor, actor.id, hid, _body(raw or {}), reach(request, actor))
        if isinstance(done, JSONResponse):
            return done
        logs.event("household rejected", household=hid, by=actor.id)
        return {"id": str(hid), "status": "rejected"}

    @router.post("/api/acceptance-queue/{household_id}/split", status_code=201)
    def split(request: Request, household_id: str, raw=Body(None), actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        scope = reach(request, actor)
        new = run(planning.split, request, actor, actor.id, hid, _body(raw), scope)
        if isinstance(new, JSONResponse):
            return new
        logs.event("household split", household=hid, new_household=new, by=actor.id)
        return {"id": str(new), "split_from": str(hid), "status": "proposed"}

    @router.post("/api/acceptance-queue/{household_id}/join")
    def join(request: Request, household_id: str, raw=Body(None), actor=require_proposal("accept")):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        joined = run(planning.join, request, actor, actor.id, hid, _body(raw), reach(request, actor))
        if isinstance(joined, JSONResponse):
            return joined
        logs.event("household joined", household=hid, joined_to=joined, by=actor.id)
        return {"id": str(hid), "status": "joined", "joined_to": str(joined)}

    return router
