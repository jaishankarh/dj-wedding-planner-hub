"""The Health Notes module (Spec 2.4; ADR-023): the only code that touches Health Note data.

    notes = HealthNotes(engine, sealed_data, clock)
    notes.store(guest_id, conditions, note, consent, entered_by) -> None (replaces any live note)
    notes.open_note(guest_id, viewer_id, via)                     -> note dict or None; writes a view
    notes.list_notes(reach, viewer_id)                            -> notes in reach; writes a view each
    notes.withdraw(guest_id, by, via=, check=)                    -> None, note or not (Consent `withdrawn`)
    notes.views(viewer=None, guest=None)                          -> the Health Note view log, newest first
    consent_wording()                                             -> {key, version, text}
    purge_all(conn, by, now)                                      -> count; every Consent `purged`
    delete_for_guest(conn, guest_id, by, now)                     -> in the caller's transaction
    delete_for_household(conn, household_id, by, now)             -> every Guest of it, same

A Health Note is any of `diabetic`, `high_bp` and `other` with a note of up to 4,096 characters
(required with `other`). Conditions and note are sealed together as one JSON payload by the sealed
data provider with purpose `health_notes` and context `{"guest_id": <id>}`, so the bytes open only
for the Guest they were sealed for; the table holds no plaintext and no condition flags.

Every note rests on its own Consent (`consents.py`), recorded in the same transaction: a note can't
exist without one, and replacing a note marks the old Consent `replaced`. Removing a Guest or a
Household (Spec 2.1) deletes the note and marks its Consent `guest_removed`.

`open_note` and `list_notes` are the only ways to read a note, and each writes a `health_note_views`
row in the same transaction, so there is no unlogged read path. Neither checks access: the endpoints
that call them (#153) check View Health Notes and Circle scope first. Entering (#150) checks Enter RSVPs and the
Consent rules before calling `store`. Nothing here logs; callers log ids only (ADR-021).

No other module names `health_notes` or `health_note_views` in SQL (a test checks).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from . import consent_wordings, consents, translations
from .consent_wordings import HEALTH_NOTE, current_version
from .consents import ConsentGiven
from .providers import SealedData

__all__ = [
    "CONDITIONS", "ConsentGiven", "HealthNotes", "Invalid", "NotFound", "consent_wording", "delete_for_guest",
    "delete_for_household", "purge_all", "seed_note",
]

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


WORDING_KEY = HEALTH_NOTE
# The wording is versioned with every other Consent's (`consent_wordings.py`); a changed one is a new
# version, so old Consents keep what they agreed to.
WORDING_VERSION = current_version(HEALTH_NOTE)


def consent_wording() -> dict:
    """The current Health Note consent in English, as staff read it aloud to the Guest."""
    english = translations.catalogue()
    values = {"name": english["consent.name.default"].english}
    lines = (translations.fill(english[key].english, values) for key in consent_wordings.WORDINGS[HEALTH_NOTE][WORDING_VERSION].keys())
    return {"key": WORDING_KEY, "version": WORDING_VERSION, "text": "\n".join(lines)}


def _payload(sealed_data: SealedData, guest_id: uuid.UUID, conditions, note) -> bytes:
    conditions, note = _checked(conditions, note)
    data = json.dumps({"conditions": conditions, "note": note}, separators=(",", ":")).encode()
    return sealed_data.seal(PURPOSE, _context(guest_id), data)


def _write(conn, guest_id, sealed: bytes, consent: ConsentGiven, entered_by, now) -> None:
    via = consent.given_via if consent.given_via in consents.WITHDRAWN_VIA else "staff"
    live = conn.execute(
        sa.text("SELECT 1 FROM guests WHERE id = :g AND removed_at IS NULL FOR UPDATE"), {"g": guest_id}
    ).first()
    if live is None:
        raise NotFound
    old = conn.execute(
        sa.text("DELETE FROM health_notes WHERE guest_id = :g RETURNING consent_id"), {"g": guest_id}
    ).scalars().all()
    consents.withdraw(conn, old, by=entered_by, how="replaced", via=via, now=now)
    consent_id = consents.record(conn, "health_note", subject_guest_id=guest_id, given=consent, now=now)
    conn.execute(
        sa.text(
            "INSERT INTO health_notes (guest_id, sealed, consent_id, entered_by, entered_at)"
            " VALUES (:g, :sealed, :consent, :by, :now)"
        ),
        {"g": guest_id, "sealed": sealed, "consent": consent_id, "by": entered_by, "now": now},
    )


# One note with the names a holder sees (Guest, Household, who entered it, who gave and relayed consent).
_NOTE_SQL = (
    "SELECT n.guest_id, n.sealed, n.entered_at, n.entered_by, eu.name AS entered_by_name,"
    " g.name AS guest_name, h.id AS household_id, h.name AS household_name,"
    " c.given_by_guest_id, cg.name AS given_by_name, c.given_as, c.given_via, c.relayed_by, ru.name AS relayed_by_name,"
    " c.wording_version, c.given_at"
    " FROM health_notes n JOIN guests g ON g.id = n.guest_id JOIN households h ON h.id = g.household_id"
    " JOIN consents c ON c.id = n.consent_id JOIN guests cg ON cg.id = c.given_by_guest_id"
    " LEFT JOIN users eu ON eu.id = n.entered_by LEFT JOIN users ru ON ru.id = c.relayed_by"
)


class HealthNotes:
    def __init__(self, engine: sa.Engine, sealed_data: SealedData, clock: Callable[[], datetime]):
        self._engine = engine
        self._sealed = sealed_data
        self._clock = clock

    def store(
        self, guest_id: uuid.UUID, conditions: list[str], note: str,
        consent: ConsentGiven | Callable[[sa.Connection], ConsentGiven], entered_by: uuid.UUID | None,
    ) -> None:
        """Record the Consent and the sealed note together, replacing any live note (whose Consent
        becomes `replaced`). `entered_by` is the staff User, None on a link. A `consent` function is
        called first in the same transaction, to check and may raise. `NotFound` for a Guest that
        doesn't exist or was removed."""
        sealed = _payload(self._sealed, guest_id, conditions, note)
        with self._engine.begin() as conn:
            given = consent(conn) if callable(consent) else consent
            _write(conn, guest_id, sealed, given, entered_by, self._clock())

    def _shown(self, conn, row, viewer_id, via: str, now) -> dict:
        conn.execute(
            sa.text("INSERT INTO health_note_views (viewer_id, guest_id, via, viewed_at) VALUES (:v, :g, :via, :now)"),
            {"v": viewer_id, "g": row.guest_id, "via": via, "now": now},
        )
        payload = json.loads(self._sealed.open(PURPOSE, _context(row.guest_id), bytes(row.sealed)))
        return {
            "guest": {"id": str(row.guest_id), "name": row.guest_name},
            "household": {"id": str(row.household_id), "name": row.household_name},
            "conditions": payload["conditions"],
            "note": payload["note"],
            "entered_by": {"id": str(row.entered_by), "name": row.entered_by_name} if row.entered_by else None,
            "entered_at": row.entered_at.isoformat(),
            "on_behalf": row.given_via == "staff_on_behalf",
            "consent": {
                "given_by": {"id": str(row.given_by_guest_id), "name": row.given_by_name},
                "given_as": row.given_as,
                "given_via": row.given_via,
                "relayed_by": {"id": str(row.relayed_by), "name": row.relayed_by_name} if row.relayed_by else None,
                "wording_version": row.wording_version,
                "given_at": row.given_at.isoformat(),
            },
        }

    def open_note(self, guest_id: uuid.UUID, viewer_id: uuid.UUID, via: str) -> dict | None:
        """The Guest's live note with its Consent, writing one Health Note view in the same
        transaction; None (and no view) when there is none. The caller has checked access."""
        if via not in VIA:
            raise ValueError(f"unknown via {via!r}")
        with self._engine.begin() as conn:
            row = conn.execute(sa.text(_NOTE_SQL + " WHERE n.guest_id = :g"), {"g": guest_id}).one_or_none()
            if row is None:
                return None
            return self._shown(conn, row, viewer_id, via, self._clock())

    def list_notes(self, reach, viewer_id: uuid.UUID) -> list[dict]:
        """Every live note of a Guest in a Household within `reach` (an `access.Reach`), by Household
        then Guest name, writing one Health Note view (`list`) per note returned, in the same transaction."""
        clause, params = reach.clause("h")
        with self._engine.begin() as conn:
            rows = conn.execute(
                sa.text(
                    _NOTE_SQL + f" WHERE g.removed_at IS NULL AND h.removed_at IS NULL AND {clause}"
                    " ORDER BY lower(h.name), lower(g.name), g.id"
                ),
                params,
            ).all()
            now = self._clock()
            return [self._shown(conn, row, viewer_id, "list", now) for row in rows]

    def withdraw(
        self, guest_id: uuid.UUID, by: uuid.UUID | None, via: str = "staff",
        check: Callable[[sa.Connection], None] | None = None, by_guest_id: uuid.UUID | None = None,
    ) -> None:
        """Delete the Guest's note at once and mark its Consent `withdrawn` (who, when, on which link
        or by staff). Nothing happens, and nothing tells, when there is none. The view log is kept."""
        with self._engine.begin() as conn:
            if check is not None:
                check(conn)
            gone = conn.execute(
                sa.text("DELETE FROM health_notes WHERE guest_id = :g RETURNING consent_id"), {"g": guest_id}
            ).scalars().all()
            consents.withdraw(conn, gone, by=by, how="withdrawn", via=via, now=self._clock(), by_guest_id=by_guest_id)

    def views(self, viewer: uuid.UUID | None = None, guest: uuid.UUID | None = None, limit: int = 500) -> list[dict]:
        """The Health Note view log, newest first, optionally for one viewer and/or one Guest."""
        where, params = [], {"limit": limit}
        if viewer is not None:
            where.append("v.viewer_id = :viewer")
            params["viewer"] = viewer
        if guest is not None:
            where.append("v.guest_id = :guest")
            params["guest"] = guest
        sql = (
            "SELECT v.viewer_id, u.name AS viewer_name, v.guest_id, g.name AS guest_name, h.name AS household_name,"
            " v.via, v.viewed_at FROM health_note_views v JOIN users u ON u.id = v.viewer_id"
            " JOIN guests g ON g.id = v.guest_id JOIN households h ON h.id = g.household_id"
        )
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self._engine.connect() as conn:
            rows = conn.execute(sa.text(sql + " ORDER BY v.seq DESC LIMIT :limit"), params).all()
        return [
            {
                "viewer_id": str(r.viewer_id), "viewer_name": r.viewer_name, "guest_id": str(r.guest_id),
                "guest_name": r.guest_name, "household_name": r.household_name, "via": r.via,
                "viewed_at": r.viewed_at.isoformat(),
            }
            for r in rows
        ]


def purge_all(conn: sa.Connection, by: uuid.UUID | None, now: datetime) -> int:
    """Delete every Health Note and mark every Consent still live as withdrawn by `purged`, in the
    caller's transaction (Spec 9.1's purge with ID Proofs; `wedding-ops purge-health-notes`). Safe to
    run again: the second run finds nothing. The view log is kept until Closed (Spec 9.2)."""
    gone = conn.execute(sa.text("DELETE FROM health_notes RETURNING consent_id")).scalars().all()
    conn.execute(
        sa.text(
            "UPDATE consents SET withdrawn_at = :now, withdrawn_by = :by, withdrawn_how = 'purged'"
            " WHERE kind = 'health_note' AND withdrawn_at IS NULL"
        ),
        {"now": now, "by": by},
    )
    return len(gone)


def seed_note(conn, sealed_data: SealedData, guest_id, conditions, note, consent: ConsentGiven, entered_by, now) -> bool:
    """The seed step's way in (dev only, the fake sealer): store a note unless the Guest has one."""
    if conn.execute(sa.text("SELECT 1 FROM health_notes WHERE guest_id = :g"), {"g": guest_id}).first():
        return False
    _write(conn, guest_id, _payload(sealed_data, guest_id, conditions, note), consent, entered_by, now)
    return True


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


def _withdrawn(conn: sa.Connection, consent: dict, now: datetime) -> None:
    """The `health_note` withdrawal handler (Your consents): delete the note resting on this Consent."""
    conn.execute(sa.text("DELETE FROM health_notes WHERE consent_id = :c"), {"c": consent["id"]})


consents.register_withdrawal_handler(HEALTH_NOTE, _withdrawn)
