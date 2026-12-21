"""The Health Notes module (Spec 2.4; ADR-023): the only code that touches Health Note data.

    notes = HealthNotes(engine, sealed_data, clock)
    notes.store(guest_id, conditions, note, consent, entered_by)  -> None (replaces any live note)
    notes.open_note(guest_id, viewer_id, via)                     -> note dict or None; writes a view
    notes.views(viewer=None, guest=None)                          -> the Health Note view log, newest first
    delete_for_guest(conn, guest_id, by, now)                     -> in the caller's transaction
    delete_for_household(conn, household_id, by, now)             -> every Guest of it, same

A Health Note is any of `diabetic`, `high_bp` and `other` with a note of up to 4,096 characters
(required with `other`). Conditions and note are sealed together as one JSON payload by the sealed
data provider with purpose `health_notes` and context `{"guest_id": <id>}`, so the bytes open only
for the Guest they were sealed for; the table holds no plaintext and no condition flags.

Every note rests on its own Consent (`consents.py`), recorded in the same transaction: a note can't
exist without one, and replacing a note marks the old Consent `replaced`. Removing a Guest or a
Household (Spec 2.1) deletes the note and marks its Consent `guest_removed`.

`open_note` is the only way to read a note and writes a `health_note_views` row in the same
transaction, so there is no unlogged read path. It does no access check: the endpoints that call it
(#153) check View Health Notes and Circle scope first. Entering (#150) checks Enter RSVPs and the
Consent rules before calling `store`. Nothing here logs; callers log ids only (ADR-021).

No other module names `health_notes` or `health_note_views` in SQL (a test checks).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from . import consents
from .consents import ConsentGiven
from .providers import SealedData

__all__ = ["CONDITIONS", "ConsentGiven", "HealthNotes", "Invalid", "NotFound", "delete_for_guest", "delete_for_household"]

PURPOSE = "health_notes"
CONDITIONS = ("diabetic", "high_bp", "other")
MAX_NOTE = 4096
VIA = ("guest_page", "list")


class Invalid(ValueError):
    """The note itself is wrong; `codes` maps the field to one code, never the submitted value."""

    def __init__(self, codes: dict[str, str]):
        super().__init__(", ".join(f"{k}={v}" for k, v in codes.items()))
        self.codes = codes


class NotFound(LookupError):
    """No live Guest with that id."""


def _context(guest_id: uuid.UUID) -> dict[str, str]:
    return {"guest_id": str(guest_id)}


def _checked(conditions, note) -> tuple[list[str], str]:
    codes: dict[str, str] = {}
    if (
        not isinstance(conditions, list) or not conditions
        or any(c not in CONDITIONS for c in conditions) or len(set(conditions)) != len(conditions)
    ):
        codes["conditions"] = "invalid_conditions"
    if not isinstance(note, str):
        codes["note"] = "invalid_note"
    elif len(note) > MAX_NOTE:
        codes["note"] = "note_too_long"
    elif "conditions" not in codes and "other" in conditions and not note.strip():
        codes["note"] = "note_required_with_other"
    if codes:
        raise Invalid(codes)
    return sorted(conditions, key=CONDITIONS.index), note


def _str(value) -> str | None:
    return str(value) if value is not None else None


class HealthNotes:
    def __init__(self, engine: sa.Engine, sealed_data: SealedData, clock: Callable[[], datetime]):
        self._engine = engine
        self._sealed = sealed_data
        self._clock = clock

    def store(
        self, guest_id: uuid.UUID, conditions: list[str], note: str, consent: ConsentGiven, entered_by: uuid.UUID
    ) -> None:
        """Record the Consent and the sealed note together, replacing any live note (whose Consent
        becomes `replaced`). `NotFound` for a Guest that doesn't exist or was removed."""
        conditions, note = _checked(conditions, note)
        payload = json.dumps({"conditions": conditions, "note": note}, separators=(",", ":")).encode()
        sealed = self._sealed.seal(PURPOSE, _context(guest_id), payload)
        now = self._clock()
        with self._engine.begin() as conn:
            live = conn.execute(
                sa.text("SELECT 1 FROM guests WHERE id = :g AND removed_at IS NULL FOR UPDATE"), {"g": guest_id}
            ).first()
            if live is None:
                raise NotFound
            old = conn.execute(
                sa.text("DELETE FROM health_notes WHERE guest_id = :g RETURNING consent_id"), {"g": guest_id}
            ).scalars().all()
            consents.withdraw(conn, old, by=entered_by, how="replaced", now=now)
            consent_id = consents.record(conn, "health_note", subject_guest_id=guest_id, given=consent, now=now)
            conn.execute(
                sa.text(
                    "INSERT INTO health_notes (guest_id, sealed, consent_id, entered_by, entered_at)"
                    " VALUES (:g, :sealed, :consent, :by, :now)"
                ),
                {"g": guest_id, "sealed": sealed, "consent": consent_id, "by": entered_by, "now": now},
            )

    def open_note(self, guest_id: uuid.UUID, viewer_id: uuid.UUID, via: str) -> dict | None:
        """The Guest's live note with its Consent, writing one Health Note view in the same
        transaction; None (and no view) when there is none. The caller has checked access."""
        if via not in VIA:
            raise ValueError(f"unknown via {via!r}")
        with self._engine.begin() as conn:
            row = conn.execute(
                sa.text("SELECT sealed, consent_id, entered_by, entered_at FROM health_notes WHERE guest_id = :g"),
                {"g": guest_id},
            ).one_or_none()
            if row is None:
                return None
            conn.execute(
                sa.text("INSERT INTO health_note_views (viewer_id, guest_id, via, viewed_at) VALUES (:v, :g, :via, :now)"),
                {"v": viewer_id, "g": guest_id, "via": via, "now": self._clock()},
            )
            payload = json.loads(self._sealed.open(PURPOSE, _context(guest_id), bytes(row.sealed)))
            consent = consents.read(conn, row.consent_id)
        return {
            "guest_id": str(guest_id),
            "conditions": payload["conditions"],
            "note": payload["note"],
            "entered_by": str(row.entered_by),
            "entered_at": row.entered_at.isoformat(),
            "consent": consent,
        }

    def views(self, viewer: uuid.UUID | None = None, guest: uuid.UUID | None = None) -> list[dict]:
        """The Health Note view log, newest first, optionally for one viewer and/or one Guest."""
        where, params = [], {}
        if viewer is not None:
            where.append("viewer_id = :viewer")
            params["viewer"] = viewer
        if guest is not None:
            where.append("guest_id = :guest")
            params["guest"] = guest
        sql = "SELECT viewer_id, guest_id, via, viewed_at FROM health_note_views"
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self._engine.connect() as conn:
            rows = conn.execute(sa.text(sql + " ORDER BY seq DESC"), params).all()
        return [
            {"viewer_id": str(r.viewer_id), "guest_id": str(r.guest_id), "via": r.via, "viewed_at": r.viewed_at.isoformat()}
            for r in rows
        ]


def delete_for_guest(conn: sa.Connection, guest_id: uuid.UUID, by: uuid.UUID | None, now: datetime) -> None:
    """Delete the Guest's note, if any, and mark its Consent `guest_removed`, in the caller's
    transaction (Spec 2.1's Guest removal). The view log is kept."""
    gone = conn.execute(
        sa.text("DELETE FROM health_notes WHERE guest_id = :g RETURNING consent_id"), {"g": guest_id}
    ).scalars().all()
    consents.withdraw(conn, gone, by=by, how="guest_removed", now=now)


def delete_for_household(conn: sa.Connection, household_id: uuid.UUID, by: uuid.UUID | None, now: datetime) -> None:
    """The same for every Guest of a Household being removed."""
    gone = conn.execute(
        sa.text(
            "DELETE FROM health_notes WHERE guest_id IN (SELECT id FROM guests WHERE household_id = :h)"
            " RETURNING consent_id"
        ),
        {"h": household_id},
    ).scalars().all()
    consents.withdraw(conn, gone, by=by, how="guest_removed", now=now)
