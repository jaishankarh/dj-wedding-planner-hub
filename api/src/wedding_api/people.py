"""People (Spec 1.1, #81): the Super Admin adds staff; anyone signed in sees their own access.

    POST /api/people      add a person (manage_people); sends the welcome email
    GET  /api/people      list staff (manage_people)
    (GET /api/my-access moved to my_access.py)

Ticket-by-ticket additions (Role change, deactivation, grants, My access screen details) extend this
file's neighbours, not the access check. Emails and names are never logged (ADR-021).
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import logs
from .auth import normalise_email
from .permissions import ASSIGNABLE_ROLES
from .people_manage import check_reporting_admin, manage_router
from .route_policy import require
from .sending_account import MessageRef, SendingAccount
from .settings import Settings


class NewPerson(BaseModel):
    name: str = Field(max_length=200)
    email: str = Field(max_length=320)
    role: str = Field(max_length=32)
    reports_to: str | None = Field(default=None, max_length=64)  # an Inviter's Admin (people_manage.py)


def looks_like_an_address(email: str) -> bool:
    local, _, domain = email.partition("@")
    return bool(local) and "." in domain and not domain.startswith(".") and not domain.endswith(".") and " " not in email and email.count("@") == 1


def person_json(row) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "email": row.email,
        "role": row.role,
        "active": row.active,
        "reports_to": str(row.reports_to) if row.reports_to else None,
    }


def welcome_text(name: str, app_origin: str | None) -> str:
    where = f" at {app_origin}" if app_origin else ""
    return (
        f"Hello {name},\n\n"
        "You've been added to the wedding planner.\n\n"
        f"To start, open the app{where} and type this email address. "
        "We'll send you an email code (6 digits) to sign in; there is no password.\n"
    )


def people_router(engine: sa.Engine, sending: SendingAccount, settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.post("/api/people", status_code=201)
    def add_person(body: NewPerson, actor=require("manage_people")):
        name, address = body.name.strip(), normalise_email(body.email)
        if not name or not looks_like_an_address(address):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        if body.role not in ASSIGNABLE_ROLES:
            return JSONResponse({"error": "role_not_assignable"}, status_code=400)
        person_id = uuid.uuid4()
        try:
            with engine.begin() as conn:
                admin_id, refusal = check_reporting_admin(conn, body.role, body.reports_to)
                if refusal:
                    return refusal
                row = conn.execute(
                    sa.text(
                        "INSERT INTO users (id, name, email, role, reports_to) VALUES (:id, :name, :email, :role, :admin)"
                        " RETURNING id, name, email, role, active, reports_to"
                    ),
                    {"id": person_id, "name": name, "email": address, "role": body.role, "admin": admin_id},
                ).one()
        except sa.exc.IntegrityError:  # the unique index on lower(email)
            return JSONResponse({"error": "email_taken"}, status_code=409)
        welcome = sending.submit("updates", address, MessageRef("welcome", person_id), "normal", "welcome_email")
        sending.nudge()  # queued, and on its way at once unless the Gmail budget holds it
        welcome_sent = sending.status_of(welcome.id) in ("queued", "handed_over")
        logs.event("person added", person=person_id, role=body.role, by=actor.id, welcome_sent=welcome_sent)
        return JSONResponse({**person_json(row), "welcome_sent": welcome_sent}, status_code=201)

    @router.get("/api/people")
    def list_people(actor=require("manage_people")):
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT id, name, email, role, active, reports_to FROM users ORDER BY lower(name), id")
            ).all()
        return {"people": [person_json(row) for row in rows]}

    router.include_router(manage_router(engine))
    return router
