"""The Inviter's Circle and Contact correction (Spec 2.2, #130).

My Circle lists the Households in a person's reach for Fix Contacts (their Circle: for now the
Households accepted under them; #131 adds Own Household and added by an Admin, a holder of Reach
every Household sees every one), each with the reasons it is there. The Circle Household view is a
small, explicit allow-list: name, Contacts, Preferred Channel and Language, Guests' names and Sides.
Never bookings, costs, ID Proofs, ages, diet, access needs or staff notes. Later specs add their
columns (Dispatch status, RSVP status, Ceremony Updates) to `_LIST` and `_VIEW` through the same
reach check: every query here joins `Reach.clause()`, nothing is filtered afterwards.

A Contact fixed, added or removed here is done by Spec 2.1's Contact rules (`Households`, whose
`correction=True` also stores it in `contact_corrections` in the same transaction). Admins and the
Super Admin read that record on the Household (`corrections`). It holds the personal values, so it
is shown through the access check only and never written to a log line (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from .access import Reach
from .dispatch import Dispatches, status_condition
from .households import BOUNCING_SQL, Households, NotFound

_LIST = (
    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel,"
    " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL) AS guest_count,"
    " " + BOUNCING_SQL + " AS bouncing_email,"
    " {reasons} AS reasons{status}"
    " FROM households h{join} WHERE h.removed_at IS NULL AND {reach}{filter}"
    " ORDER BY lower(h.name), h.id LIMIT :limit OFFSET :offset"
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class Circle:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock
        self._households = Households(engine, clock)

    # --- reads ----------------------------------------------------------------------------------

    def list(
        self, reach: Reach, limit: int = 100, offset: int = 0,
        status_reach: Reach | None = None, invitation_status: str | None = None,
    ) -> dict:
        """Every Household in `reach` with why it is there, by name; paged. With `status_reach` (Send to
        Circle's, Spec 4.4) each carries its `invitation_status`, and `invitation_status` filters on it."""
        reach_sql, reach_params = reach.clause("h")
        reasons_sql, reasons_params = reach.reasons("h")
        params = {**reach_params, **reasons_params, "limit": max(1, min(limit, 200)), "offset": max(0, offset)}
        status = join = only = ""
        with self._engine.connect() as conn:
            if status_reach is not None:
                status_sql, status_params = Dispatches(self._engine, self._clock).status_query(conn, status_reach)
                join = f" LEFT JOIN ({status_sql}) st ON st.household_id = h.id"
                status = ", st.status AS invitation_status, st.mode AS invitation_mode"
                params.update(status_params)
                if invitation_status is not None:
                    only = f" AND {status_condition(invitation_status)}"
                    params["invitation_status"] = invitation_status
            rows = conn.execute(
                sa.text(_LIST.format(reasons=reasons_sql, reach=reach_sql, status=status, join=join, filter=only)), params
            ).all()
        return {
            "households": [
                {
                    "id": str(r.id), "name": r.name, "default_side": r.default_side, "guest_count": r.guest_count,
                    "preferred_language": r.preferred_language, "preferred_channel": r.preferred_channel,
                    "reasons": list(r.reasons), "bouncing_email": r.bouncing_email,
                    **(
                        {"invitation_status": {"status": r.invitation_status, "mode": r.invitation_mode}}
                        if status_reach is not None and r.invitation_status is not None else {}
                    ),
                }
                for r in rows
            ]
        }

    def view(self, reach: Reach, household_id: uuid.UUID) -> dict | None:
        """One Household in `reach`: name, Contacts, Preferred Channel and Language, Guests' names and Sides."""
        reach_sql, reach_params = reach.clause("h")
        reasons_sql, reasons_params = reach.reasons("h")
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(f"SELECT {reasons_sql} AS reasons FROM households h WHERE h.id = :id AND h.removed_at IS NULL AND {reach_sql}"),
                {"id": household_id, **reach_params, **reasons_params},
            ).one_or_none()
        if row is None:
            return None
        household = self._households.within(reach).get(household_id)
        if household is None:
            return None
        return {
            "id": household["id"],
            "name": household["name"],
            "default_side": household["default_side"],
            "preferred_language": household["preferred_language"],
            "preferred_channel": household["preferred_channel"],
            "reasons": list(row.reasons),
            "guests": [{"id": g["id"], "name": g["name"], "side": g["side"]} for g in household["guests"]],
            "contacts": [
                {k: c[k] for k in ("id", "kind", "value", "apps", "address_lines", "city", "postal_code", "country", "owner_guest_id", "shared_with", "bounce_state")}
                for c in household["contacts"]
            ],
        }

    def corrections(self, reach: Reach, household_id: uuid.UUID, limit: int = 50, offset: int = 0) -> dict:
        """The Contact correction record of a Household in `reach`, newest first (Admins and the Super Admin)."""
        reach_sql, reach_params = reach.clause("h")
        with self._engine.connect() as conn:
            if conn.execute(sa.text(f"SELECT 1 FROM households h WHERE h.id = :id AND {reach_sql}"), {"id": household_id, **reach_params}).first() is None:
                raise NotFound
            rows = conn.execute(
                sa.text(
                    "SELECT cc.id, cc.contact_id, cc.kind, cc.action, cc.actor_id, u.name AS actor_name, cc.old_value, cc.new_value, cc.at"
                    " FROM contact_corrections cc JOIN users u ON u.id = cc.actor_id"
                    " WHERE cc.household_id = :id ORDER BY cc.seq DESC LIMIT :limit OFFSET :offset"
                ),
                {"id": household_id, "limit": max(1, min(limit, 200)), "offset": max(0, offset)},
            ).all()
        return {
            "corrections": [
                {
                    "id": str(r.id), "contact_id": str(r.contact_id), "kind": r.kind, "action": r.action,
                    "by": {"id": str(r.actor_id), "name": r.actor_name}, "old": r.old_value, "new": r.new_value, "at": _iso(r.at),
                }
                for r in rows
            ]
        }

    # --- Contact correction (Spec 2.1's rules, recorded) -----------------------------------------

    def add_contact(self, reach: Reach, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> dict:
        self._open(reach, household_id)
        added = self._households.within(reach).add_contact(actor_id, household_id, body, correction=True)
        return {**self._view(reach, household_id), "contact": added["contact"]}

    def update_contact(self, reach: Reach, actor_id: uuid.UUID, household_id: uuid.UUID, contact_id: uuid.UUID, body: dict) -> dict:
        self._open(reach, household_id)
        self._households.within(reach).update_contact(actor_id, household_id, contact_id, body, correction=True)
        return self._view(reach, household_id)

    def remove_contact(self, reach: Reach, actor_id: uuid.UUID, household_id: uuid.UUID, contact_id: uuid.UUID, body: dict) -> dict:
        self._open(reach, household_id)
        self._households.within(reach).remove_contact(actor_id, household_id, contact_id, body, correction=True)
        return self._view(reach, household_id)

    def _open(self, reach: Reach, household_id: uuid.UUID) -> None:
        """Only a Household that My Circle lists can be corrected: list results equal what can be opened."""
        if self.view(reach, household_id) is None:
            raise NotFound

    def _view(self, reach: Reach, household_id: uuid.UUID) -> dict:
        view = self.view(reach, household_id)
        if view is None:
            raise NotFound
        return view
