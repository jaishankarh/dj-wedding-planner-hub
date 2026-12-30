"""The Privacy Notice on every link (Spec 4.1, #207; ADR-024).

    GET  /api/link/privacy-notice?lang=kn     (Magic Link, pre-acceptance)
    {"version", "language", "accepted", "update", "change", "summary": [text],
     "more": [{"title", "text": [text]}], "contact": email or null}

    POST /api/link/privacy-notice/accept      (Magic Link, pre-acceptance)
    {"version", "language"} -> 204; 409 {"error": "wording_changed", "version"} for a stale version

`PrivacyGate` is what `magic_links.gated_scope` asks before any other Magic Link route runs: a
Household Link needs the Household's current Consent, a Guest Link that Guest's own.

The notice is in `?lang=`, else the Household's Preferred Language. Its words are versioned
(`consent_wordings.py`); the families' names (the Super Admin's setting) and contact address are filled in here. Logs carry
ids, the link kind, the version and the language only, never wording text (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends, Response
from fastapi.responses import JSONResponse

from . import consents, logs, translations
from .consent_wordings import PRIVACY_NOTICE, current_version
from .consents import Subject
from .households import Households
from .magic_links import GUEST, LinkNotFound, LinkScope, is_live_on, link_scope
from .planning_settings import families_names
from .public_contact import contact_address
from .settings import Settings

logs.register_field("consent", "id")
logs.register_field("version", "count")

VIA = {"household": "household_link", GUEST: "guest_link"}


class PrivacyGate:
    """The version the scope still has to accept, or None when it has accepted the current one."""

    def __init__(self, engine: sa.Engine):
        self._engine = engine

    def __call__(self, scope: LinkScope) -> int | None:
        with self._engine.connect() as conn:
            if consents.has_current(conn, PRIVACY_NOTICE, Subject.of_link(scope)):
                return None
        return current_version(PRIVACY_NOTICE)


def values(conn: sa.Connection, language: str, contact: str | None) -> dict:
    """The notice's parameters. The families' names are the Super Admin's setting, shown as typed in
    every language; until set, the translated default."""
    return {
        "families": families_names(conn) or translations.text(conn, "consent.families.default", language),
        "contact": contact or translations.text(conn, "consent.contact.default", language),
    }


def privacy_notice_router(engine: sa.Engine, clock: Callable[[], datetime], settings: Settings) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)
    contact = contact_address(settings)

    def reachable(conn: sa.Connection, scope: LinkScope, lock: bool = False) -> None:
        """A link with nothing behind it (Household removed or not accepted, Guest gone or now a
        minor) answers like an unknown one."""
        if households.link_guest_ids(conn, scope.household_id, scope.guest_id, clock(), lock=lock) is None:
            raise LinkNotFound

    @router.get("/api/link/privacy-notice")
    def the_notice(lang: str | None = None, scope: LinkScope = Depends(link_scope)):
        with engine.connect() as conn:
            reachable(conn, scope)
            household = households.for_link(conn, scope.household_id)
            if household is None:
                raise LinkNotFound
            language = lang if lang in translations.LANGUAGES else household["preferred_language"]
            shown = consents.wording(conn, PRIVACY_NOTICE, language, values(conn, language, contact))
            subject = Subject.of_link(scope)
            accepted = consents.has_current(conn, PRIVACY_NOTICE, subject)
            update = not accepted and consents.has_earlier(conn, PRIVACY_NOTICE, subject)
        return {
            "version": shown.version,
            "language": shown.language,
            "accepted": accepted,
            "update": update,
            "change": shown.change if update else None,
            "summary": list(shown.summary),
            "more": [{"title": title, "text": list(text)} for title, text in shown.more],
            "contact": contact,
        }

    @router.post("/api/link/privacy-notice/accept", status_code=204)
    def accept(body: Any = Body(None), scope: LinkScope = Depends(link_scope)):
        if not isinstance(body, dict) or set(body) != {"version", "language"} or type(body["version"]) is not int:
            return JSONResponse({"error": "invalid_body"}, status_code=422)
        language = body["language"]
        if language not in translations.LANGUAGES:
            return JSONResponse({"error": "unknown_language"}, status_code=422)
        try:
            with engine.begin() as conn:
                reachable(conn, scope, lock=True)  # the Household's row serialises two taps
                if not is_live_on(conn, scope.link_id):
                    raise LinkNotFound
                given = consents.give(
                    conn, PRIVACY_NOTICE, Subject.of_link(scope), version=body["version"], language=language,
                    via=VIA[scope.kind], now=clock(),
                )
        except consents.StaleWording:
            return JSONResponse({"error": "wording_changed", "version": current_version(PRIVACY_NOTICE)}, status_code=409)
        if given is not None:
            guest = {} if scope.guest_id is None else {"guest": scope.guest_id}
            logs.event(
                "privacy notice accepted", household=scope.household_id, consent=given, kind=scope.kind,
                version=body["version"], language=language, **guest,
            )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
