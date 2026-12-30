"""Deletion Requests (Spec 4.1, #212; ADR-024): "Delete our details" reaches the Super Admin.

    POST   /api/link/deletion-request   (Magic Link, Household Link only)  201 {"deletion_requested_at"}
    DELETE /api/link/deletion-request   (Magic Link, Household Link only)  204, also when nothing is open
    GET    /api/link                    gains "deletion_requested_at" on a Household Link while one is open

    GET  /api/deletion-requests                       every request, open ones first
    GET  /api/deletion-requests/households?q=         Households by name, to log one for
    POST /api/deletion-requests                       {"household_id", "via"}: one that came another way
    POST /api/deletion-requests/{id}/close            {"note"}: end it without erasing

The staff routes need Handle Deletion Requests, which nobody can be granted: only the Super Admin.
A request never erases anything by itself; carrying it out is Erasure (#213).

A request made on a link emails the Super Admin through the Email Queue, at once, naming nobody.
Logs carry ids and `via` only, never a name or a note (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends, Response
from fastapi.responses import JSONResponse

from . import logs
from .households import Households
from .magic_links import DEV_APP_ORIGIN, GUEST, LinkNotFound, LinkScope, answer_scope, is_live_on
from .permissions import SUPER_ADMIN
from .route_policy import NOT_FOUND_BODY, parse_uuid, require
from .sending_account import MessageRef, PlainMessage, RenderContext, SendingAccount, register_renderer

PERMISSION = "handle_deletion_requests"
EMAIL_KIND = "deletion_request"
LOGGED_VIA = ("phone", "family_mailbox", "in_person")  # how one reaches the Super Admin outside the app
NOTE_LIMIT = 500
SEARCH_LIMIT = 20

logs.register_field("deletion_request", "id")
logs.register_field("asked_via", "enum")


def open_requested_at(conn: sa.Connection, household_id: uuid.UUID) -> datetime | None:
    """When the Household's open request was made, or None: what its Household Link shows."""
    return conn.execute(
        sa.text("SELECT requested_at FROM deletion_requests WHERE household_id = :h AND status = 'requested'"),
        {"h": household_id},
    ).scalar()


def create(conn: sa.Connection, household_id: uuid.UUID, via: str, by: uuid.UUID | None, now: datetime,
           request_id: uuid.UUID | None = None) -> uuid.UUID | None:
    """A new open request, or None if the Household already has one. The caller holds its row's lock."""
    if open_requested_at(conn, household_id) is not None:
        return None
    request_id = request_id or uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO deletion_requests (id, household_id, via, requested_by, requested_at)"
            " VALUES (:id, :h, :via, :by, :now)"
        ),
        {"id": request_id, "h": household_id, "via": via, "by": by, "now": now},
    )
    return request_id


# --- The email to the Super Admin ----------------------------------------------------------


def render_email(conn: sa.Connection, ref_id: str, context: RenderContext) -> PlainMessage | None:
    """Names nobody: the screen says which Household. None (cancelled) once it is no longer open."""
    open_one = conn.execute(
        sa.text("SELECT 1 FROM deletion_requests WHERE id = CAST(:id AS uuid) AND status = 'requested'"), {"id": ref_id}
    ).first()
    if open_one is None:
        return None
    address = f"{(context.app_origin or DEV_APP_ORIGIN).rstrip('/')}/deletion-requests"
    return PlainMessage(
        "A Household has asked for its details to be deleted",
        "A Household has asked for its details to be deleted.\n\n"
        f"See it on the Deletion Requests screen:\n{address}\n",
    )


register_renderer(EMAIL_KIND, render_email)


def _queue_email(conn: sa.Connection, sending: SendingAccount, request_id: uuid.UUID) -> None:
    for (address,) in conn.execute(
        sa.text("SELECT email FROM users WHERE role = :role AND active"), {"role": SUPER_ADMIN}
    ).all():
        sending.queue_on(conn, "updates", address, MessageRef(EMAIL_KIND, request_id), "deletion_request")


def _send_now(sending: SendingAccount, request_id: uuid.UUID) -> None:
    try:
        sending.nudge()
    except Exception as failure:  # the request is saved and the email queued: the schedule sends it
        logs.event("email queue nudge failed", level="warning", exc=failure, deletion_request=request_id)


# --- What the screen shows ------------------------------------------------------------------


def _rows(conn: sa.Connection, now: datetime, request_id: uuid.UUID | None = None) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT r.id, r.household_id, h.name AS household_name, r.via, r.requested_at, r.status, r.decided_at,"
            " u.name AS decided_by_name, r.note FROM deletion_requests r JOIN households h ON h.id = r.household_id"
            " LEFT JOIN users u ON u.id = r.decided_by"
            + (" WHERE r.id = :id" if request_id else "")
            + " ORDER BY r.status <> 'requested',"
            " CASE WHEN r.status = 'requested' THEN r.requested_at END, r.decided_at DESC, r.id"
        ),
        {"id": request_id},
    ).all()
    return [
        {
            "id": str(r.id),
            "household": {"id": str(r.household_id), "name": r.household_name},
            "via": r.via,
            "requested_at": r.requested_at.isoformat(),
            "status": r.status,
            "age_days": ((r.decided_at or now) - r.requested_at).days,  # whole days it has waited
            "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "decided_by": r.decided_by_name,
            "note": r.note,
        }
        for r in rows
    ]


def deletion_requests_router(engine: sa.Engine, sending: SendingAccount, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    def household_link(conn: sa.Connection, scope: LinkScope) -> None:
        """Locks the Household's row (so two taps can't both ask) and checks the link still works."""
        if households.link_guest_ids(conn, scope.household_id, None, clock(), lock=True) is None:
            raise LinkNotFound
        if not is_live_on(conn, scope.link_id):
            raise LinkNotFound

    refused = lambda: JSONResponse({"error": "household_link_only"}, status_code=403, headers={"Cache-Control": "no-store"})

    @router.post("/api/link/deletion-request", status_code=201)
    def ask(response: Response, scope: LinkScope = Depends(answer_scope)):
        if scope.kind == GUEST:
            return refused()
        now = clock()
        with engine.begin() as conn:
            household_link(conn, scope)
            request_id = create(conn, scope.household_id, "household_link", None, now)
            if request_id is None:
                return JSONResponse({"error": "already_requested"}, status_code=409, headers={"Cache-Control": "no-store"})
            _queue_email(conn, sending, request_id)
            requested_at = open_requested_at(conn, scope.household_id)
        logs.event("deletion requested", household=scope.household_id, deletion_request=request_id, asked_via="household_link")
        _send_now(sending, request_id)
        return {"deletion_requested_at": requested_at.isoformat()}

    @router.delete("/api/link/deletion-request", status_code=204)
    def cancel(scope: LinkScope = Depends(answer_scope)):
        if scope.kind == GUEST:
            return refused()
        with engine.begin() as conn:
            household_link(conn, scope)
            request_id = conn.execute(
                sa.text(
                    "UPDATE deletion_requests SET status = 'cancelled', decided_at = :now"
                    " WHERE household_id = :h AND status = 'requested' RETURNING id"
                ),
                {"h": scope.household_id, "now": clock()},
            ).scalar()
        if request_id is not None:
            logs.event("deletion request cancelled", household=scope.household_id, deletion_request=request_id)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.get("/api/deletion-requests")
    def the_requests(actor=require(PERMISSION)):
        with engine.connect() as conn:
            return {"requests": _rows(conn, clock())}

    @router.get("/api/deletion-requests/households")
    def find_household(q: str = "", actor=require(PERMISSION)):
        """Any Household still held, whatever its planning status: each can ask to be deleted."""
        wanted = q.strip()
        if not wanted:
            return {"households": []}
        pattern = "%" + wanted.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT id, name, home_city FROM households WHERE name ILIKE :q ORDER BY lower(name), id LIMIT :n"),
                {"q": pattern, "n": SEARCH_LIMIT},
            ).all()
        return {"households": [{"id": str(r.id), "name": r.name, "home_city": r.home_city} for r in rows]}

    @router.post("/api/deletion-requests", status_code=201)
    def log_one(body: Any = Body(None), actor=require(PERMISSION)):
        if not isinstance(body, dict) or set(body) != {"household_id", "via"} or body["via"] not in LOGGED_VIA:
            return JSONResponse({"error": "invalid_body"}, status_code=422)
        household_id = parse_uuid(body["household_id"])
        with engine.begin() as conn:
            if household_id is None or conn.execute(
                sa.text("SELECT 1 FROM households WHERE id = :id FOR UPDATE"), {"id": household_id}
            ).first() is None:
                return JSONResponse(NOT_FOUND_BODY, status_code=404)
            request_id = create(conn, household_id, body["via"], actor.id, clock())
            if request_id is None:
                return JSONResponse({"error": "already_requested"}, status_code=409)
            (row,) = _rows(conn, clock(), request_id)
        logs.event("deletion requested", household=household_id, deletion_request=request_id, asked_via=body["via"], by=actor.id)
        return row

    @router.post("/api/deletion-requests/{request_id}/close")
    def close(request_id: str, body: Any = Body(None), actor=require(PERMISSION)):
        note = body.get("note") if isinstance(body, dict) else None
        note = note.strip() if isinstance(note, str) else ""
        if not note or len(note) > NOTE_LIMIT:
            return JSONResponse({"error": "note_required"}, status_code=422)
        rid = parse_uuid(request_id)
        with engine.begin() as conn:
            found = None
            if rid is not None:
                found = conn.execute(
                    sa.text("SELECT household_id, status FROM deletion_requests WHERE id = :id FOR UPDATE"), {"id": rid}
                ).one_or_none()
            if found is None:
                return JSONResponse(NOT_FOUND_BODY, status_code=404)
            if found.status != "requested":
                return JSONResponse({"error": "not_open"}, status_code=409)
            conn.execute(
                sa.text(
                    "UPDATE deletion_requests SET status = 'closed', decided_by = :by, decided_at = :now, note = :note"
                    " WHERE id = :id"
                ),
                {"id": rid, "by": actor.id, "now": clock(), "note": note},
            )
            (row,) = _rows(conn, clock(), rid)
        logs.event("deletion request closed", household=found.household_id, deletion_request=rid, by=actor.id)
        return row

    return router
