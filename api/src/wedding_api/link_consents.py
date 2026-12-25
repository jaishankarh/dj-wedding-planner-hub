"""Consent at the point of use on the links (Spec 4.1, #210; ADR-023, ADR-024).

    GET    /api/link/consent-wording/{kind}?guest=&lang=   the consent step's wording for that Guest
    GET    /api/link/consents                              Your consents: what was agreed
    POST   /api/link/consents/{consent_id}/withdraw        take an optional one back, 204
    POST   /api/link/guests/{guest_id}/guardian-consent    {given_by_guest_id, version, language?} -> 204
    PUT    /api/link/guests/{guest_id}/health-note         {conditions, note, consent: {wording_version,
                                                           language}} -> 204, no echo
    DELETE /api/link/guests/{guest_id}/health-note         withdraw -> 204 whether or not one existed

All behind the privacy gate. A Household Link reaches every Guest of its Household; a Guest Link its
own Guest and the Household's minors (who have no link of their own; ADR-022's amendment). Anything
else is the same 404 as an unknown link. A link never gets a Health Note's content back. A minor's
Health Note needs guardian consent (`guardian.py`): else `409 {"error": "consent_required",
"kind": "guardian"}`. The guardian is an adult Guest of the Household; on a Guest Link, that link's
own Guest. Logs carry ids, kinds, versions and language codes only, never wording, conditions, notes
or names (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends, Response
from fastapi.responses import JSONResponse

from . import consents, guardian, health_notes, logs, translations
from .consent_wordings import GUARDIAN, HEALTH_NOTE, ID_PROOF, current_version
from .health_notes import HealthNotes
from .households import Households
from .magic_links import LinkNotFound, LinkScope, answer_scope, gated_scope, is_live_on
from .privacy_notice import VIA
from .providers import SealedData
from .route_policy import parse_uuid

STEP_KINDS = (HEALTH_NOTE, ID_PROOF, GUARDIAN)  # the kinds the consent step shows
logs.register_field("via", "enum")


def _values(conn: sa.Connection, kind: str, language: str, guest: dict) -> dict:
    """The parameters of a kind's wording for this Guest. Spec 9.1 names the booking and its viewers."""
    values = {"name": guest["name"]}
    if kind == ID_PROOF:
        for name in ("purpose", "viewers"):
            values[name] = translations.text(conn, f"consent.id_proof.default.{name}", language)
    return values


def _invalid(fields: dict[str, str]) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": fields}, status_code=422)


def _stale(kind: str) -> JSONResponse:
    return JSONResponse({"error": "wording_changed", "version": current_version(kind)}, status_code=409)


def link_consents_router(engine: sa.Engine, sealed_data: SealedData, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)
    notes = HealthNotes(engine, sealed_data, clock)

    def household_of(conn: sa.Connection, scope: LinkScope, lock: bool = False) -> dict:
        """The link's Household with its Guests, or `LinkNotFound` when there is nothing behind it."""
        if households.link_guest_ids(conn, scope.household_id, scope.guest_id, clock(), lock=lock) is None:
            raise LinkNotFound
        household = households.for_link(conn, scope.household_id)
        if household is None:
            raise LinkNotFound
        return household

    def reached(conn: sa.Connection, scope: LinkScope, guest_id: str, lock: bool = False) -> tuple[dict, dict]:
        """(household, guest) for a Guest this link may act for, else `LinkNotFound`."""
        household = household_of(conn, scope, lock)
        wanted = parse_uuid(guest_id)
        guest = next((g for g in household["guests"] if g["id"] == wanted), None)
        if guest is None or not acts_for(scope, guest):
            raise LinkNotFound
        return household, guest

    def acts_for(scope: LinkScope, guest: dict) -> bool:
        return scope.guest_id is None or guest["id"] == scope.guest_id or guest["age_group"] != "adult"

    def visible_to(conn: sa.Connection, scope: LinkScope, lock: bool = False) -> list[uuid.UUID] | None:
        """The Guests whose Consents this link sees: None for a Household Link (all, and the Household's)."""
        household = household_of(conn, scope, lock)
        if scope.guest_id is None:
            return None
        return [g["id"] for g in household["guests"] if acts_for(scope, g)]

    def still_live(conn: sa.Connection, scope: LinkScope, guest_id: str) -> dict:
        """`reached` for a write: holds the Household's row and refuses a link revoked meanwhile."""
        _, guest = reached(conn, scope, guest_id, lock=True)
        if not is_live_on(conn, scope.link_id):
            raise LinkNotFound
        return guest

    @router.get("/api/link/consent-wording/{kind}")
    def wording(kind: str, guest: str = "", lang: str | None = None, scope: LinkScope = Depends(gated_scope)):
        if kind not in STEP_KINDS:
            raise LinkNotFound
        with engine.connect() as conn:
            household, found = reached(conn, scope, guest)
            if kind != GUARDIAN:
                guardian.require_for(conn, found)
            elif found["age_group"] == "adult":
                return _invalid({"guest_id": "not_a_minor"})
            language = lang if lang in translations.LANGUAGES else household["preferred_language"]
            shown = consents.wording(conn, kind, language, _values(conn, kind, language, found))
        return {"kind": kind, "version": shown.version, "language": shown.language, "text": list(shown.summary)}

    @router.post("/api/link/guests/{guest_id}/guardian-consent", status_code=204)
    def agree_for(guest_id: str, raw: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        raw = raw if isinstance(raw, dict) else {}
        version, language = raw.get("version"), raw.get("language")
        via = VIA[scope.kind]
        with engine.begin() as conn:
            household, _ = reached(conn, scope, guest_id, lock=True)
            minor = still_live(conn, scope, guest_id)
            if minor["age_group"] == "adult":
                return _invalid({"guest_id": "not_a_minor"})
            by = parse_uuid(raw.get("given_by_guest_id"))
            giver = next((g for g in household["guests"] if g["id"] == by), None)
            if giver is None or giver["age_group"] != "adult" or scope.guest_id not in (None, by):
                return _invalid({"given_by_guest_id": "invalid_guardian"})
            if type(version) is not int or version != current_version(GUARDIAN):
                return _stale(GUARDIAN)
            if language is None:
                language = household["preferred_language"]
            if language not in translations.LANGUAGES:
                return _invalid({"language": "unknown_language"})
            consent = consents.give(
                conn, GUARDIAN, consents.Subject.guest(minor["id"]), version=version, language=language, via=via,
                now=clock(), guardian=by,
            )
        if consent is not None:
            logs.event(
                "guardian consent given", consent=consent, guest=minor["id"], household=scope.household_id, via=via,
                version=version, language=language,
            )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.put("/api/link/guests/{guest_id}/health-note", status_code=204)
    def add(guest_id: str, raw: Any = Body(None), scope: LinkScope = Depends(answer_scope)):
        with engine.connect() as conn:
            _, guest = reached(conn, scope, guest_id)  # before anything is said about the body
        raw = raw if isinstance(raw, dict) else {}
        consent = raw.get("consent")
        if not isinstance(consent, dict):
            return _invalid({"consent": "consent_required"})
        version, language = consent.get("wording_version"), consent.get("language")
        if type(version) is not int or version != health_notes.WORDING_VERSION:
            return _stale(HEALTH_NOTE)
        if language not in translations.LANGUAGES:
            return _invalid({"consent.language": "unknown_language"})
        via = VIA[scope.kind]
        def consent_of(conn: sa.Connection) -> consents.ConsentGiven:
            """Checked in the write's transaction. A child's: given by the guardian, as which a Guest
            Link's adult acts themself."""
            found = still_live(conn, scope, guest_id)
            guardian.require_for(conn, found)
            by, as_ = found["id"], "self"
            if found["age_group"] != "adult":
                by, as_ = scope.guest_id or consents.current_giver(conn, GUARDIAN, consents.Subject.guest(by)), "guardian"
            return consents.ConsentGiven(by, as_, None, via, HEALTH_NOTE, version, language)

        try:
            notes.store(guest["id"], raw.get("conditions"), raw.get("note"), consent_of, entered_by=None)
        except health_notes.Invalid as exc:
            return _invalid(exc.codes)
        except health_notes.NotFound:
            raise LinkNotFound from None
        logs.event(
            "health note entered", guest=guest["id"], household=scope.household_id, via=via, version=version,
            language=language,
        )
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.delete("/api/link/guests/{guest_id}/health-note", status_code=204)
    def take_back(guest_id: str, scope: LinkScope = Depends(answer_scope)):
        with engine.connect() as conn:
            _, guest = reached(conn, scope, guest_id)
        via = VIA[scope.kind]
        notes.withdraw(
            guest["id"], by=None, via=via, by_guest_id=scope.guest_id,
            check=lambda conn: still_live(conn, scope, guest_id),
        )
        logs.event("health note withdraw asked", guest=guest["id"], household=scope.household_id, via=via)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.get("/api/link/consents")
    def your_consents(scope: LinkScope = Depends(gated_scope)):
        with engine.connect() as conn:
            return {"consents": consents.listed(conn, scope.household_id, visible_to(conn, scope))}

    @router.post("/api/link/consents/{consent_id}/withdraw", status_code=204)
    def withdraw(consent_id: str, scope: LinkScope = Depends(answer_scope)):
        wanted: uuid.UUID | None = parse_uuid(consent_id)
        via = VIA[scope.kind]
        try:
            with engine.begin() as conn:
                visible = visible_to(conn, scope, lock=True)
                if not is_live_on(conn, scope.link_id):
                    raise LinkNotFound
                if not any(c["id"] == str(wanted) for c in consents.listed(conn, scope.household_id, visible)):
                    raise LinkNotFound
                kind = consents.withdraw_listed(
                    conn, wanted, via=via, now=clock(), link_id=scope.link_id, by_guest_id=scope.guest_id,
                )
        except consents.NotWithdrawable:
            return JSONResponse({"error": "not_withdrawable"}, status_code=409, headers={"Cache-Control": "no-store"})
        logs.event("consent withdraw asked", consent=wanted, kind=kind, household=scope.household_id, via=via)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
