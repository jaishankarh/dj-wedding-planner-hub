"""Manage people (Spec 1.1, #83): Role and reporting-Admin changes, deactivation, reactivation.

    PATCH /api/people/{id}              {role?, reports_to?}   (manage_people)
    POST  /api/people/{id}/deactivate                           (manage_people)
    POST  /api/people/{id}/reactivate                           (manage_people)

Adding Inviters and Coordinators is `POST /api/people` in people.py, which uses `check_reporting_admin`.
There is no delete: a deactivated person keeps their row, so history keeps the name. A Role change
and a deactivation end every Session of that person (`Sessions.end_all`); individual grants are
untouched by both. Nothing here logs names or emails (ADR-021).
"""

from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .route_policy import require

log = logging.getLogger("wedding_api.people")

COLUMNS = "id, name, email, role, active, reports_to"
_ASSIGNABLE = ("admin", "inviter", "coordinator")


def error(code: str, status: int) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status)


def parse_id(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError):
        return None


def check_reporting_admin(
    conn: sa.Connection, role: str, reports_to: str | None, person_id: uuid.UUID | None = None
) -> tuple[uuid.UUID | None, JSONResponse | None]:
    """The reporting Admin for a person about to hold `role`: (id or None, refusal or None).

    An Inviter needs exactly one active Admin; every other Role has none. The Admin row is locked
    so it can't be deactivated between this check and the write."""
    if role != "inviter":
        if reports_to is not None:
            return None, error("reporting_admin_not_applicable", 400)
        return None, None
    admin_id = parse_id(reports_to) if reports_to else None
    if admin_id is None or admin_id == person_id:  # a person is never their own reporting Admin
        return None, error("reporting_admin_required", 400)
    found = conn.execute(
        sa.text("SELECT 1 FROM users WHERE id = :id AND role = 'admin' AND active FOR UPDATE"), {"id": admin_id}
    ).first()
    if found is None:
        return None, error("reporting_admin_required", 400)
    return admin_id, None


def _active_inviters(conn: sa.Connection, admin_id: uuid.UUID) -> int:
    return conn.execute(
        sa.text("SELECT count(*) FROM users WHERE reports_to = :id AND role = 'inviter' AND active"), {"id": admin_id}
    ).scalar_one()


class Change(BaseModel):
    role: str | None = None
    reports_to: str | None = None


def manage_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    def load(conn, person_id: uuid.UUID):
        return conn.execute(
            sa.text(f"SELECT {COLUMNS} FROM users WHERE id = :id FOR UPDATE"), {"id": person_id}
        ).first()

    def json_of(row) -> dict:
        from .people import person_json

        return person_json(row)

    @router.patch("/api/people/{person_id}")
    def change_person(person_id: str, body: Change, request: Request, actor=require("manage_people")):
        target_id = parse_id(person_id)
        fields = body.model_fields_set & {"role", "reports_to"}
        if target_id is None:
            return error("not_found", 404)
        if not fields:
            return error("invalid_request", 422)
        with engine.begin() as conn:
            row = load(conn, target_id)
            if row is None:
                return error("not_found", 404)
            if row.role == "super_admin":
                return error("super_admin_fixed", 409)
            role = body.role if "role" in fields else row.role
            if role not in _ASSIGNABLE:
                return error("role_not_assignable", 400)
            if "reports_to" in fields:
                reports_to = body.reports_to
            else:
                reports_to = str(row.reports_to) if row.reports_to and role == "inviter" else None
            role_changed = role != row.role
            if role_changed and row.role == "admin" and _active_inviters(conn, row.id):
                return error("admin_has_inviters", 409)
            admin_id, refusal = check_reporting_admin(conn, role, reports_to, row.id)
            if refusal:
                return refusal
            conn.execute(
                sa.text("UPDATE users SET role = :role, reports_to = :reports_to WHERE id = :id"),
                {"role": role, "reports_to": admin_id, "id": row.id},
            )
            updated = load(conn, row.id)
        if role_changed:
            request.app.state.sessions.end_all(row.id, reason="role-changed")
        log.info("person changed id=%s role=%s role_changed=%s by=%s", row.id, role, role_changed, actor.id)
        return json_of(updated)

    @router.post("/api/people/{person_id}/deactivate")
    def deactivate(person_id: str, request: Request, actor=require("manage_people")):
        target_id = parse_id(person_id)
        if target_id is None:
            return error("not_found", 404)
        with engine.begin() as conn:
            row = load(conn, target_id)
            if row is None:
                return error("not_found", 404)
            if row.role == "super_admin":
                return error("super_admin_fixed", 409)
            if row.role == "admin" and _active_inviters(conn, row.id):
                return error("admin_has_inviters", 409)
            conn.execute(sa.text("UPDATE users SET active = false WHERE id = :id"), {"id": row.id})
            updated = load(conn, row.id)
        request.app.state.sessions.end_all(row.id, reason="deactivated")
        log.info("person deactivated id=%s by=%s", row.id, actor.id)
        return json_of(updated)

    @router.post("/api/people/{person_id}/reactivate")
    def reactivate(person_id: str, actor=require("manage_people")):
        target_id = parse_id(person_id)
        if target_id is None:
            return error("not_found", 404)
        with engine.begin() as conn:
            row = load(conn, target_id)
            if row is None:
                return error("not_found", 404)
            if row.role == "inviter":
                admin_id = row.reports_to
                ok = admin_id is not None and conn.execute(
                    sa.text("SELECT 1 FROM users WHERE id = :id AND role = 'admin' AND active FOR UPDATE"), {"id": admin_id}
                ).first()
                if not ok:
                    return error("reporting_admin_inactive", 409)
            conn.execute(sa.text("UPDATE users SET active = true WHERE id = :id"), {"id": row.id})
            updated = load(conn, row.id)
        log.info("person reactivated id=%s by=%s", row.id, actor.id)
        return json_of(updated)

    return router
