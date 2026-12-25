"""The Invitation Message settings over HTTP (Spec 4.4, #219), over `invitation_wording.py`. Every
route is for Manage Invitations (Household-scoped: Admin default).

    GET /api/invitation-message                                      the wording and Households to preview
    PUT /api/invitation-message  {wording: {subject, greeting, intro, link, signoff}}   a new version
    GET /api/households/{household_id}/invitation-message/preview?language=

The preview holds `{household_link}` in place of the Household Link: it never makes one. It has the
same card lines as a real send.
Refusals: 401; the fixed 403; `404 not_found` outside reach; `409 no_invitations`; `422` with a code
per field, never the submitted text. Log lines carry the version and ids only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import invitation_wording, logs, translations
from .dispatch import LANGUAGES
from .households import Households
from .invitation_message import compose_message, invitation_cards, invited_ceremony_ids
from .route_policy import NOT_FOUND_BODY, parse_uuid, require, require_household

NEEDS = "manage_invitations"

logs.register_field("message_version", "release")  # a short hex hash


def _invalid(fields: dict) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": fields}, status_code=422)


def invitation_wording_router(engine: sa.Engine, clock: Callable[[], datetime], storage) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    def overview(request: Request, actor) -> dict:
        with engine.connect() as conn:
            return {
                "version": invitation_wording.version(conn),
                "fields": invitation_wording.fields(conn),
                "households": invitation_wording.preview_households(conn, request.app.state.access.reach(actor, NEEDS)),
            }

    @router.get("/api/invitation-message")
    def read(request: Request, actor=require(NEEDS)):
        return overview(request, actor)

    @router.put("/api/invitation-message")
    def write(request: Request, raw=Body(None), actor=require(NEEDS)):
        if not isinstance(raw, dict) or set(raw) != {"wording"}:
            return _invalid({"body": "invalid_body"})
        try:
            with engine.begin() as conn:
                before = invitation_wording.version(conn)
                version, keys = invitation_wording.save(conn, raw["wording"], by=actor.id, at=clock())
        except invitation_wording.Invalid as exc:
            return _invalid(exc.fields)
        if version != before:
            logs.event("invitation wording saved", message_version=version, by=actor.id)
        for key in keys:
            try:
                translations.translate_owner_text(engine, request.app.state.providers.translation, key)
            except Exception as exc:  # the save stands; the next deploy or a retry translates it
                logs.event("owner text translation failed", level="warning", error_type=type(exc).__name__)
        return overview(request, actor)

    @router.get("/api/households/{household_id}/invitation-message/preview")
    def preview(request: Request, household_id: str, language: str | None = None, actor=require_household(NEEDS)):
        hid = parse_uuid(household_id)
        found = households.within(request.app.state.access.reach(actor, NEEDS)).get(hid) if hid else None
        if found is None or found["removed"]:
            return JSONResponse(NOT_FOUND_BODY, status_code=404)
        language = language or found["preferred_language"]
        if language not in LANGUAGES:
            return _invalid({"language": "invalid_language"})
        with engine.connect() as conn:
            if not invited_ceremony_ids(conn, hid):
                return JSONResponse({"error": "no_invitations"}, status_code=409)
            found_cards = invitation_cards(conn, hid, language, lambda key: storage.public_address("public", key))
            message = compose_message(conn, hid, language, actor.name, cards=found_cards.cards)
            keys = invitation_wording.keys(conn)
            stale = invitation_wording.stale_corrections(conn, language, keys)
        logs.event("invitation previewed", household=hid, message_version=message.message_version, by=actor.id)
        return {
            "language": message.language,
            "preferred_language": found["preferred_language"],
            "subject": message.subject,
            "text": message.text,
            "message_version": message.message_version,
            "fields": [{"name": n, "key": k, "english_changed": n in stale} for n, k in keys.items()],
        }

    return router
