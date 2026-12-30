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
    invited_in_household(conn, household_id) -> {guest_id: [ceremony_id]} in programme order (the link pages)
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
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from . import override_lock, overrides
from .access import Reach
from .permissions import SUPER_ADMIN
from .ceremonies import LISTED_SQL, PROGRAMME_ORDER, ceremony as listed_ceremony
from .households import HOWS, Conflict, Households, Invalid, NotFound

INVITATION_HOWS = ("app", "bulk", "default_invitation", "bulk_import")  # how a Household Invitation was made
BULK_ACTIONS = ("invite", "end")
# Super Admin Override kinds (#176): targets "<household>:<ceremony>" and "<guest>:<ceremony>".
HOUSEHOLD_INVITATION, EXCLUSION, INDIVIDUAL = "household_invitation", "exclusion", "individual_invitation"
PREVIEW_SECONDS = 30 * 60  # a bulk preview can be applied for this long

_VALID_HOUSEHOLD = "h.removed_at IS NULL AND h.planning_status = 'accepted'"

# Live Household Invitations that count: accepted, not-removed Household; listed Ceremony.
HOUSEHOLD_LEVEL_SQL = (
    "SELECT hi.id AS invitation_id, hi.household_id, hi.ceremony_id"
    " FROM household_invitations hi"
    f" JOIN households h ON h.id = hi.household_id AND {_VALID_HOUSEHOLD}"
    f" JOIN ({LISTED_SQL}) c ON c.id = hi.ceremony_id"
    " WHERE hi.ended_at IS NULL"
)

# Live Individual Invitations that count: not-removed Guest of an accepted, not-removed Household; listed Ceremony.
INDIVIDUAL_SQL = (
    "SELECT ii.id AS individual_id, g.id AS guest_id, g.household_id, ii.ceremony_id"
    " FROM individual_invitations ii"
    " JOIN guests g ON g.id = ii.guest_id AND g.removed_at IS NULL"
    f" JOIN households h ON h.id = g.household_id AND {_VALID_HOUSEHOLD}"
    f" JOIN ({LISTED_SQL}) c ON c.id = ii.ceremony_id"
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


# Households invited to any Ceremony (by Household Invitation or with an invited Guest): column household_id.
ANY_INVITED_SQL = f"SELECT hl.household_id FROM ({HOUSEHOLD_LEVEL_SQL}) hl UNION SELECT i.household_id FROM ({INVITED_SQL}) i"


def invited_pairs_sql() -> str:
    """The resolver as a query of (guest_id, household_id, ceremony_id), to join (the RSVP summary, #199)."""
    return f"SELECT i.guest_id, i.household_id, i.ceremony_id FROM ({INVITED_SQL}) i"


def not_invited_anywhere_sql(alias: str = "h") -> str:
    """A condition on the `households` row `alias`: invited to no Ceremony (the Household list filter, #173)."""
    return f"NOT EXISTS (SELECT 1 FROM ({ANY_INVITED_SQL}) ai WHERE ai.household_id = {alias}.id)"


def apply_default_invitations(conn: sa.Connection, household_id: uuid.UUID, actor_id, now: datetime, made: str = "default_invitation") -> int:
    """Invite a Household just accepted to every Default Invitation Ceremony (#174), in the caller's
    transaction: Spec 2.2's one Acceptance operation and Spec 2.1's direct create call it, so a failure
    fails the Acceptance. `made` is `default_invitation` (or `bulk_import` for Spec 2.3). Returns how many."""
    rows = conn.execute(
        sa.text(
            f"SELECT c.id, c.name FROM default_invitations d JOIN ({LISTED_SQL}) c ON c.id = d.ceremony_id"
            f" WHERE d.cleared_at IS NULL{PROGRAMME_ORDER}"
        )
    ).all()
    return sum(Invitations._invite_in(conn, actor_id, household_id, r.id, r.name, "app", made, now) for r in rows)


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
            f"SELECT i.ceremony_id, i.source FROM ({INVITED_SQL}) i JOIN ({LISTED_SQL}) c ON c.id = i.ceremony_id"
            f" WHERE i.guest_id = :guest{PROGRAMME_ORDER}"
        ),
        {"guest": guest_id},
    ).all()
    return [{"ceremony_id": r.ceremony_id, "source": r.source} for r in rows]


def invited_in_household(conn: sa.Connection, household_id: uuid.UUID) -> dict[uuid.UUID, list[uuid.UUID]]:
    """For each Guest of this Household invited to anything: their Ceremonies' ids, in programme order.
    What the link pages show (Spec 4.3); a Guest invited to nothing isn't in it."""
    return invited_in_households(conn, [household_id]).get(household_id, {})


def invited_in_households(conn: sa.Connection, household_ids: list) -> dict[uuid.UUID, dict[uuid.UUID, list[uuid.UUID]]]:
    """`invited_in_household` for many Households in one query; those with no invited Guest are left out."""
    rows = conn.execute(
        sa.text(
            f"SELECT i.household_id, i.guest_id, i.ceremony_id FROM ({INVITED_SQL}) i"
            f" JOIN ({LISTED_SQL}) c ON c.id = i.ceremony_id WHERE i.household_id = ANY(:ids){PROGRAMME_ORDER}"
        ),
        {"ids": list(household_ids)},
    ).all()
    found: dict = {}
    for r in rows:
        found.setdefault(r.household_id, {}).setdefault(r.guest_id, []).append(r.ceremony_id)
    return found


def household_invitations(conn: sa.Connection, household_id: uuid.UUID) -> list[dict]:
    """Per Ceremony Spec 3.1 lists (programme order): whether the Household is invited, its live
    Invitation (how, when, by whom) and, per live Guest, whether they are invited and why."""
    ceremonies = conn.execute(
        sa.text(
            f"SELECT c.id, c.name, c.kind, c.city, c.date, c.start_time FROM ({LISTED_SQL}) c{PROGRAMME_ORDER}"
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

    def invite(self, actor, household_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Invite the whole Household to a Ceremony. Already live: nothing is written, `created` False."""
        actor_id = actor.id
        ceremony_id, how = self._id_field(body, "ceremony_id"), body.get("how", "app")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            override_lock.check(conn, HOUSEHOLD_INVITATION, f"{household_id}:{ceremony_id}", actor)
            created = self._invite_in(conn, actor_id, household_id, ceremony_id, name, how, "app", now)
            return self._shape(conn, household_id), created

    @staticmethod
    def _invite_in(conn, actor_id, household_id, ceremony_id, name: str, how: str, made: str, now: datetime) -> bool:
        """Insert the Household Invitation and its history entry unless one is live. True if it made one."""
        if Invitations._live_invitation(conn, household_id, ceremony_id) is not None:
            return False
        conn.execute(
            sa.text(
                "INSERT INTO household_invitations (id, household_id, ceremony_id, how, created_by, created_at)"
                " VALUES (:id, :h, :c, :made, :actor, :now)"
            ),
            {"id": uuid.uuid4(), "h": household_id, "c": ceremony_id, "made": made, "actor": actor_id, "now": now},
        )
        Households._record(
            conn, household_id, actor_id, how, "invitation_added",
            {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name], "invited_how": [None, made]}, now,
        )
        return True

    def end(self, actor, household_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> dict:
        """End the live Household Invitation to this Ceremony and its Exclusions (`Conflict("not_invited")` if none)."""
        actor_id = actor.id
        how = self._how(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            override_lock.check(conn, HOUSEHOLD_INVITATION, f"{household_id}:{ceremony_id}", actor)
            for guest in self._excluded_guests(conn, household_id, ceremony_id):  # never end an overridden Exclusion behind the Super Admin's back
                override_lock.check(conn, EXCLUSION, f"{guest}:{ceremony_id}", actor)
            if not self._end_in(conn, actor_id, household_id, ceremony_id, name, how, now):
                raise Conflict("not_invited")
            return self._shape(conn, household_id)

    @staticmethod
    def _end_in(conn, actor_id, household_id, ceremony_id, name: str, how: str, now: datetime) -> bool:
        """End the live Household Invitation and its Exclusions, with its history entry. False if none was live."""
        ended = conn.execute(
            sa.text(
                "UPDATE household_invitations SET ended_at = :now, ended_by = :actor"
                " WHERE household_id = :h AND ceremony_id = :c AND ended_at IS NULL RETURNING id"
            ),
            {"h": household_id, "c": ceremony_id, "now": now, "actor": actor_id},
        ).first()
        if ended is None:
            return False
        exclusions = conn.execute(
            sa.text("UPDATE invitation_exclusions SET ended_at = :now, ended_by = :actor WHERE household_invitation_id = :i AND ended_at IS NULL"),
            {"i": ended.id, "now": now, "actor": actor_id},
        ).rowcount
        changes = {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None]}
        if exclusions:
            changes["exclusions_ended"] = [None, exclusions]
        Households._record(conn, household_id, actor_id, how, "invitation_ended", changes, now)
        return True

    def exclude(self, actor, household_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Leave one Guest out of the Household Invitation to this Ceremony. Already excluded: nothing written."""
        how, guest_id = self._how(body), self._id_field(body, "guest_id")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            override_lock.check(conn, EXCLUSION, f"{guest_id}:{ceremony_id}", actor)
            created = self._exclude_in(conn, actor.id, household_id, ceremony_id, guest_id, name, how, now)
            return self._shape(conn, household_id), created

    @staticmethod
    def _exclude_in(conn, actor_id, household_id, ceremony_id, guest_id, name: str, how: str, now: datetime) -> bool:
        """Add the Exclusion and its history entry under the rules (Conflict otherwise). False if already live."""
        invitation = Invitations._live_invitation(conn, household_id, ceremony_id)
        if invitation is None:
            raise Conflict("not_invited")
        live = conn.execute(
            sa.text("SELECT 1 FROM invitation_exclusions WHERE household_invitation_id = :i AND guest_id = :g AND ended_at IS NULL"),
            {"i": invitation, "g": guest_id},
        ).first()
        if live is not None:
            return False
        if Invitations._individual(conn, guest_id, ceremony_id) is not None:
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
        return True

    def end_exclusion(self, actor, household_id: uuid.UUID, ceremony_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        """End one Guest's live Exclusion from this Ceremony (`Conflict("not_excluded")` if none)."""
        how = self._how(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            override_lock.check(conn, EXCLUSION, f"{guest_id}:{ceremony_id}", actor)
            if not self._end_exclusion_in(conn, actor.id, household_id, ceremony_id, guest_id, name, how, now):
                raise Conflict("not_excluded")
            return self._shape(conn, household_id)

    @staticmethod
    def _end_exclusion_in(conn, actor_id, household_id, ceremony_id, guest_id, name: str, how: str, now: datetime) -> bool:
        ended = conn.execute(
            sa.text(
                "UPDATE invitation_exclusions x SET ended_at = :now, ended_by = :actor FROM household_invitations hi"
                " WHERE hi.id = x.household_invitation_id AND hi.household_id = :h AND hi.ceremony_id = :c"
                " AND hi.ended_at IS NULL AND x.guest_id = :g AND x.ended_at IS NULL RETURNING x.id"
            ),
            {"h": household_id, "c": ceremony_id, "g": guest_id, "now": now, "actor": actor_id},
        ).first()
        if ended is None:
            return False
        Households._record(
            conn, household_id, actor_id, how, "exclusion_ended",
            {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None], "excluded": [True, False]}, now, guest_id=guest_id,
        )
        return True

    def review(self, actor, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        """Clear "added after the Invitation" for this Guest and Ceremony (`Conflict("not_flagged")` if not shown)."""
        actor_id = actor.id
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

    def invite_guest(self, actor, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> tuple[dict, bool]:
        """Invite one Guest to a Ceremony without the rest of the Household. Already live: nothing written."""
        ceremony_id, how = self._id_field(body, "ceremony_id"), body.get("how", "app")
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            override_lock.check(conn, INDIVIDUAL, f"{guest_id}:{ceremony_id}", actor)
            created = self._invite_guest_in(conn, actor.id, household_id, ceremony_id, guest_id, name, how, now)
            return self._shape(conn, household_id), created

    @staticmethod
    def _invite_guest_in(conn, actor_id, household_id, ceremony_id, guest_id, name: str, how: str, now: datetime) -> bool:
        if Invitations._individual(conn, guest_id, ceremony_id) is not None:
            return False
        invitation = Invitations._live_invitation(conn, household_id, ceremony_id)
        if invitation is not None:
            excluded = conn.execute(
                sa.text("SELECT 1 FROM invitation_exclusions WHERE household_invitation_id = :i AND guest_id = :g AND ended_at IS NULL"),
                {"i": invitation, "g": guest_id},
            ).first()
            raise Conflict("excluded" if excluded else "already_invited")
        conn.execute(
            sa.text("INSERT INTO individual_invitations (id, guest_id, ceremony_id, created_by, created_at) VALUES (:id, :g, :c, :actor, :now)"),
            {"id": uuid.uuid4(), "g": guest_id, "c": ceremony_id, "actor": actor_id, "now": now},
        )
        Households._record(
            conn, household_id, actor_id, how, "individual_invitation_added",
            {"ceremony_id": [None, str(ceremony_id)], "ceremony": [None, name]}, now, guest_id=guest_id,
        )
        return True

    def end_guest(self, actor, household_id: uuid.UUID, guest_id: uuid.UUID, ceremony_id: uuid.UUID, body: dict) -> dict:
        """End one Guest's live Individual Invitation (`Conflict("not_invited")` if none)."""
        how = self._how(body)
        now = self._clock()
        with self._engine.begin() as conn:
            self._find(conn, household_id, lock=True)
            name = self._ceremony_name(conn, ceremony_id)
            self._guest(conn, household_id, guest_id)
            override_lock.check(conn, INDIVIDUAL, f"{guest_id}:{ceremony_id}", actor)
            if not self._end_guest_in(conn, actor.id, household_id, ceremony_id, guest_id, name, how, now):
                raise Conflict("not_invited")
            return self._shape(conn, household_id)

    @staticmethod
    def _end_guest_in(conn, actor_id, household_id, ceremony_id, guest_id, name: str, how: str, now: datetime) -> bool:
        ended = conn.execute(
            sa.text(
                "UPDATE individual_invitations SET ended_at = :now, ended_by = :actor"
                " WHERE guest_id = :g AND ceremony_id = :c AND ended_at IS NULL RETURNING id"
            ),
            {"g": guest_id, "c": ceremony_id, "now": now, "actor": actor_id},
        ).first()
        if ended is None:
            return False
        Households._record(
            conn, household_id, actor_id, how, "individual_invitation_ended",
            {"ceremony_id": [str(ceremony_id), None], "ceremony": [name, None]}, now, guest_id=guest_id,
        )
        return True

    # --- a Ceremony's Invited screen and bulk (#173) ---------------------------------------------

    def invited_list(self, ceremony_id: uuid.UUID, limit: int = 50, offset: int = 0) -> dict:
        """Counts and the invited Households within reach, paged. Everything comes from the resolver's
        joinable queries joined with the reach clause, so it agrees with the Household screens."""
        if not (1 <= limit <= 200) or offset < 0:
            raise Invalid({"limit": "invalid_limit"} if not (1 <= limit <= 200) else {"offset": "invalid_offset"})
        reach_sql, reach_params = self._reach.clause("h")
        with self._engine.connect() as conn:
            found = listed_ceremony(conn, ceremony_id)
            if found is None:
                raise NotFound
            guests_sql, gp = invited_guests(ceremony_id)
            households_sql, hp = invited_households(ceremony_id)
            params = {**gp, **hp, **reach_params, "c": ceremony_id, "limit": limit, "offset": offset}
            reached_guests = f"SELECT x.* FROM ({guests_sql}) x JOIN households h ON h.id = x.household_id WHERE {reach_sql}"
            reached_households = f"SELECT x.household_id FROM ({households_sql}) x JOIN households h ON h.id = x.household_id WHERE {reach_sql}"
            excluded_sql = (
                f"SELECT x.guest_id, hl.household_id FROM ({HOUSEHOLD_LEVEL_SQL}) hl JOIN invitation_exclusions x"
                " ON x.household_invitation_id = hl.invitation_id AND x.ended_at IS NULL"
                " JOIN guests xg ON xg.id = x.guest_id AND xg.removed_at IS NULL WHERE hl.ceremony_id = :c"
            )
            individual_sql = f"SELECT ind.guest_id, ind.household_id FROM ({INDIVIDUAL_SQL}) ind WHERE ind.ceremony_id = :c"
            counts = conn.execute(
                sa.text(
                    f"SELECT (SELECT count(*) FROM ({reached_households}) rh) AS households,"
                    f" (SELECT count(*) FROM ({reached_guests}) rg) AS guests,"
                    f" (SELECT count(*) FROM ({reached_guests}) rg JOIN guests g ON g.id = rg.guest_id WHERE g.side = 'bride') AS bride,"
                    f" (SELECT count(*) FROM ({reached_guests}) rg JOIN guests g ON g.id = rg.guest_id WHERE g.side = 'groom') AS groom,"
                    f" (SELECT count(*) FROM ({excluded_sql}) e JOIN households h ON h.id = e.household_id WHERE {reach_sql}) AS excluded,"
                    f" (SELECT count(*) FROM ({individual_sql}) i JOIN households h ON h.id = i.household_id WHERE {reach_sql}) AS individual"
                ),
                params,
            ).one()
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side,"
                    f" (SELECT count(*) FROM ({guests_sql}) x WHERE x.household_id = h.id) AS guests_invited,"
                    " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL) AS guests_total,"
                    f" (SELECT count(*) FROM ({excluded_sql}) e WHERE e.household_id = h.id) AS excluded,"
                    f" (SELECT count(*) FROM ({individual_sql}) i WHERE i.household_id = h.id) AS individual"
                    f" FROM households h WHERE h.id IN ({households_sql}) AND {reach_sql}"
                    " ORDER BY lower(h.name), h.id LIMIT :limit OFFSET :offset"
                ),
                params,
            ).all()
            marks = override_lock.status(conn, HOUSEHOLD_INVITATION, [f"{r.id}:{ceremony_id}" for r in rows])
            default = self._default(conn, ceremony_id)
        return {
            "ceremony": {"id": found["id"], "name": found["name"], "date": found["date"]},
            "default_invitation": default,
            "counts": {
                "households": counts.households, "guests": counts.guests, "by_side": {"bride": counts.bride, "groom": counts.groom},
                "excluded": counts.excluded, "individual": counts.individual,
            },
            "total": counts.households,
            "households": [
                {
                    "id": str(r.id), "name": r.name, "default_side": r.default_side, "guests_invited": r.guests_invited,
                    "guests_total": r.guests_total, "excluded": r.excluded, "individual": r.individual,
                    "override": marks.get(f"{r.id}:{ceremony_id}"),
                }
                for r in rows
            ],
        }

    @staticmethod
    def _bulk_filters(body: dict) -> dict:
        """The bulk body's action and filters, checked; 422 per field with no submitted value."""
        errors: dict[str, str] = {}
        out: dict = {}
        if body.get("action") not in BULK_ACTIONS:
            errors["action"] = "invalid_action"
        side = body.get("side")
        if side is not None and side not in ("bride", "groom"):
            errors["side"] = "invalid_side"
        proposer = body.get("proposer_id")
        if proposer is not None and _parse_uuid(proposer) is None:
            errors["proposer_id"] = "invalid_proposer_id"
        city = body.get("home_city")
        if city is not None and (not isinstance(city, str) or not city.strip() or len(city) > 100):
            errors["home_city"] = "invalid_home_city"
        nowhere = body.get("not_invited_anywhere", False)
        if not isinstance(nowhere, bool):
            errors["not_invited_anywhere"] = "invalid_not_invited_anywhere"
        ids = body.get("household_ids")
        if ids is not None and (not isinstance(ids, list) or len(ids) > 2000 or any(_parse_uuid(i) is None for i in ids)):
            errors["household_ids"] = "invalid_household_ids"
        if errors:
            raise Invalid(errors)
        for key, value in (("side", side), ("proposer_id", proposer), ("home_city", city.strip() if city else None)):
            if value is not None:
                out[key] = value
        if nowhere:
            out["not_invited_anywhere"] = True
        if ids is not None:
            out["household_ids"] = sorted({str(_parse_uuid(i)) for i in ids})
        return out

    def _matching(self, conn: sa.Connection, ceremony_id: uuid.UUID, filters: dict, lock: bool = False) -> list:
        """Households within reach (accepted, not removed) matching the filters, each with whether it is invited."""
        reach_sql, params = self._reach.clause("h")
        where = ["h.removed_at IS NULL", reach_sql]
        if "side" in filters:
            where.append("h.default_side = :b_side")
            params["b_side"] = filters["side"]
        if "proposer_id" in filters:
            where.append("h.proposer_id = :b_proposer")
            params["b_proposer"] = uuid.UUID(filters["proposer_id"])
        if "home_city" in filters:
            where.append("lower(h.home_city) = lower(:b_city)")
            params["b_city"] = filters["home_city"]
        if filters.get("not_invited_anywhere"):
            where.append(not_invited_anywhere_sql("h"))
        if "household_ids" in filters:
            where.append("h.id = ANY(:b_ids)")
            params["b_ids"] = [uuid.UUID(i) for i in filters["household_ids"]]
        return conn.execute(
            sa.text(
                "SELECT h.id, h.name,"
                f" EXISTS (SELECT 1 FROM ({HOUSEHOLD_LEVEL_SQL}) hl WHERE hl.household_id = h.id AND hl.ceremony_id = :b_c) AS invited,"
                " (SELECT count(*) FROM guests g WHERE g.household_id = h.id AND g.removed_at IS NULL) AS guests"
                f" FROM households h WHERE {' AND '.join(where)} ORDER BY lower(h.name), h.id" + (" FOR UPDATE OF h" if lock else "")
            ),
            {**params, "b_c": ceremony_id},
        ).all()

    @staticmethod
    def _split(action: str, rows: list, locked: set) -> tuple[list, list]:
        """(Households the action changes, Households it skips with why: already so, or overridden)."""
        change, skipped = [], []
        for r in rows:
            if r.invited == (action == "invite"):
                skipped.append({"id": str(r.id), "name": r.name, "reason": "already_invited" if action == "invite" else "not_invited"})
            elif r.id in locked:
                skipped.append({"id": str(r.id), "name": r.name, "reason": "overridden"})
            else:
                change.append(r)
        return change, skipped

    @staticmethod
    def _locked(conn: sa.Connection, actor, action: str, ceremony_id: uuid.UUID, rows: list) -> set:
        """The Households a bulk change by `actor` must skip: overridden Household Invitations (and, to
        uninvite, an overridden Exclusion on it). The Super Admin skips none (the lock binds others)."""
        if getattr(actor, "role", None) == SUPER_ADMIN or not rows:
            return set()
        ids = {f"{r.id}:{ceremony_id}": r.id for r in rows}
        locked = {ids[t] for t in override_lock.status(conn, HOUSEHOLD_INVITATION, ids)}
        if action == "end":
            for r in rows:
                guests = Invitations._excluded_guests(conn, r.id, ceremony_id)
                if guests and override_lock.status(conn, EXCLUSION, [f"{g}:{ceremony_id}" for g in guests]):
                    locked.add(r.id)
        return locked

    def preview(self, actor, ceremony_id: uuid.UUID, body: dict) -> dict:
        """What a bulk invite or uninvite would change, and a token bound to exactly that set."""
        actor_id = actor.id
        filters = self._bulk_filters(body)
        action = body["action"]
        filters.pop("action", None)
        with self._engine.begin() as conn:
            if listed_ceremony(conn, ceremony_id) is None:
                raise NotFound
            rows = self._matching(conn, ceremony_id, filters)
            change, skipped = self._split(action, rows, self._locked(conn, actor, action, ceremony_id, rows))
            token = uuid.uuid4()
            conn.execute(
                sa.text(
                    "INSERT INTO invitation_previews (id, ceremony_id, actor_id, action, filters, household_ids, created_at)"
                    " VALUES (:id, :c, :actor, :action, :filters, :ids, :now)"
                ).bindparams(sa.bindparam("filters", type_=JSONB)),
                {"id": token, "c": ceremony_id, "actor": actor_id, "action": action, "filters": filters,
                 "ids": [r.id for r in change], "now": self._clock()},
            )
        return {
            "action": action, "households": len(change), "guests": sum(r.guests for r in change),
            "skipped": skipped, "preview_token": str(token),
        }

    def apply(self, actor, ceremony_id: uuid.UUID, body: dict) -> dict:
        """Apply a preview, all or nothing: `Conflict("preview_stale")` if its set changed, it was used, or it expired."""
        actor_id = actor.id
        token = body.get("preview_token")
        if not isinstance(token, str):
            raise Invalid({"preview_token": "required"})
        token_id = _parse_uuid(token)
        if token_id is None:
            raise NotFound
        now = self._clock()
        with self._engine.begin() as conn:
            stored = conn.execute(
                sa.text(
                    "SELECT action, filters, household_ids, created_at, applied_at FROM invitation_previews"
                    " WHERE id = :id AND ceremony_id = :c AND actor_id = :actor FOR UPDATE"
                ),
                {"id": token_id, "c": ceremony_id, "actor": actor_id},
            ).one_or_none()
            if stored is None:
                raise NotFound
            name = self._ceremony_name(conn, ceremony_id)
            rows = self._matching(conn, ceremony_id, stored.filters, lock=True)
            change, _ = self._split(stored.action, rows, self._locked(conn, actor, stored.action, ceremony_id, rows))
            fresh = stored.applied_at is None and (now - stored.created_at).total_seconds() <= PREVIEW_SECONDS
            if not fresh or sorted(r.id for r in change) != sorted(stored.household_ids):
                raise Conflict("preview_stale")
            for r in change:
                if stored.action == "invite":
                    self._invite_in(conn, actor_id, r.id, ceremony_id, name, "app", "bulk", now)
                else:
                    self._end_in(conn, actor_id, r.id, ceremony_id, name, "app", now)
            conn.execute(sa.text("UPDATE invitation_previews SET applied_at = :now WHERE id = :id"), {"id": token_id, "now": now})
        return {"action": stored.action, "applied": len(change)}

    # --- Default Invitations (#174) ---------------------------------------------------------------

    @staticmethod
    def _default(conn: sa.Connection, ceremony_id: uuid.UUID) -> dict:
        row = conn.execute(
            sa.text(
                "SELECT d.set_at, d.set_by, u.name FROM default_invitations d LEFT JOIN users u ON u.id = d.set_by"
                " WHERE d.ceremony_id = :c AND d.cleared_at IS NULL"
            ),
            {"c": ceremony_id},
        ).one_or_none()
        if row is None:
            return {"on": False, "since": None, "by": None}
        return {"on": True, "since": row.set_at.isoformat(), "by": {"id": str(row.set_by), "name": row.name} if row.set_by else None}

    def set_default(self, actor, ceremony_id: uuid.UUID, body: dict) -> dict:
        """Turn a Ceremony's Default Invitation on or off. Off ends nothing. On with `invite_existing`
        also answers a bulk invite preview of the accepted Households in reach (apply it like any other)."""
        errors: dict[str, str] = {}
        on, existing = body.get("on"), body.get("invite_existing", False)
        if not isinstance(on, bool):
            errors["on"] = "invalid_on"
        if not isinstance(existing, bool):
            errors["invite_existing"] = "invalid_invite_existing"
        if errors:
            raise Invalid(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            if listed_ceremony(conn, ceremony_id) is None:
                raise NotFound
            live = self._default(conn, ceremony_id)["on"]
            if on and not live:
                conn.execute(
                    sa.text("INSERT INTO default_invitations (id, ceremony_id, set_by, set_at) VALUES (:id, :c, :by, :now)"),
                    {"id": uuid.uuid4(), "c": ceremony_id, "by": actor.id, "now": now},
                )
            if not on and live:
                conn.execute(
                    sa.text("UPDATE default_invitations SET cleared_at = :now, cleared_by = :by WHERE ceremony_id = :c AND cleared_at IS NULL"),
                    {"c": ceremony_id, "by": actor.id, "now": now},
                )
            state = self._default(conn, ceremony_id)
        preview = self.preview(actor, ceremony_id, {"action": "invite"}) if on and existing else None
        return {"default_invitation": state, "preview": preview}

    # --- internals -------------------------------------------------------------------------------

    @staticmethod
    def _excluded_guests(conn: sa.Connection, household_id: uuid.UUID, ceremony_id: uuid.UUID) -> list[uuid.UUID]:
        return list(conn.execute(
            sa.text(
                "SELECT x.guest_id FROM invitation_exclusions x JOIN household_invitations hi ON hi.id = x.household_invitation_id"
                " WHERE hi.household_id = :h AND hi.ceremony_id = :c AND hi.ended_at IS NULL AND x.ended_at IS NULL"
            ),
            {"h": household_id, "c": ceremony_id},
        ).scalars())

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
        found = listed_ceremony(conn, ceremony_id)  # Spec 3.1's read interface: None if unknown or removed
        if found is None:
            raise NotFound
        return found["name"]

    @staticmethod
    def _shape(conn: sa.Connection, household_id: uuid.UUID) -> dict:
        rows = household_invitations(conn, household_id)
        pairs = [(g["id"], c["ceremony_id"]) for c in rows for g in c["guests"]]
        marks = {
            HOUSEHOLD_INVITATION: override_lock.status(conn, HOUSEHOLD_INVITATION, [f"{household_id}:{c['ceremony_id']}" for c in rows]),
            EXCLUSION: override_lock.status(conn, EXCLUSION, [f"{g}:{c}" for g, c in pairs]),
            INDIVIDUAL: override_lock.status(conn, INDIVIDUAL, [f"{g}:{c}" for g, c in pairs]),
        }
        return {
            "household_id": str(household_id),
            "ceremonies": [
                {
                    "ceremony": c["ceremony"],
                    "invited": c["invited"],
                    "invitation": c["invitation"],
                    "override": marks[HOUSEHOLD_INVITATION].get(f"{household_id}:{c['ceremony_id']}"),
                    "guests": [
                        {
                            **g, "id": str(g["id"]),
                            "exclusion_override": marks[EXCLUSION].get(f"{g['id']}:{c['ceremony_id']}"),
                            "individual_override": marks[INDIVIDUAL].get(f"{g['id']}:{c['ceremony_id']}"),
                        }
                        for g in c["guests"]
                    ],
                }
                for c in rows
            ],
        }


# ---- Super Admin Override (#176): three kinds in Spec 1.2's registry ----------------------------


def _pair(target: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    first, _, second = str(target).partition(":")
    a, b = _parse_uuid(first), _parse_uuid(second)
    return (a, b) if a and b else None


def _household_target(conn: sa.Connection, target: str):
    """(Household id, Ceremony id, Household name, Ceremony name) for a live, accepted Household and a listed Ceremony."""
    pair = _pair(target)
    if pair is None:
        return None
    name = conn.execute(sa.text(f"SELECT h.name FROM households h WHERE h.id = :h AND {_VALID_HOUSEHOLD}"), {"h": pair[0]}).scalar()
    found = listed_ceremony(conn, pair[1])
    return (pair[0], pair[1], name, found["name"]) if name and found else None


def _guest_target(conn: sa.Connection, target: str):
    """(Guest id, Ceremony id, Household id, Guest name, Ceremony name) for a live Guest of a valid Household."""
    pair = _pair(target)
    if pair is None:
        return None
    row = conn.execute(
        sa.text(f"SELECT g.name, g.household_id FROM guests g JOIN households h ON h.id = g.household_id AND {_VALID_HOUSEHOLD}"
                " WHERE g.id = :g AND g.removed_at IS NULL"),
        {"g": pair[0]},
    ).one_or_none()
    found = listed_ceremony(conn, pair[1])
    return (pair[0], pair[1], row.household_id, row.name, found["name"]) if row and found else None


def _flag(key: str):
    def validate(value):
        if not isinstance(value, dict) or set(value) != {key} or not isinstance(value[key], bool):
            raise overrides.OverrideError("invalid_value")
        return {key: value[key]}

    return validate


def _as_override(action):
    """Run a module write for an override; a rule refusal becomes the override's own 409."""
    try:
        action()
    except Conflict as error:
        raise overrides.OverrideError(error.code, 409) from None


def _apply_household(conn, target, value, by):
    by = getattr(by, "id", by)  # the signed-in Super Admin
    h, c, _, name = _household_target(conn, target)
    now = datetime.now(UTC)
    if value["invited"]:
        _as_override(lambda: Invitations._invite_in(conn, by, h, c, name, "app", "app", now))
    else:
        _as_override(lambda: Invitations._end_in(conn, by, h, c, name, "app", now))


def _apply_exclusion(conn, target, value, by):
    by = getattr(by, "id", by)  # the signed-in Super Admin
    g, c, h, _, name = _guest_target(conn, target)
    now = datetime.now(UTC)
    if value["excluded"]:
        _as_override(lambda: Invitations._exclude_in(conn, by, h, c, g, name, "app", now))
    else:
        _as_override(lambda: Invitations._end_exclusion_in(conn, by, h, c, g, name, "app", now))


def _apply_individual(conn, target, value, by):
    by = getattr(by, "id", by)  # the signed-in Super Admin
    g, c, h, _, name = _guest_target(conn, target)
    now = datetime.now(UTC)
    if value["invited"]:
        _as_override(lambda: Invitations._invite_guest_in(conn, by, h, c, g, name, "app", now))
    else:
        _as_override(lambda: Invitations._end_guest_in(conn, by, h, c, g, name, "app", now))


def _excluded_now(conn, target) -> bool:
    found = _guest_target(conn, target)
    if not found:
        return False
    g, c, h, _, _ = found
    return g in Invitations._excluded_guests(conn, h, c)


def _seed_target(index: int, ceremony: str, guest: int | None = None):
    """A seeded contract target (the cast's ids never change)."""
    from .seed_ceremonies import ceremony_id
    from .seed_data import build_cast

    def target(conn) -> str:
        household = build_cast().households[index]
        first = household.guests[guest].id if guest is not None else household.id
        return f"{first}:{ceremony_id(ceremony)}"

    return target


def _route(path: str, body_key: str | None = None):
    """A contract call for a target "<a>:<ceremony>", filling the path (and the body) from it."""

    def call(conn, target) -> tuple[str, dict]:
        first, ceremony = str(target).split(":")
        of_guest = conn.execute(sa.text("SELECT household_id FROM guests WHERE id = :g"), {"g": first}).scalar()
        household = str(of_guest) if of_guest else first  # a Guest target: its Household
        concrete = path.format(household_id=household, guest_id=first, ceremony_id=ceremony)
        body = {body_key: ceremony if body_key == "ceremony_id" else first} if body_key else {}
        return concrete, body

    return call


overrides.register(overrides.Kind(
    name=HOUSEHOLD_INVITATION, label="Household Invitation", target_label="Household and Ceremony",
    describe=lambda conn, t: (lambda f: f"{f[2]} · {f[3]}" if f else None)(_household_target(conn, t)),
    read=lambda conn, t: {"invited": bool((f := _household_target(conn, t)) and Invitations._live_invitation(conn, f[0], f[1]))},
    validate=_flag("invited"), apply=_apply_household,
    show=lambda v: "Invited" if v and v.get("invited") else "Not invited",
    contract_target=_seed_target(0, "haldi"),
    write_routes=(
        overrides.WriteRoute("POST", "/api/households/{household_id}/invitations", {"invited": False},
                             _route("/api/households/{household_id}/invitations", "ceremony_id")),
        overrides.WriteRoute("POST", "/api/households/{household_id}/invitations/{ceremony_id}/end", {"invited": True},
                             _route("/api/households/{household_id}/invitations/{ceremony_id}/end")),
    ),
))
overrides.register(overrides.Kind(
    name=EXCLUSION, label="Exclusion", target_label="Guest and Ceremony",
    describe=lambda conn, t: (lambda f: f"{f[3]} · {f[4]}" if f else None)(_guest_target(conn, t)),
    read=lambda conn, t: {"excluded": _excluded_now(conn, t)},
    validate=_flag("excluded"), apply=_apply_exclusion,
    show=lambda v: "Left out" if v and v.get("excluded") else "Not left out",
    contract_target=_seed_target(1, "reception", guest=1),
    write_routes=(
        overrides.WriteRoute("POST", "/api/households/{household_id}/invitations/{ceremony_id}/exclusions", {"excluded": False},
                             _route("/api/households/{household_id}/invitations/{ceremony_id}/exclusions", "guest_id")),
        overrides.WriteRoute("POST", "/api/households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end", {"excluded": True},
                             _route("/api/households/{household_id}/invitations/{ceremony_id}/exclusions/{guest_id}/end")),
        overrides.WriteRoute("POST", "/api/households/{household_id}/invitations/{ceremony_id}/end", {"excluded": True},
                             _route("/api/households/{household_id}/invitations/{ceremony_id}/end")),
    ),
))
overrides.register(overrides.Kind(
    name=INDIVIDUAL, label="Individual Invitation", target_label="Guest and Ceremony",
    describe=lambda conn, t: (lambda f: f"{f[3]} · {f[4]}" if f else None)(_guest_target(conn, t)),
    read=lambda conn, t: {"invited": bool((f := _guest_target(conn, t)) and Invitations._individual(conn, f[0], f[1]))},
    validate=_flag("invited"), apply=_apply_individual,
    show=lambda v: "Invited alone" if v and v.get("invited") else "Not invited alone",
    contract_target=_seed_target(1, "haldi", guest=0),
    write_routes=(
        overrides.WriteRoute("POST", "/api/households/{household_id}/guests/{guest_id}/individual-invitations", {"invited": False},
                             _route("/api/households/{household_id}/guests/{guest_id}/individual-invitations", "ceremony_id")),
        overrides.WriteRoute("POST", "/api/households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end", {"invited": True},
                             _route("/api/households/{household_id}/guests/{guest_id}/individual-invitations/{ceremony_id}/end")),
    ),
))
