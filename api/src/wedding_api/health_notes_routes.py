"""Health Note endpoints (Spec 2.4: #150 entering, #153 showing, #156 withdrawing; ADR-023).

    GET    /api/health-notes/consent-wording   Enter RSVPs: the current wording and its version
    PUT    /api/guests/{guest_id}/health-note  Enter RSVPs + Household in reach: Consent and note, 204, no echo
    DELETE /api/guests/{guest_id}/health-note  the same: withdraw; 204 whether or not there was one
    GET    /api/guests/{guest_id}/health-note  View Health Notes + in reach: the note, or 404; logs a view
    GET    /api/health-notes                   View Health Notes: every note in reach; logs a view each
    GET    /api/health-notes/views             the Super Admin (Manage Permissions): the view log, ?viewer=&guest=

"In reach" is the person's Household reach (`access.household_reach`): every accepted Household with
Reach every Household, else their Circle, so neither Permission widens what an Inviter sees. A Guest
outside it answers exactly like a Guest that isn't there (`404 not_found`). The Health Notes module
does the reading and writing; this layer checks access and the Consent rules and logs ids only:
never conditions, notes, names or wording (ADR-021, ADR-023).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request, Response
from fastapi.responses import JSONResponse

from . import health_notes, logs
from .health_notes import ConsentGiven, HealthNotes, consent_wording
from .households import Households
from .providers import SealedData
from .route_policy import NOT_FOUND_BODY, parse_uuid, require

ENTER = "enter_rsvps"
VIEW = "view_health_notes"
LOG_READER = "manage_permissions"  # only the Super Admin holds it


class Refused(Exception):
    def __init__(self, fields: dict[str, str]):
        super().__init__("refused")
        self.fields = fields


def _invalid(fields: dict[str, str]) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": fields}, status_code=422)


def _not_found() -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404)


def _consent(raw, guest: dict, household: dict, relayer: uuid.UUID) -> ConsentGiven:
    """The Consent in the request, checked against the rules (ADR-023, ADR-024): the current wording;
    an adult consents for themself; a minor's guardian is an adult of the same Household."""
    if not isinstance(raw, dict):
        raise Refused({"consent": "consent_required"})
    version = raw.get("wording_version")
    if type(version) is not int or version != health_notes.WORDING_VERSION:
        raise Refused({"consent.wording_version": "stale_wording"})
    given_as = raw.get("as")
    if given_as not in ("self", "guardian"):
        raise Refused({"consent.as": "invalid_as"})
    by_id = parse_uuid(raw.get("given_by_guest_id"))
    members = {g["id"]: g for g in household["guests"]}
    minor = guest["age_group"] != "adult"
    if given_as == "self":
        if minor:
            raise Refused({"consent.as": "minor_needs_guardian"})
        if by_id is None or str(by_id) != guest["id"]:
            raise Refused({"consent.given_by_guest_id": "self_must_be_the_guest"})
    else:
        if not minor:
            raise Refused({"consent.as": "adult_consents_for_themself"})
        giver = members.get(str(by_id)) if by_id else None
        if giver is None or giver["age_group"] != "adult":
            raise Refused({"consent.given_by_guest_id": "invalid_guardian"})
    return ConsentGiven(
        given_by_guest_id=by_id, given_as=given_as, relayed_by=relayer, given_via="staff_on_behalf",
        wording_key=health_notes.WORDING_KEY, wording_version=version,
    )


def health_notes_router(engine: sa.Engine, sealed_data: SealedData, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    notes = HealthNotes(engine, sealed_data, clock)
    households = Households(engine, clock)

    def in_reach(request: Request, actor, guest_id: str):
        """(guest, household) for a live Guest whose Household the person reaches, else None."""
        gid = parse_uuid(guest_id)
        if gid is None:
            return None
        reach = request.app.state.access.household_reach(actor)
        household = households.within(reach).guest_household(gid)
        if household is None:
            route = request.scope.get("route")
            logs.event("guest refused", level="warning", user=actor.id, route=getattr(route, "path", "unmatched"), guest=gid)
            return None
        guest = next(g for g in household["guests"] if g["id"] == str(gid))
        return guest, household

    @router.get("/api/health-notes/consent-wording")
    def wording(actor=require(ENTER)):
        return consent_wording()

    @router.put("/api/guests/{guest_id}/health-note", status_code=204)
    def enter(request: Request, guest_id: str, raw=Body(None), actor=require(ENTER)):
        found = in_reach(request, actor, guest_id)
        if found is None:
            return _not_found()
        guest, household = found
        raw = raw if isinstance(raw, dict) else {}
        try:
            consent = _consent(raw.get("consent"), guest, household, actor.id)
            notes.store(uuid.UUID(guest["id"]), raw.get("conditions"), raw.get("note"), consent, entered_by=actor.id)
        except Refused as exc:
            return _invalid(exc.fields)
        except health_notes.Invalid as exc:
            return _invalid(exc.codes)
        except health_notes.NotFound:
            return _not_found()
        logs.event("health note entered", guest=guest["id"], by=actor.id)
        return Response(status_code=204)

    @router.delete("/api/guests/{guest_id}/health-note", status_code=204)
    def withdraw(request: Request, guest_id: str, actor=require(ENTER)):
        found = in_reach(request, actor, guest_id)
        if found is None:
            return _not_found()
        notes.withdraw(uuid.UUID(found[0]["id"]), by=actor.id)
        logs.event("health note withdraw asked", guest=found[0]["id"], by=actor.id)  # the same whether or not one existed
        return Response(status_code=204)

    @router.get("/api/guests/{guest_id}/health-note")
    def show(request: Request, guest_id: str, actor=require(VIEW)):
        found = in_reach(request, actor, guest_id)
        if found is None:
            return _not_found()
        shown = notes.open_note(uuid.UUID(found[0]["id"]), viewer_id=actor.id, via="guest_page")
        if shown is None:
            return _not_found()
        logs.event("health note shown", guest=found[0]["id"], by=actor.id)
        return shown

    @router.get("/api/health-notes")
    def listing(request: Request, actor=require(VIEW)):
        listed = notes.list_notes(request.app.state.access.household_reach(actor), viewer_id=actor.id)
        logs.event("health notes listed", count=len(listed), by=actor.id)
        return {"notes": listed}

    @router.get("/api/health-notes/views")
    def view_log(viewer: str | None = None, guest: str | None = None, actor=require(LOG_READER)):
        viewer_id, guest_id = parse_uuid(viewer), parse_uuid(guest)
        fields = {}
        if viewer is not None and viewer_id is None:
            fields["viewer"] = "invalid_viewer"
        if guest is not None and guest_id is None:
            fields["guest"] = "invalid_guest"
        if fields:
            return _invalid(fields)
        return {"views": notes.views(viewer=viewer_id, guest=guest_id)}

    return router
