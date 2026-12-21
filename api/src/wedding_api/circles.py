"""Admins manage Circles, Own Households and Proposers (Spec 2.2, #131).

With Manage Circles an Admin (or the Super Admin) adds any accepted Household to an Inviter's Circle,
removes an entry, marks one Household as the Inviter's Own Household (at most one live), and changes a
Household's Proposer. Circle entries live in `circle_entries` and are ended, never deleted; they feed
the one Circle definition in `access.py` (`circle_sql`), so a change applies on the Inviter's next
request. Every change writes its `planning_history` row in the same transaction. Change Proposer checks
the new Proposer's Invitation Quota (`planning.check_quota`: `409 over_quota`) and needs an active
person who may propose. Nothing here reads a Contact or a note; log lines carry ids only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from .access import Reach
from .households import Conflict, Invalid, NotFound
from .planning import Planning, check_quota
from .planning_settings import effective_quota

CIRCLE_ROLES = ("super_admin", "admin", "inviter")  # who has a Circle to manage (Coordinators have none)

_ACCEPTED = "h.planning_status = 'accepted' AND h.removed_at IS NULL"


def _uuid(raw) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        return None


class Circles:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock

    # --- reads ----------------------------------------------------------------------------------

    def people(self, may_propose: Callable[[uuid.UUID], bool]) -> dict:
        """Everyone whose Circle can be managed or who can take a Proposer: active people who may propose,
        and a deactivated one while Households are still accepted under them or in their Circle."""
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT u.id, u.name, u.role, u.active,"
                    " (SELECT count(*) FROM households h WHERE h.planning_status = 'accepted' AND h.proposer_id = u.id) AS accepted,"
                    " (SELECT count(*) FROM circle_entries ce JOIN households h ON h.id = ce.household_id"
                    "   WHERE ce.inviter_id = u.id AND ce.removed_at IS NULL AND h.planning_status = 'accepted') AS entries"
                    " FROM users u WHERE u.role = ANY(:roles) ORDER BY lower(u.name), u.id"
                ),
                {"roles": list(CIRCLE_ROLES)},
            ).all()
            out = []
            for r in rows:
                if not (may_propose(r.id) or (not r.active and (r.accepted or r.entries))):
                    continue
                proposed = conn.execute(
                    sa.text(
                        "SELECT count(*) FROM proposals pr JOIN households h ON h.id = pr.household_id"
                        " WHERE pr.proposer_id = :id AND pr.withdrawn_at IS NULL AND h.planning_status = 'proposed'"
                    ),
                    {"id": r.id},
                ).scalar()
                found = effective_quota(conn, r.id)
                out.append({
                    "id": str(r.id), "name": r.name, "role": r.role, "active": r.active,
                    "quota": found["quota"] if found else None, "used": proposed + r.accepted,
                    "circle_size": self._circle_size(conn, r.id),
                })
        return {"people": out}

    @staticmethod
    def _circle_size(conn, person_id) -> int:
        clause, params = Reach(circle_of=person_id).clause("h")
        return conn.execute(sa.text(f"SELECT count(*) FROM households h WHERE h.removed_at IS NULL AND {clause}"), params).scalar()

    def view(self, person_id: uuid.UUID) -> dict:
        """One person's Circle: each Household with its reasons, who it is accepted under, and the live entry (if any)."""
        with self._engine.connect() as conn:
            return self._view(conn, person_id)

    def _view(self, conn, person_id) -> dict:
        person = self._person(conn, person_id)
        reach = Reach(circle_of=person_id)
        clause, params = reach.clause("h")
        reasons, reason_params = reach.reasons("h")
        rows = conn.execute(
            sa.text(
                "SELECT h.id, h.name, h.default_side, h.proposer_id, pu.name AS proposer_name,"
                " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL) AS guest_count,"
                f" {reasons} AS reasons,"
                " (SELECT ce.kind FROM circle_entries ce WHERE ce.household_id = h.id AND ce.inviter_id = :reach_user"
                "  AND ce.removed_at IS NULL) AS entry"
                " FROM households h LEFT JOIN users pu ON pu.id = h.proposer_id"
                f" WHERE h.removed_at IS NULL AND {clause} ORDER BY lower(h.name), h.id"
            ),
            {**params, **reason_params},
        ).all()
        return {
            "person": {"id": str(person.id), "name": person.name, "role": person.role, "active": person.active},
            "households": [
                {
                    "id": str(r.id), "name": r.name, "default_side": r.default_side, "guest_count": r.guest_count,
                    "reasons": list(r.reasons), "entry": r.entry,
                    "proposer": {"id": str(r.proposer_id), "name": r.proposer_name} if r.proposer_id else None,
                }
                for r in rows
            ],
        }

    # --- writes ---------------------------------------------------------------------------------

    def add(self, actor_id, person_id: uuid.UUID, body: dict) -> dict:
        household_id = self._household_field(body)
        with self._engine.begin() as conn:
            self._person(conn, person_id, lock=True, active=True)
            self._accepted(conn, household_id)
            self._refuse_if_in_circle(conn, person_id, household_id)
            self._insert(conn, actor_id, person_id, household_id, "added")
            Planning._history(conn, household_id, "circle_added", actor_id, [person_id], None, self._clock())
            return self._view(conn, person_id)

    def mark_own(self, actor_id, person_id: uuid.UUID, body: dict) -> dict:
        household_id = self._household_field(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._person(conn, person_id, lock=True, active=True)
            self._accepted(conn, household_id)
            live = conn.execute(
                sa.text("SELECT id, household_id, kind FROM circle_entries WHERE inviter_id = :p AND removed_at IS NULL AND (kind = 'own' OR household_id = :h)"),
                {"p": person_id, "h": household_id},
            ).all()
            if any(e.kind == "own" and e.household_id == household_id for e in live):
                raise Conflict("already_own")
            for entry in live:  # the old Own Household, and an entry for this Household that becomes the Own one
                self._end(conn, entry.id, actor_id, now)
                if entry.kind == "own":
                    Planning._history(conn, entry.household_id, "circle_removed", actor_id, [person_id], None, now)
            self._insert(conn, actor_id, person_id, household_id, "own")
            Planning._history(conn, household_id, "own_household_marked", actor_id, [person_id], None, now)
            return self._view(conn, person_id)

    def remove(self, actor_id, person_id: uuid.UUID, household_id: uuid.UUID) -> dict:
        now = self._clock()
        with self._engine.begin() as conn:
            self._person(conn, person_id, lock=True)
            entry = conn.execute(
                sa.text("SELECT id FROM circle_entries WHERE inviter_id = :p AND household_id = :h AND removed_at IS NULL"),
                {"p": person_id, "h": household_id},
            ).one_or_none()
            if entry is None:
                accepted_under = conn.execute(
                    sa.text("SELECT 1 FROM households h WHERE h.id = :h AND h.proposer_id = :p AND " + _ACCEPTED),
                    {"h": household_id, "p": person_id},
                ).first()
                if accepted_under is not None:  # in the Circle only because it is accepted under them: change the Proposer
                    raise Conflict("not_an_entry")
                raise NotFound
            self._end(conn, entry.id, actor_id, now)
            Planning._history(conn, household_id, "circle_removed", actor_id, [person_id], None, now)
            return self._view(conn, person_id)

    def change_proposer(self, actor_id, household_id: uuid.UUID, body: dict, may_propose: Callable[[uuid.UUID], bool]) -> dict:
        raw = body.get("proposer_id") if isinstance(body, dict) else None
        if raw is None:
            raise Invalid({"proposer_id": "required"})
        chosen = _uuid(raw)
        now = self._clock()
        with self._engine.begin() as conn:
            row = conn.execute(
                sa.text(f"SELECT h.proposer_id FROM households h WHERE h.id = :h AND {_ACCEPTED} FOR UPDATE"), {"h": household_id}
            ).one_or_none()
            if row is None:
                raise NotFound
            person = conn.execute(sa.text("SELECT id, name, active FROM users WHERE id = :id"), {"id": chosen}).one_or_none() if chosen else None
            if person is None or not person.active or not may_propose(person.id):
                raise Invalid({"proposer_id": "not_a_proposer"})
            if row.proposer_id == person.id:
                raise Conflict("already_proposer")
            check_quota(conn, person.id, 1, own=person.id == actor_id)
            conn.execute(
                sa.text("UPDATE households SET proposer_id = :p, updated_at = :now WHERE id = :h"),
                {"p": person.id, "now": now, "h": household_id},
            )
            Planning._history(conn, household_id, "proposer_changed", actor_id, [row.proposer_id, person.id], None, now)
            return {"proposer": {"id": str(person.id), "name": person.name}, "previous": str(row.proposer_id) if row.proposer_id else None}

    # --- internals ------------------------------------------------------------------------------

    @staticmethod
    def _household_field(body) -> uuid.UUID:
        raw = body.get("household_id") if isinstance(body, dict) else None
        if raw is None:
            raise Invalid({"household_id": "required"})
        found = _uuid(raw)
        if found is None:
            raise NotFound
        return found

    @staticmethod
    def _person(conn, person_id, lock: bool = False, active: bool = False):
        """The person whose Circle it is: NotFound unless they have one (not a Coordinator); locks the row
        so two changes to one Circle queue. `active`: also `409 person_inactive` for a deactivated one."""
        row = conn.execute(
            sa.text("SELECT id, name, role, active FROM users WHERE id = :id AND role = ANY(:roles)" + (" FOR UPDATE" if lock else "")),
            {"id": person_id, "roles": list(CIRCLE_ROLES)},
        ).one_or_none()
        if row is None:
            raise NotFound
        if active and not row.active:
            raise Conflict("person_inactive")
        return row

    @staticmethod
    def _accepted(conn, household_id) -> None:
        found = conn.execute(sa.text(f"SELECT 1 FROM households h WHERE h.id = :h AND {_ACCEPTED}"), {"h": household_id}).first()
        if found is None:
            raise NotFound

    @staticmethod
    def _refuse_if_in_circle(conn, person_id, household_id) -> None:
        clause, params = Reach(circle_of=person_id).clause("h")
        if conn.execute(sa.text(f"SELECT 1 FROM households h WHERE h.id = :h AND {clause}"), {"h": household_id, **params}).first():
            raise Conflict("already_in_circle")

    def _insert(self, conn, actor_id, person_id, household_id, kind: str) -> None:
        conn.execute(
            sa.text(
                "INSERT INTO circle_entries (id, inviter_id, household_id, kind, added_by, added_at)"
                " VALUES (:id, :p, :h, :kind, :by, :now)"
            ),
            {"id": uuid.uuid4(), "p": person_id, "h": household_id, "kind": kind, "by": actor_id, "now": self._clock()},
        )

    @staticmethod
    def _end(conn, entry_id, actor_id, now) -> None:
        conn.execute(
            sa.text("UPDATE circle_entries SET removed_at = :now, removed_by = :by WHERE id = :id"),
            {"now": now, "by": actor_id, "id": entry_id},
        )
