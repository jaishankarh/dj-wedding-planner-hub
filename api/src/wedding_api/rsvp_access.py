"""Asking for Enter RSVPs (Spec 1.1, stories 45-55, ticket #86).

    GET  /api/rsvp-access/rules                      the rules (manage_permissions, i.e. the Super Admin)
    PUT  /api/rsvp-access/rules                      change them
    GET  /api/rsvp-access/requests[?status=]         the queue: who asked, their Role, why (manage_permissions)
    POST /api/rsvp-access/requests/{id}/approve      grant Enter RSVPs at once, recorded as via request (manage_permissions)
    POST /api/rsvp-access/requests/{id}/decline      decline, with an optional note the requester sees (manage_permissions)
    GET  /api/rsvp-access/mine                       the caller's own standing: may ask? holds it? latest request
    POST /api/rsvp-access/requests                   ask, with a short reason (eligibility is the rules, checked here)

The last two are signed-in-only in the route policy: whether someone may ask is the Super Admin's
rule, not a Permission. They only ever read or write the caller's own request. Approving grants
through `grants.grant` inside the same transaction as the decision, so there is never an approved
request without its grant. Reasons and notes are never logged (ADR-021).
"""

from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import grants
from .auth import COOKIE, NotSignedIn
from .permissions import ROLES, SUPER_ADMIN
from .route_policy import FORBIDDEN_BODY, require

log = logging.getLogger("wedding_api.rsvp_access")

PERMISSION = "enter_rsvps"
REASON_MAX = grants.NOTE_MAX  # the reason becomes the grant's note, which has this limit
STATUSES = ("requested", "approved", "declined")
LABELS = {"requested": "Requested", "approved": "Approved", "declined": "Declined"}
ASSIGNABLE_ROLES = tuple(r for r in ROLES if r != SUPER_ADMIN)  # the Super Admin holds everything already


class Refusal(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


class Rules(BaseModel):
    default_roles: list[str] | None = None
    requester_roles: list[str] | None = None
    requester_people: list[str] | None = None


class NewRequest(BaseModel):
    reason: str = Field(max_length=REASON_MAX)


class Decision(BaseModel):
    note: str | None = Field(default=None, max_length=grants.NOTE_MAX)


def read_rules(conn: sa.Connection) -> dict:
    row = conn.execute(sa.text("SELECT default_roles, requester_roles FROM enter_rsvps_rules WHERE id = 1")).one()
    people = conn.execute(
        sa.text(
            "SELECT u.id, u.name, u.role FROM enter_rsvps_requester_people r JOIN users u ON u.id = r.user_id"
            " ORDER BY lower(u.name), u.id"
        )
    ).all()
    return {
        "default_roles": [r for r in ROLES if r in row.default_roles],
        "requester_roles": [r for r in ROLES if r in row.requester_roles],
        "requester_people": [{"id": str(p.id), "name": p.name, "role": p.role} for p in people],
    }


def write_rules(conn: sa.Connection, rules: Rules, by) -> dict:
    for field in (rules.default_roles, rules.requester_roles):
        if field is not None and (set(field) - set(ASSIGNABLE_ROLES)):
            raise Refusal("invalid_role", 422)
    if rules.default_roles is not None:
        conn.execute(
            sa.text("UPDATE enter_rsvps_rules SET default_roles = :v, updated_at = now(), updated_by = :by WHERE id = 1"),
            {"v": sorted(set(rules.default_roles)), "by": by.id},
        )
    if rules.requester_roles is not None:
        conn.execute(
            sa.text("UPDATE enter_rsvps_rules SET requester_roles = :v, updated_at = now(), updated_by = :by WHERE id = 1"),
            {"v": sorted(set(rules.requester_roles)), "by": by.id},
        )
    if rules.requester_people is not None:
        ids = []
        for raw in dict.fromkeys(rules.requester_people):
            try:
                ids.append(uuid.UUID(raw))
            except ValueError:
                raise Refusal("person_not_found", 422) from None
        if ids:
            found = conn.execute(
                sa.text("SELECT id FROM users WHERE id = ANY(:ids) AND active AND role <> 'super_admin'"), {"ids": ids}
            ).scalars().all()
            if len(found) != len(ids):
                raise Refusal("person_not_found", 422)
        conn.execute(sa.text("DELETE FROM enter_rsvps_requester_people"))
        for pid in ids:
            conn.execute(sa.text("INSERT INTO enter_rsvps_requester_people (user_id) VALUES (:u)"), {"u": pid})
    return read_rules(conn)


def request_json(row) -> dict:
    return {
        "id": str(row.id),
        "status": row.status,
        "status_label": LABELS[row.status],
        "reason": row.reason,
        "requested_at": row.requested_at.isoformat(),
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "decision_note": row.decision_note,
    }


_REQUEST_COLUMNS = "q.id, q.requester_id, q.reason, q.status, q.requested_at, q.decided_at, q.decision_note"


def queue(conn: sa.Connection, status: str | None = None) -> list[dict]:
    rows = conn.execute(
        sa.text(
            f"SELECT {_REQUEST_COLUMNS}, u.name AS requester_name, u.role AS requester_role, d.name AS decided_by_name"
            " FROM enter_rsvps_requests q JOIN users u ON u.id = q.requester_id LEFT JOIN users d ON d.id = q.decided_by"
            " WHERE (CAST(:status AS text) IS NULL OR q.status = :status)"
            " ORDER BY (q.status = 'requested') DESC, q.requested_at DESC, q.id"
        ),
        {"status": status},
    ).all()
    return [
        {
            **request_json(r),
            "person": {"id": str(r.requester_id), "name": r.requester_name, "role": r.requester_role},
            "decided_by": r.decided_by_name,
        }
        for r in rows
    ]


def may_ask(conn: sa.Connection, person) -> bool:
    """Does the Super Admin's rule let this person ask? (Role or named, active, not the Super Admin.)"""
    if person.role == SUPER_ADMIN:
        return False
    rules = conn.execute(sa.text("SELECT requester_roles FROM enter_rsvps_rules WHERE id = 1")).scalar_one()
    named = conn.execute(
        sa.text("SELECT 1 FROM enter_rsvps_requester_people WHERE user_id = :u"), {"u": person.id}
    ).first()
    return person.role in rules or named is not None


def standing(conn: sa.Connection, person, access) -> dict:
    latest = conn.execute(
        sa.text(f"SELECT {_REQUEST_COLUMNS} FROM enter_rsvps_requests q WHERE q.requester_id = :u ORDER BY q.requested_at DESC, q.id LIMIT 1"),
        {"u": person.id},
    ).one_or_none()
    holds = access.may(person, PERMISSION)
    pending = latest is not None and latest.status == "requested"
    allowed = may_ask(conn, person)
    return {
        "may_ask": allowed and not holds and not pending,
        "in_rules": allowed,
        "holds": holds,
        "request": request_json(latest) if latest else None,
    }


def file_request(conn: sa.Connection, person, reason: str, access) -> dict:
    if not may_ask(conn, person):
        raise Refusal("forbidden", 403)
    if access.may(person, PERMISSION):
        raise Refusal("already_holds", 409)
    text = (reason or "").strip()
    if not text:
        raise Refusal("reason_required", 422)
    try:
        with conn.begin_nested():
            row = conn.execute(
                sa.text(
                    f"INSERT INTO enter_rsvps_requests (id, requester_id, reason) VALUES (:id, :u, :reason)"
                    f" RETURNING {_REQUEST_COLUMNS.replace('q.', '')}"
                ),
                {"id": uuid.uuid4(), "u": person.id, "reason": text},
            ).one()
    except sa.exc.IntegrityError:
        raise Refusal("request_pending", 409) from None
    return request_json(row)


def decide(conn: sa.Connection, request_id: uuid.UUID, approve: bool, by, note: str | None) -> dict:
    row = conn.execute(
        sa.text("SELECT id, requester_id, reason, status FROM enter_rsvps_requests WHERE id = :id FOR UPDATE"), {"id": request_id}
    ).one_or_none()
    if row is None:
        raise Refusal("request_not_found", 404)
    if row.status != "requested":
        raise Refusal("already_decided", 409)
    if approve:
        try:
            grants.grant(
                conn, person_id=row.requester_id, permission=PERMISSION, grantor=by,
                note=row.reason, source="request", request_id=row.id,
            )
        except grants.GrantError as error:
            raise Refusal(error.code, error.status) from None
    done = conn.execute(
        sa.text(
            "UPDATE enter_rsvps_requests SET status = :status, decided_by = :by, decided_at = now(), decision_note = :note"
            f" WHERE id = :id RETURNING {_REQUEST_COLUMNS.replace('q.', '')}"
        ),
        {"id": request_id, "status": "approved" if approve else "declined", "by": by.id, "note": grants.clean_note(note)},
    ).one()
    return request_json(done)


def rsvp_access_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    def signed_in(request: Request):
        user = request.app.state.sessions.resolve(request.cookies.get(COOKIE))
        if user is None:
            raise NotSignedIn
        return user

    def refused(request: Request, user, error: Refusal) -> JSONResponse:
        if error.status == 403:
            log.warning("permission refused user=%s permission=%s route=%s", user.id, PERMISSION, request.scope["route"].path)
            return JSONResponse(FORBIDDEN_BODY, status_code=403)
        return JSONResponse({"error": error.code}, status_code=error.status)

    def as_uuid(value: str):
        try:
            return uuid.UUID(value)
        except ValueError:
            return None

    @router.get("/api/rsvp-access/rules")
    def get_rules(actor=require("manage_permissions")):
        with engine.connect() as conn:
            return read_rules(conn)

    @router.put("/api/rsvp-access/rules")
    def put_rules(body: Rules, request: Request, actor=require("manage_permissions")):
        try:
            with engine.begin() as conn:
                rules = write_rules(conn, body, actor)
        except Refusal as error:
            return refused(request, actor, error)
        log.info("enter rsvps rules changed by=%s", actor.id)
        return rules

    @router.get("/api/rsvp-access/requests")
    def get_queue(status: str | None = None, actor=require("manage_permissions")):
        if status is not None and status not in STATUSES:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"requests": queue(conn, status)}

    def decision(request: Request, request_id: str, body: Decision | None, approve: bool, actor):
        rid = as_uuid(request_id)
        try:
            if rid is None:
                raise Refusal("request_not_found", 404)
            with engine.begin() as conn:
                done = decide(conn, rid, approve, actor, body.note if body else None)
        except Refusal as error:
            return refused(request, actor, error)
        log.info("enter rsvps request %s id=%s by=%s", done["status"], done["id"], actor.id)
        return done

    @router.post("/api/rsvp-access/requests/{request_id}/approve")
    def approve(request_id: str, request: Request, body: Decision | None = None, actor=require("manage_permissions")):
        return decision(request, request_id, body, True, actor)

    @router.post("/api/rsvp-access/requests/{request_id}/decline")
    def decline(request_id: str, request: Request, body: Decision | None = None, actor=require("manage_permissions")):
        return decision(request, request_id, body, False, actor)

    @router.get("/api/rsvp-access/mine")
    def mine(request: Request):
        user = signed_in(request)
        with engine.connect() as conn:
            return standing(conn, user, request.app.state.access)

    @router.post("/api/rsvp-access/requests", status_code=201)
    def ask(body: NewRequest, request: Request):
        user = signed_in(request)
        try:
            with engine.begin() as conn:
                made = file_request(conn, user, body.reason, request.app.state.access)
        except Refusal as error:
            return refused(request, user, error)
        log.info("enter rsvps requested id=%s by=%s", made["id"], user.id)
        return JSONResponse(made, status_code=201)

    return router
