"""Super Admin settings: the planning rules (Spec 1.2), and the one place later specs read them.

    size_cap(conn)                 the current Household Size Cap (Spec 2.1 enforces it)

Every read goes to the database (nothing cached), so a change applies on the very next request.
Every write validates here (never in routes) and records one `settings_history` row per changed
value in the same transaction. Writes raise `SettingsError` (a code naming the rule broken, and
an HTTP status) and change nothing.

    GET /api/planning-rules     the rules every staff person works within (signed in; no Quotas)
    GET /api/settings           all settings (manage_settings, i.e. the Super Admin)
    PUT /api/settings           change some of them
    GET /api/settings/history   every change, newest first (?setting=, ?person=)

Logs carry setting names and ids only (ADR-021).
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .route_policy import parse_uuid, require, signed_in_user

log = logging.getLogger("wedding_api.settings")

SIZE_CAP_RANGE = (1, 50)

LABELS = {
    "size_cap": "Household Size Cap",
}


class SettingsError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


# ---- The service later specs call ---------------------------------------------------------------


def size_cap(conn: sa.Connection) -> int:
    return conn.execute(sa.text("SELECT household_size_cap FROM planning_settings WHERE id = 1")).scalar_one()


def _row(conn: sa.Connection):
    return conn.execute(sa.text("SELECT household_size_cap FROM planning_settings WHERE id = 1")).one()


def rules(conn: sa.Connection) -> dict:
    """What every signed-in staff person may see: no Quotas, no personal data."""
    row = _row(conn)
    return {"size_cap": row.household_size_cap}


def all_settings(conn: sa.Connection) -> dict:
    return {**rules(conn)}


def _record(conn: sa.Connection, setting: str, old, new, by, person_id=None) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO settings_history (setting, person_id, old_value, new_value, changed_by)"
            " VALUES (:s, :p, :old, :new, :by)"
        ),
        {"s": setting, "p": person_id, "old": old, "new": new, "by": by.id},
    )


def _whole(value, low: int, high: int, code: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SettingsError(code)
    return value


class Changes(BaseModel):
    size_cap: int | None = None


def change(conn: sa.Connection, changes: Changes, by) -> list[str]:
    """Apply what's given; returns the names of the settings that actually changed."""
    current = conn.execute(sa.text("SELECT household_size_cap FROM planning_settings WHERE id = 1 FOR UPDATE")).one()
    changed = []
    if changes.size_cap is not None:
        new = _whole(changes.size_cap, *SIZE_CAP_RANGE, "size_cap_out_of_range")
        if new != current.household_size_cap:
            conn.execute(
                sa.text("UPDATE planning_settings SET household_size_cap = :v, updated_at = now(), updated_by = :by WHERE id = 1"),
                {"v": new, "by": by.id},
            )
            _record(conn, "size_cap", current.household_size_cap, new, by)
            changed.append("size_cap")
    return changed


def history(conn: sa.Connection, *, setting: str | None = None, person_id=None, limit: int = 200) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT h.setting, h.person_id, p.name AS person_name, h.old_value, h.new_value, b.name AS by_name, h.changed_at"
            " FROM settings_history h JOIN users b ON b.id = h.changed_by LEFT JOIN users p ON p.id = h.person_id"
            " WHERE (CAST(:s AS text) IS NULL OR h.setting = :s) AND (CAST(:p AS uuid) IS NULL OR h.person_id = :p)"
            " ORDER BY h.changed_at DESC, h.id DESC LIMIT :limit"
        ),
        {"s": setting, "p": person_id, "limit": limit},
    ).all()
    return [
        {
            "setting": r.setting,
            "setting_label": LABELS.get(r.setting, r.setting),
            "person": {"id": str(r.person_id), "name": r.person_name} if r.person_id else None,
            "old": r.old_value,
            "new": r.new_value,
            "by": r.by_name,
            "at": r.changed_at.isoformat(),
        }
        for r in rows
    ]


# ---- Routes ------------------------------------------------------------------------------------


def settings_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/planning-rules")
    def planning_rules(request: Request):
        signed_in_user(request)
        with engine.connect() as conn:
            return rules(conn)

    @router.get("/api/settings")
    def read(actor=require("manage_settings")):
        with engine.connect() as conn:
            return all_settings(conn)

    @router.put("/api/settings")
    def write(body: Changes, actor=require("manage_settings")):
        try:
            with engine.begin() as conn:
                changed = change(conn, body, actor)
                result = all_settings(conn)
        except SettingsError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        if changed:
            log.info("settings changed settings=%s by=%s", ",".join(changed), actor.id)
        return result

    @router.get("/api/settings/history")
    def the_history(setting: str | None = None, person: str | None = None, actor=require("manage_settings")):
        person_id = parse_uuid(person) if person else None
        if person and person_id is None:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"changes": history(conn, setting=setting, person_id=person_id)}

    return router
