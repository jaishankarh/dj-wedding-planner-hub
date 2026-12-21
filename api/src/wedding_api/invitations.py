"""Invitations (Spec 3.3): who is asked to which Ceremony. The only writer of the Invitation tables,
and the **Invitation resolver**, the one answer every later feature asks.

    invitations = Invitations(engine, clock).within(reach)
    invitations.view(household_id)                          -> every Ceremony, invited or not, per Guest
    invitations.invite(actor_id, household_id, body)        -> (view, created: bool)
    invitations.end(actor_id, household_id, ceremony_id, body) -> view (its Exclusions end too)
    invitations.exclude(actor_id, household_id, ceremony_id, body)   -> (view, created: bool)  (#171)
    invitations.end_exclusion(actor_id, household_id, ceremony_id, guest_id, body) -> view
    invitations.review(actor_id, household_id, guest_id, body)        -> view: clears "added after the Invitation"
    invitations.invite_guest(actor_id, household_id, guest_id, body)  -> (view, created: bool)  (#172)
    invitations.end_guest(actor_id, household_id, guest_id, ceremony_id, body) -> view

The resolver (read-only, in-process, on the caller's connection; nothing is cached):

    invited_ceremonies(conn, guest_id)     -> [{"ceremony_id", "source"}] in programme order
    household_invitations(conn, household_id) -> per listed Ceremony: invited?, the Invitation, per Guest
    invited_guests(ceremony_id)            -> (SQL, params) with columns guest_id, household_id, source
    invited_households(ceremony_id)        -> (SQL, params) with column household_id

`invited_guests` and `invited_households` are queries to join (never lists to filter afterwards):
join `households h ON h.id = x.household_id` and the caller's `Reach.clause("h")` for reach.

**The rule** (#169, #171, #172): a Guest is invited to a Ceremony when (their Household holds a
live Household Invitation to it **and** they have no live Exclusion from that Invitation) **or** they
hold a live Individual Invitation to it. Only accepted,
not-removed Households, not-removed Guests and Ceremonies Spec 3.1 still lists count. A Guest added
later, by staff or by the Household itself (origin `household`, Spec 4.3), is therefore invited at
once: there is no inheritance step, and never through anyone's Individual Invitation (those name
one Guest). `source` is `individual` where the Guest holds a live Individual Invitation (even when
the Household Invitation also covers them: "also covered"), else `household`.

**One reason per Guest per Ceremony** at creation (#172): an Individual Invitation is refused where
the Household Invitation already covers the Guest (`already_invited`) or the Guest is Excluded
(`excluded`); an Exclusion is refused for a Guest with an Individual Invitation
(`individually_invited`). An Individual Invitation made before its Household was invited stays.

**Exclusions** (#171): an Exclusion needs a live Household Invitation (`not_invited`), may not leave
the Household with no invited Guest (`all_excluded`: end the Household Invitation instead), and
ends with its Household Invitation, so re-inviting starts clean. **Added after the Invitation** is
worked out on read: a live Guest created after a live Household Invitation that has at least one live
Exclusion, not excluded themselves and not yet reviewed (`invitation_reviews`).

Writes run in one transaction with one Household history entry each (`invitation_added`,
`invitation_ended` (with `exclusions_ended`), `exclusion_added`, `exclusion_ended`,
`invitation_reviewed`, `individual_invitation_added`, `individual_invitation_ended`; the Ceremony's id and name, and the Guest's id in its column). Errors are the
Households module's: `NotFound` (a Household outside reach, removed or not accepted; an unknown or
removed Ceremony; a Guest not live in this Household), `Invalid` (per field, no submitted value),
`Conflict` (`not_invited`, `all_excluded`, `not_excluded`, `not_flagged`, `already_invited`,
`excluded`, `individually_invited`). Nothing here logs: the
route layer logs ids only (ADR-021).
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

# Live Individual Invitations that count: not-removed Guest of an accepted, not-removed Household; listed Ceremony.
INDIVIDUAL_SQL = (
    "SELECT ii.id AS individual_id, g.id AS guest_id, g.household_id, ii.ceremony_id"
    " FROM individual_invitations ii"
    " JOIN guests g ON g.id = ii.guest_id AND g.removed_at IS NULL"
    f" JOIN households h ON h.id = g.household_id AND {_VALID_HOUSEHOLD}"
    " JOIN ceremonies c ON c.id = ii.ceremony_id AND c.removed_at IS NULL"
    " WHERE ii.ended_at IS NULL"
)

# Covered by the Household Invitation: (guest_id, household_id, ceremony_id), Household invited and not Excluded.
COVERED_SQL = (
    "SELECT g.id AS guest_id, g.household_id, hl.ceremony_id"
    f" FROM ({HOUSEHOLD_LEVEL_SQL}) hl"
    " JOIN guests g ON g.household_id = hl.household_id AND g.removed_at IS NULL"
    " WHERE NOT EXISTS (SELECT 1 FROM invitation_exclusions x"
    " WHERE x.household_invitation_id = hl.invitation_id AND x.guest_id = g.id AND x.ended_at IS NULL)"
)

# The rule, as one query of (guest_id, household_id, ceremony_id, source), one row per Guest and
# Ceremony. Every form reads this.
INVITED_SQL = (
    f"SELECT ind.guest_id, ind.household_id, ind.ceremony_id, 'individual' AS source FROM ({INDIVIDUAL_SQL}) ind"
    f" UNION ALL SELECT cov.guest_id, cov.household_id, cov.ceremony_id, 'household' AS source FROM ({COVERED_SQL}) cov"
    f" WHERE NOT EXISTS (SELECT 1 FROM ({INDIVIDUAL_SQL}) ind2 WHERE ind2.guest_id = cov.guest_id AND ind2.ceremony_id = cov.ceremony_id)"
)

# Per live Guest of a Household with a counted Household Invitation: excluded? added after the Invitation?
FLAGS_SQL = (
    "SELECT hl.ceremony_id, g.id AS guest_id,"
    " EXISTS (SELECT 1 FROM invitation_exclusions x WHERE x.household_invitation_id = hl.invitation_id"
    " AND x.guest_id = g.id AND x.ended_at IS NULL) AS excluded,"
    " (g.created_at > hi.created_at"
    " AND EXISTS (SELECT 1 FROM invitation_exclusions ax WHERE ax.household_invitation_id = hl.invitation_id AND ax.ended_at IS NULL)"
    " AND NOT EXISTS (SELECT 1 FROM invitation_exclusions gx WHERE gx.household_invitation_id = hl.invitation_id"
    " AND gx.guest_id = g.id AND gx.ended_at IS NULL)"
    " AND NOT EXISTS (SELECT 1 FROM invitation_reviews r WHERE r.household_invitation_id = hl.invitation_id AND r.guest_id = g.id))"
    " AS added_after_invitation"
    f" FROM ({HOUSEHOLD_LEVEL_SQL}) hl JOIN household_invitations hi ON hi.id = hl.invitation_id"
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
    flags = {
        (r.guest_id, r.ceremony_id): r
        for r in conn.execute(sa.text(f"SELECT f.* FROM ({FLAGS_SQL}) f JOIN guests fg ON fg.id = f.guest_id WHERE fg.household_id = :h"), {"h": household_id})
    }
    individual = {(r.guest_id, r.ceremony_id) for r in conn.execute(sa.text(f"SELECT i.guest_id, i.ceremony_id FROM ({INDIVIDUAL_SQL}) i WHERE i.household_id = :h"), {"h": household_id})}
    covered = {(r.guest_id, r.ceremony_id) for r in conn.execute(sa.text(f"SELECT c.guest_id, c.ceremony_id FROM ({COVERED_SQL}) c WHERE c.household_id = :h"), {"h": household_id})}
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
                    {
                        "id": g.id, "name": g.name, "invited": (g.id, c.id) in invited, "source": invited.get((g.id, c.id)),
                        "excluded": bool(flags.get((g.id, c.id)) and flags[(g.id, c.id)].excluded),
                        "added_after_invitation": bool(flags.get((g.id, c.id)) and flags[(g.id, c.id)].added_after_invitation),
                        "individually_invited": (g.id, c.id) in individual,
                        "also_covered": (g.id, c.id) in individual and (g.id, c.id) in covered,
                    }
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
        ceremony_id, how = self._id_field(body, "ceremony_id"), body.get("how", "app")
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
        """End the live Household Invitation to this Ceremony and its Exclusions (`Conflict("not_invited")` if none)."""
        how = self._how(body)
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
            exclusions = conn.execute(
                sa.text(
                    "UPDATE invitation_exclusions SET ended_at = :now, ended_by = :actor"
                    " WHERE household_invitation_id = :i AND ended_at IS NULL"
                ),
                {"i": ended.id, "now": now, "actor": actor_id},
            ).rowcount
            changes = {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None]}
            if exclusions:
                changes["exclusions_ended"] = [None, exclusions]
            Households._record(conn, household_id, actor_id, how, "invitation_ended", changes, now)
            return self._shape(conn, household_id)

    def exclude(self, actor_id: uuid.UUID, household_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Leave one Guest out of the Household Invitation to this Ceremony. Already excluded: nothing written."""
        how, guest_id = self._how(body), self._id_field(body, "guest_id")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            invitation = self._live_invitation(conn, household_id, ceremony_id)
            if invitation is None:
                raise Conflict("not_invited")
            live = conn.execute(
                sa.text("SELECT 1 FROM invitation_exclusions WHERE household_invitation_id = :i AND guest_id = :g AND ended_at IS NULL"),
                {"i": invitation, "g": guest_id},
            ).first()
            if live is not None:
                return self._shape(conn, household_id), False
            if self._individual(conn, guest_id, ceremony_id) is not None:
                raise Conflict("individually_invited")
            others = conn.execute(
                sa.text(
                    "SELECT count(*) FROM guests g WHERE g.household_id = :h AND g.removed_at IS NULL AND g.id <> :g"
                    " AND NOT EXISTS (SELECT 1 FROM invitation_exclusions x WHERE x.household_invitation_id = :i"
                    " AND x.guest_id = g.id AND x.ended_at IS NULL)"
                ),
                {"h": household_id, "g": guest_id, "i": invitation},
            ).scalar_one()
            if others == 0:
                raise Conflict("all_excluded")
            conn.execute(
                sa.text(
                    "INSERT INTO invitation_exclusions (id, household_invitation_id, guest_id, created_by, created_at)"
                    " VALUES (:id, :i, :g, :actor, :now)"
                ),
                {"id": uuid.uuid4(), "i": invitation, "g": guest_id, "actor": actor_id, "now": now},
            )
            Households._record(
                conn, household_id, actor_id, how, "exclusion_added",
                {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name], "excluded": [False, True]}, now, guest_id=guest_id,
            )
            return self._shape(conn, household_id), True

    def end_exclusion(self, actor_id: uuid.UUID, household_id: uuid.UUID, ceremony_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        """End one Guest's live Exclusion from this Ceremony (`Conflict("not_excluded")` if none)."""
        how = self._how(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            ended = conn.execute(
                sa.text(
                    "UPDATE invitation_exclusions x SET ended_at = :now, ended_by = :actor FROM household_invitations hi"
                    " WHERE hi.id = x.household_invitation_id AND hi.household_id = :h AND hi.ceremony_id = :c"
                    " AND hi.ended_at IS NULL AND x.guest_id = :g AND x.ended_at IS NULL RETURNING x.id"
                ),
                {"h": household_id, "c": ceremony_id, "g": guest_id, "now": now, "actor": actor_id},
            ).first()
            if ended is None:
                raise Conflict("not_excluded")
            Households._record(
                conn, household_id, actor_id, how, "exclusion_ended",
                {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None], "excluded": [True, False]}, now, guest_id=guest_id,
            )
            return self._shape(conn, household_id)

    def review(self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        """Clear "added after the Invitation" for this Guest and Ceremony (`Conflict("not_flagged")` if not shown)."""
        how, ceremony_id = self._how(body), self._id_field(body, "ceremony_id")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            flagged = conn.execute(
                sa.text(f"SELECT f.added_after_invitation FROM ({FLAGS_SQL}) f WHERE f.guest_id = :g AND f.ceremony_id = :c"),
                {"g": guest_id, "c": ceremony_id},
            ).scalar()
            if not flagged:
                raise Conflict("not_flagged")
            conn.execute(
                sa.text(
                    "INSERT INTO invitation_reviews (id, household_invitation_id, guest_id, reviewed_by, reviewed_at)"
                    " VALUES (:id, :i, :g, :actor, :now)"
                ),
                {"id": uuid.uuid4(), "i": self._live_invitation(conn, household_id, ceremony_id), "g": guest_id, "actor": actor_id, "now": now},
            )
            Households._record(
                conn, household_id, actor_id, how, "invitation_reviewed",
                {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name]}, now, guest_id=guest_id,
            )
            return self._shape(conn, household_id)

    def invite_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Invite one Guest to a Ceremony without the rest of the Household. Already live: nothing written."""
        ceremony_id, how = self._id_field(body, "ceremony_id"), body.get("how", "app")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            if self._individual(conn, guest_id, ceremony_id) is not None:
                return self._shape(conn, household_id), False
            invitation = self._live_invitation(conn, household_id, ceremony_id)
            if invitation is not None:
                excluded = conn.execute(
                    sa.text("SELECT 1 FROM invitation_exclusions WHERE household_invitation_id = :i AND guest_id = :g AND ended_at IS NULL"),
                    {"i": invitation, "g": guest_id},
                ).first()
                raise Conflict("excluded" if excluded else "already_invited")
            conn.execute(
                sa.text(
                    "INSERT INTO individual_invitations (id, guest_id, ceremony_id, created_by, created_at) VALUES (:id, :g, :c, :actor, :now)"
                ),
                {"id": uuid.uuid4(), "g": guest_id, "c": ceremony_id, "actor": actor_id, "now": now},
            )
            Households._record(
                conn, household_id, actor_id, how, "individual_invitation_added",
                {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name]}, now, guest_id=guest_id,
            )
            return self._shape(conn, household_id), True

    def end_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> dict:
        """End one Guest's live Individual Invitation (`Conflict("not_invited")` if none)."""
        how = self._how(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            ended = conn.execute(
                sa.text(
                    "UPDATE individual_invitations SET ended_at = :now, ended_by = :actor"
                    " WHERE guest_id = :g AND ceremony_id = :c AND ended_at IS NULL RETURNING id"
                ),
                {"g": guest_id, "c": ceremony_id, "now": now, "actor": actor_id},
            ).first()
            if ended is None:
                raise Conflict("not_invited")
            Households._record(
                conn, household_id, actor_id, how, "individual_invitation_ended",
                {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None]}, now, guest_id=guest_id,
            )
            return self._shape(conn, household_id)

    # --- internals -------------------------------------------------------------------------------

    @staticmethod
    def _individual(conn: sa.Connection, guest_id: uuid.UUID, ceremony_id: uuid.UUID) -> uuid.UUID | None:
        return conn.execute(
            sa.text("SELECT id FROM individual_invitations WHERE guest_id = :g AND ceremony_id = :c AND ended_at IS NULL"),
            {"g": guest_id, "c": ceremony_id},
        ).scalar()

    @staticmethod
    def _how(body: dict) -> str:
        how = body.get("how", "app")
        if how not in HOWS:
            raise Invalid({"how": "invalid_how"})
        return how

    @staticmethod
    def _id_field(body: dict, field: str) -> uuid.UUID:
        """A required id in the body: 422 when missing or not a string (with `how`'s code too), 404 when not a UUID."""
        errors: dict[str, str] = {}
        raw = body.get(field)
        if raw is None:
            errors[field] = "required"
        elif not isinstance(raw, str):
            errors[field] = f"invalid_{field}"
        if body.get("how", "app") not in HOWS:
            errors["how"] = "invalid_how"
        if errors:
            raise Invalid(errors)
        parsed = _parse_uuid(raw)
        if parsed is None:
            raise NotFound
        return parsed

    @staticmethod
    def _guest(conn: sa.Connection, household_id: uuid.UUID, guest_id: uuid.UUID) -> None:
        found = conn.execute(
            sa.text("SELECT 1 FROM guests WHERE id = :g AND household_id = :h AND removed_at IS NULL"), {"g": guest_id, "h": household_id}
        ).first()
        if found is None:
            raise NotFound

    @staticmethod
    def _live_invitation(conn: sa.Connection, household_id: uuid.UUID, ceremony_id: uuid.UUID) -> uuid.UUID | None:
        return conn.execute(
            sa.text("SELECT id FROM household_invitations WHERE household_id = :h AND ceremony_id = :c AND ended_at IS NULL"),
            {"h": household_id, "c": ceremony_id},
        ).scalar()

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
