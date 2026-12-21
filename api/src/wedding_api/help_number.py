"""The Help Number (Spec 5.1, #273): who a Guest calls when they can't get in.

One wedding-wide setting, a display name and a phone number (E.164, normalised with Spec 2.1's
`normalise_phone`), both or neither. Set by holders of Manage Setup; every change goes into
Spec 1.2's `settings_history` (as text, `help_number_name` and `help_number_phone`).

    help_number(conn)                 {"name", "phone"}, or None when none is set. The one read:
                                      the "link not found" page, the Card QR page and the
                                      Auto-Reply (Spec 5.3) all use it.
    change(conn, name, phone, by)     set (both given) or clear (both None); raises HelpNumberError

    GET /api/help-number              public (route policy), rate-limited per client address:
                                      {name, phone} or {}; only what an Admin chose to publish
    GET /api/settings/help-number     manage_setup
    PUT /api/settings/help-number     manage_setup: {name, phone} sets, {name: null, phone: null} clears

Logs carry the acting User's id and a count only: never the name or the phone (ADR-021).
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import logs
from .auth import client_address
from .client_errors import ReportLimiter
from .contact_normalise import InvalidContact, normalise_phone
from .route_policy import require

NAME_MAX = 80


class HelpNumberError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def help_number(conn: sa.Connection) -> dict | None:
    row = conn.execute(sa.text("SELECT name, phone FROM help_number WHERE id = 1")).one_or_none()
    if row is None or row.name is None:
        return None
    return {"name": row.name, "phone": row.phone}


def _record(conn: sa.Connection, setting: str, old, new, by) -> None:
    conn.execute(
        sa.text("INSERT INTO settings_history (setting, old_text, new_text, changed_by) VALUES (:s, :old, :new, :by)"),
        {"s": setting, "old": old, "new": new, "by": by.id},
    )


def _valid(name, phone) -> tuple[str | None, str | None]:
    if name is None and phone is None:
        return None, None
    if name is None or phone is None:
        raise HelpNumberError("name_and_phone_needed")
    name = " ".join(str(name).split())
    if not 1 <= len(name) <= NAME_MAX:
        raise HelpNumberError("invalid_name")
    try:
        return name, normalise_phone(phone)
    except InvalidContact:
        raise HelpNumberError("invalid_phone") from None


def change(conn: sa.Connection, name, phone, by) -> int:
    """Validate, then set or clear; returns how many values changed (one history row each)."""
    name, phone = _valid(name, phone)
    old = conn.execute(sa.text("SELECT name, phone FROM help_number WHERE id = 1 FOR UPDATE")).one()
    changed = 0
    for setting, before, after in (("help_number_name", old.name, name), ("help_number_phone", old.phone, phone)):
        if before != after:
            _record(conn, setting, before, after, by)
            changed += 1
    if changed:
        conn.execute(
            sa.text("UPDATE help_number SET name = :n, phone = :p, updated_at = now(), updated_by = :by WHERE id = 1"),
            {"n": name, "p": phone, "by": by.id},
        )
    return changed


def help_number_step(conn: sa.Connection, ctx) -> None:
    """Seed step (dev and staging only): an invented Help Number. Only fills a blank, so a change
    made in the app survives a re-seed. Never commits."""
    from .seed_data import SEED_HELP_NUMBER

    conn.execute(
        sa.text("UPDATE help_number SET name = :n, phone = :p WHERE id = 1 AND name IS NULL"),
        {"n": SEED_HELP_NUMBER["name"], "p": SEED_HELP_NUMBER["phone"]},
    )


class Body(BaseModel):
    model_config = {"strict": True}

    name: str | None = None
    phone: str | None = None


def help_number_router(engine: sa.Engine, limiter: ReportLimiter | None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/help-number")
    async def public(request: Request):
        if limiter is not None and not await run_in_threadpool(limiter.allow, client_address(request)):
            return JSONResponse({"error": "rate_limited"}, status_code=429)

        def read():
            with engine.connect() as conn:
                return help_number(conn)

        return await run_in_threadpool(read) or {}

    @router.get("/api/settings/help-number")
    def staff_read(actor=require("manage_setup")):
        with engine.connect() as conn:
            return help_number(conn) or {}

    @router.put("/api/settings/help-number")
    def write(body: Body, actor=require("manage_setup")):
        try:
            with engine.begin() as conn:
                changed = change(conn, body.name, body.phone, actor)
                result = help_number(conn)
        except HelpNumberError as error:
            return JSONResponse({"error": error.code}, status_code=422)
        if changed:
            logs.event("help number changed", count=changed, by=actor.id)
        return result or {}

    return router
