"""Invitations (Spec 3.3): who is asked to which Ceremony. The only writer of the Invitation tables,
and the **Invitation resolver**, the one answer every later feature asks.

    invitations = Invitations(engine, clock).within(reach)
    invitations.view(household_id)                          -> every Ceremony, invited or not, per Guest
    invitations.invite(actor_id, household_id, body)        -> (view, created: bool)
    invitations.end(actor_id, household_id, ceremony_id, body) -> view

The resolver (read-only, in-process, on the caller's connection; nothing is cached):

    invited_ceremonies(conn, guest_id)     -> [{"ceremony_id", "source"}] in programme order
    household_invitations(conn, household_id) -> per listed Ceremony: invited?, the Invitation, per Guest
    invited_guests(ceremony_id)            -> (SQL, params) with columns guest_id, household_id, source
    invited_households(ceremony_id)        -> (SQL, params) with column household_id

`invited_guests` and `invited_households` are queries to join (never lists to filter afterwards):
join `households h ON h.id = x.household_id` and the caller's `Reach.clause("h")` for reach.

**The rule** (#169; Exclusions and Individual Invitations extend it in #171 and #172): a Guest is
invited to a Ceremony when their Household holds a live Household Invitation to it. Only accepted,
not-removed Households, not-removed Guests and Ceremonies Spec 3.1 still lists count. A Guest added
later, by staff or by the Household itself (origin `household`, Spec 4.3), is therefore invited at
once: there is no inheritance step. `source` is `household`.

Writes run in one transaction with one Household history entry each (`invitation_added`,
`invitation_ended`, with the Ceremony's id and name). Errors are the Households module's:
`NotFound` (a Household outside reach, removed or not accepted; an unknown or removed Ceremony),
`Invalid` (per field, no submitted value), `Conflict` (`not_invited`). Nothing here logs: the route
layer logs ids only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from .access import Reach
from .households import HOWS, Conflict, Households, Invalid, NotFound

INVITATION_HOWS = ("app", "bulk", "default_invitation", "bulk_import")  # how a Household Invitation was made

_VALID_HOUSEHOLD = "h.removed_at IS NULL AND h.planning_status = 'accepted'"

# Live Household Invitations that count: accepted, not-removed Household; listed Ceremony.
HOUSEHOLD_LEVEL_SQL = (
    "SELECT hi.id AS invitation_id, hi.household_id, hi.ceremony_id"
    " FROM household_invitations hi"
    f" JOIN households h ON h.id = hi.household_id AND {_VALID_HOUSEHOLD}"
    " JOIN ceremonies c ON c.id = hi.ceremony_id AND c.removed_at IS NULL"
    " WHERE hi.ended_at IS NULL"
)

# The rule, as one query of (guest_id, household_id, ceremony_id, source). Every form reads this.
INVITED_SQL = (
    "SELECT g.id AS guest_id, g.household_id, hl.ceremony_id, 'household' AS source"
    f" FROM ({HOUSEHOLD_LEVEL_SQL}) hl"
    " JOIN guests g ON g.household_id = hl.household_id AND g.removed_at IS NULL"
)


def invited_guests(ceremony_id: uuid.UUID) -> tuple[str, dict]:
    """The Guests invited to this Ceremony, as a query to join: columns guest_id, household_id, source."""
    return (
        f"SELECT i.guest_id, i.household_id, i.source FROM ({INVITED_SQL}) i WHERE i.ceremony_id = :inv_ceremony",
        {"inv_ceremony": ceremony_id},
    )


def invited_households(ceremony_id: uuid.UUID) -> tuple[str, dict]:
    """The Households invited to this Ceremony (by Household Invitation, or with an invited Guest), as a
    query to join: column household_id."""
    return (
        f"SELECT hl.household_id FROM ({HOUSEHOLD_LEVEL_SQL}) hl WHERE hl.ceremony_id = :inv_ceremony"
        f" UNION SELECT i.household_id FROM ({INVITED_SQL}) i WHERE i.ceremony_id = :inv_ceremony",
        {"inv_ceremony": ceremony_id},
    )


def invited_ceremonies(conn: sa.Connection, guest_id: uuid.UUID) -> list[dict]:
    """The Ceremonies this Guest is invited to, in programme order, each with its source."""
    rows = conn.execute(
        sa.text(
            f"SELECT i.ceremony_id, i.source FROM ({INVITED_SQL}) i JOIN ceremonies c ON c.id = i.ceremony_id"
            " WHERE i.guest_id = :guest ORDER BY c.date NULLS LAST, c.start_time NULLS LAST, c.created_at, c.name, c.id"
        ),
        {"guest": guest_id},
    ).all()
    return [{"ceremony_id": r.ceremony_id, "source": r.source} for r in rows]


def household_invitations(conn: sa.Connection, household_id: uuid.UUID) -> list[dict]:
    """Per Ceremony Spec 3.1 lists (programme order): whether the Household is invited, its live
    Invitation (how, when, by whom) and, per live Guest, whether they are invited and why."""
    ceremonies = conn.execute(
        sa.text(
            "SELECT c.id, c.name, c.kind, c.city, c.date, c.start_time FROM ceremonies c WHERE c.removed_at IS NULL"
            " ORDER BY c.date NULLS LAST, c.start_time NULLS LAST, c.created_at, c.name, c.id"
        )
    ).all()
    live = {
        r.ceremony_id: r
        for r in conn.execute(
            sa.text(
                "SELECT hl.ceremony_id, hi.how, hi.created_at, hi.created_by, u.name AS by_name"
                f" FROM ({HOUSEHOLD_LEVEL_SQL}) hl JOIN household_invitations hi ON hi.id = hl.invitation_id"
                " LEFT JOIN users u ON u.id = hi.created_by WHERE hl.household_id = :h"
            ),
            {"h": household_id},
        )
    }
    guests = conn.execute(
        sa.text("SELECT id, name FROM guests WHERE household_id = :h AND removed_at IS NULL ORDER BY lower(name), id"),
        {"h": household_id},
    ).all()
    invited: dict[tuple, str] = {
        (r.guest_id, r.ceremony_id): r.source
        for r in conn.execute(sa.text(f"SELECT i.guest_id, i.ceremony_id, i.source FROM ({INVITED_SQL}) i WHERE i.household_id = :h"), {"h": household_id})
    }
    out = []
    for c in ceremonies:
        inv = live.get(c.id)
        out.append(
            {
                "ceremony_id": c.id,
                "ceremony": {
                    "id": str(c.id), "name": c.name, "kind": c.kind, "city": c.city,
                    "date": c.date.isoformat() if c.date else None,
                    "start_time": c.start_time.strftime("%H:%M") if c.start_time else None,
                },
                "invited": inv is not None,
                "invitation": None if inv is None else {
                    "how": inv.how, "at": inv.created_at.isoformat(),
                    "by": {"id": str(inv.created_by), "name": inv.by_name} if inv.created_by else None,
                },
                "guests": [
                    {"id": g.id, "name": g.name, "invited": (g.id, c.id) in invited, "source": invited.get((g.id, c.id))}
                    for g in guests
                ],
            }
        )
    return out


def _parse_uuid(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if isinstance(value, str) else None
    except ValueError:
        return None


class Invitations:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime], reach: Reach | None = None):
        self._engine = engine
        self._clock = clock
        self._reach = reach or Reach(every=True)

    def within(self, reach: Reach) -> Invitations:
        return Invitations(self._engine, self._clock, reach)

    # --- reads -----------------------------------------------------------------------------------

    def view(self, household_id: uuid.UUID) -> dict:
        """The Invitations section of one Household within reach (NotFound otherwise)."""
        with self._engine.connect() as conn:
            self._find(conn, household_id)
            return self._shape(conn, household_id)

    # --- writes ----------------------------------------------------------------------------------

    def invite(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Invite the whole Household to a Ceremony. Already live: nothing is written, `created` False."""
        errors: dict[str, str] = {}
        raw = body.get("ceremony_id")
        if raw is None:
            errors["ceremony_id"] = "required"
        elif not isinstance(raw, str):
            errors["ceremony_id"] = "invalid_ceremony_id"
        how = body.get("how", "app")
        if how not in HOWS:
            errors["how"] = "invalid_how"
        if errors:
            raise Invalid(errors)
        ceremony_id = _parse_uuid(raw)
        if ceremony_id is None:
            raise NotFound
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            exists = conn.execute(
                sa.text("SELECT 1 FROM household_invitations WHERE household_id = :h AND ceremony_id = :c AND ended_at IS NULL"),
                {"h": household_id, "c": ceremony_id},
            ).first()
            if exists is None:
                conn.execute(
                    sa.text(
                        "INSERT INTO household_invitations (id, household_id, ceremony_id, how, created_by, created_at)"
                        " VALUES (:id, :h, :c, 'app', :actor, :now)"
                    ),
                    {"id": uuid.uuid4(), "h": household_id, "c": ceremony_id, "actor": actor_id, "now": now},
                )
                Households._record(
                    conn, household_id, actor_id, how, "invitation_added",
                    {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name], "invited_how": [None, "app"]}, now,
                )
            return self._shape(conn, household_id), exists is None

    def end(self, actor_id: uuid.UUID, household_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> dict:
        """End the live Household Invitation to this Ceremony (`Conflict("not_invited")` if none)."""
        how = body.get("how", "app")
        if how not in HOWS:
            raise Invalid({"how": "invalid_how"})
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            ended = conn.execute(
                sa.text(
                    "UPDATE household_invitations SET ended_at = :now, ended_by = :actor"
                    " WHERE household_id = :h AND ceremony_id = :c AND ended_at IS NULL RETURNING id"
                ),
                {"h": household_id, "c": ceremony_id, "now": now, "actor": actor_id},
            ).first()
            if ended is None:
                raise Conflict("not_invited")
            Households._record(
                conn, household_id, actor_id, how, "invitation_ended",
                {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None]}, now,
            )
            return self._shape(conn, household_id)

    # --- internals -------------------------------------------------------------------------------

    def _find(self, conn: sa.Connection, household_id: uuid.UUID, lock: bool = False) -> None:
        """The Household, within reach (accepted) and, for a write, not removed and locked; else NotFound."""
        reach_sql, params = self._reach.clause("h")
        live = " AND h.removed_at IS NULL FOR UPDATE" if lock else ""
        found = conn.execute(
            sa.text(f"SELECT 1 FROM households h WHERE h.id = :id AND {reach_sql}{live}"), {"id": household_id, **params}
        ).first()
        if found is None:
            raise NotFound

    @staticmethod
    def _ceremony_name(conn: sa.Connection, ceremony_id: uuid.UUID) -> str:
        name = conn.execute(
            sa.text("SELECT name FROM ceremonies WHERE id = :c AND removed_at IS NULL"), {"c": ceremony_id}
        ).scalar()
        if name is None:
            raise NotFound
        return name

    @staticmethod
    def _shape(conn: sa.Connection, household_id: uuid.UUID) -> dict:
        return {
            "household_id": str(household_id),
            "ceremonies": [
                {
                    "ceremony": c["ceremony"],
                    "invited": c["invited"],
                    "invitation": c["invitation"],
                    "guests": [{**g, "id": str(g["id"])} for g in c["guests"]],
                }
                for c in household_invitations(conn, household_id)
            ],
        }
