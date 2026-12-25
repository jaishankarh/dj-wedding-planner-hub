"""The one staff access check (ADR-024): may this User do this Permission, optionally for a scope?

    access = Access(engine)
    access.may(user, "view_costs")                       # any scope
    access.may(user, "view_id_proofs", scope="hotel-1")  # this hotel
    access.effective_permissions(user)                   # {name, ...}
    access.may(user, "manage_households", household=hid) # and is this Household within their reach?
    access.reach(user, "manage_households")              # Reach: the reachable Households, as SQL to join

Household reach (Spec 2.2, #126): a Permission registered `household_scoped` holds only for the
Households within the person's reach. Reach is every accepted Household for a holder of Reach every
Household; anyone else reaches their **Circle**: the accepted Households whose Proposer they are,
plus their live Circle entries (an Own Household, or one an Admin added: `circle_entries`, #131). Proposed, Rejected and Withdrawn Households are in nobody's reach.
`reach()` answers with a `Reach`, whose `clause(alias)` is a WHERE fragment and its parameters for
the caller to put in its own query: never a list the handler filters afterwards.

Proposal reach (Spec 2.2, #127), in the same module and just as fresh: `proposer_reach(user)` is the
proposals a person put forward (any status: they see where each stands), `accept_reach(user)` the
**Proposed** Households they may accept or reject: with Accept for Anyone every one; with Accept
Households those with a live proposer who is themselves or an Inviter whose current Reporting
Admin they are (`users.reports_to`, read on every request, so a change moves the queue at once).
Both give a `clause(alias)` to join, and `may_propose(user, household)` / `may_accept(user,
household)` answer for one Household.

Effective Permissions = the Role's default bundle + live grants (a revoked grant is ignored). The
Super Admin holds every registered Permission, including ones registered later, with no rows. Every
call reads the database: nothing is cached, so a grant, a revocation, a Role change or a
deactivation applies on the very next request. The Magic Link check is separate (Spec 0.2).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa

from . import permissions, role_defaults
from .permissions import REGISTRY, SUPER_ADMIN


REACH_EVERY = "reach_every_household"
ACCEPTED = "accepted"


@dataclass(frozen=True)
class Reach:
    """The Households a person reaches for one Permission: `every` accepted one, their Circle
    (`circle_of` is their User id), or none at all (neither set)."""

    every: bool = False
    circle_of: uuid.UUID | None = None

    @property
    def nothing(self) -> bool:
        return not self.every and self.circle_of is None

    def clause(self, alias: str = "h") -> tuple[str, dict]:
        """(SQL condition on the `households` row `alias`, its parameters). Join it; don't filter after."""
        if self.nothing:
            return "FALSE", {}
        accepted = f"{alias}.planning_status = '{ACCEPTED}'"
        if self.every:
            return accepted, {}
        return f"({accepted} AND {circle_sql(alias)})", {"reach_user": self.circle_of}

    def reasons(self, alias: str = "h") -> tuple[str, dict]:
        """(SQL `text[]` of why each Household is in reach, its parameters): `every_household` for a
        holder of Reach every Household, else the Circle reasons."""
        if self.every:
            return f"ARRAY['{EVERY_REASON}']", {}
        if self.nothing:
            return "ARRAY[]::text[]", {}
        return circle_reasons_sql(alias), {"reach_user": self.circle_of}


def circle_sql(alias: str = "h") -> str:
    """The Circle of the User `:reach_user`, as a condition on the Household `alias` (accepted under
    them, or a live Circle entry: Own Household or added by an Admin, #131). The one definition."""
    return f"({alias}.proposer_id = :reach_user OR {_entry_sql(alias)})"


def _entry_sql(alias: str, kind: str | None = None) -> str:
    """EXISTS a live Circle entry of `:reach_user` for the Household `alias` (of `kind`, if given)."""
    only = f" AND ce.kind = '{kind}'" if kind else ""
    return (
        f"EXISTS (SELECT 1 FROM circle_entries ce WHERE ce.household_id = {alias}.id"
        f" AND ce.inviter_id = :reach_user AND ce.removed_at IS NULL{only})"
    )


# Why a Household is in a Circle: the codes My Circle shows (#130, #131), one per way into `circle_sql`.
CIRCLE_REASONS = ("accepted_under_you", "own_household", "added_by_admin")
EVERY_REASON = "every_household"  # a holder of Reach every Household: not a Circle entry, the whole list


def circle_reasons_sql(alias: str = "h") -> str:
    """A `text[]` of the reasons the Household `alias` is in the Circle of `:reach_user` (one per
    way in `circle_sql`; empty when it is not in it)."""
    return (
        "array_remove(ARRAY["
        f"CASE WHEN {alias}.proposer_id = :reach_user THEN 'accepted_under_you' END, "
        f"CASE WHEN {_entry_sql(alias, 'own')} THEN 'own_household' END, "
        f"CASE WHEN {_entry_sql(alias, 'added')} THEN 'added_by_admin' END], NULL)"
    )


def _proposers_sql(users: str = "pu") -> str:
    """A condition on the `users` row `users` (a proposer): the acceptor `:accept_user` may accept for them."""
    return f"({users}.id = :accept_user OR {users}.reports_to = :accept_user)"


@dataclass(frozen=True)
class ProposerReach:
    """The Households a person has a proposal on (as proposer, any status); `user` None: none."""

    user: uuid.UUID | None = None

    def clause(self, alias: str = "h") -> tuple[str, dict]:
        if self.user is None:
            return "FALSE", {}
        return (
            f"EXISTS (SELECT 1 FROM proposals rp WHERE rp.household_id = {alias}.id AND rp.proposer_id = :proposer_user AND rp.how <> 'joined')",
            {"proposer_user": self.user},
        )


@dataclass(frozen=True)
class AcceptReach:
    """The Proposed Households a person may accept or reject: `every` one, or those with a live
    proposer they may accept for (themselves, or an Inviter reporting to them), or none."""

    every: bool = False
    user: uuid.UUID | None = None

    @property
    def nothing(self) -> bool:
        return not self.every and self.user is None

    def clause(self, alias: str = "h", decided: bool = False) -> tuple[str, dict]:
        """The Proposed Households within reach. `decided=True`: also ones already decided or withdrawn
        (a proposer of whom the person may accept for), so a late second click is a 409, not a 404."""
        if self.nothing:
            return "FALSE", {}
        proposed = "TRUE" if decided else f"{alias}.planning_status = 'proposed'"
        live = " AND ap.how <> 'joined'" + ("" if decided else " AND ap.withdrawn_at IS NULL")
        if self.every:
            return f"({proposed} AND EXISTS (SELECT 1 FROM proposals ap WHERE ap.household_id = {alias}.id{live}))", {}
        return (
            f"({proposed} AND EXISTS (SELECT 1 FROM proposals ap JOIN users pu ON pu.id = ap.proposer_id"
            f" WHERE ap.household_id = {alias}.id{live} AND {_proposers_sql('pu')}))",
            {"accept_user": self.user},
        )

    def proposers_clause(self, users: str = "pu") -> tuple[str, dict]:
        """A condition on the `users` row `users`: this acceptor may accept for that proposer."""
        if self.nothing:
            return "FALSE", {}
        if self.every:
            return "TRUE", {}
        return _proposers_sql(users), {"accept_user": self.user}


class Access:
    def __init__(self, engine: sa.Engine):
        self._engine = engine

    def _held(self, user) -> dict[str, list]:
        """Permission name -> list of scopes held (None for unscoped), for an active User."""
        with self._engine.connect() as conn:
            person = conn.execute(sa.text("SELECT role, active FROM users WHERE id = :id"), {"id": user.id}).one_or_none()
            if person is None or not person.active:
                return {}
            if person.role == SUPER_ADMIN:
                return {name: ["all"] for name in REGISTRY}
            defaults = role_defaults.default_roles_map(conn)
            held: dict[str, list] = {name: ["all"] for name in REGISTRY if person.role in defaults[name]}
            rows = conn.execute(
                sa.text("SELECT permission, scope FROM grants WHERE user_id = :id AND revoked_at IS NULL"), {"id": user.id}
            ).all()
        for row in rows:
            if row.permission in REGISTRY:  # a grant for something no longer registered holds nothing
                held.setdefault(row.permission, []).append(row.scope)
        return held

    def effective_permissions(self, user) -> set[str]:
        return set(self._held(user))

    def may(self, user, permission: str, scope: str | None = None, household: uuid.UUID | None = None) -> bool:
        """Does `user` hold `permission` (for `scope`)? With `household`, and the Permission is
        Household-scoped, also: is that Household within their reach? Ask with a Household for
        every request about one."""
        entry = permissions.REGISTRY.get(permission)
        if entry is None:
            return False
        held = self._held(user)
        scopes = held.get(permission)
        if not scopes:
            return False
        if household is not None and entry.household_scoped:
            return self._reaches(self._reach_from(user, held), household)
        if scope is None or not entry.takes_scope:
            return True
        return any(s == "all" or (isinstance(s, list) and scope in s) for s in scopes)

    def reach(self, user, permission: str) -> Reach:
        """The Households `user` reaches for this Household-scoped Permission (nothing without it)."""
        entry = permissions.REGISTRY.get(permission)
        if entry is None or not entry.household_scoped:
            raise ValueError(f"{permission!r} is not a Household-scoped Permission")
        held = self._held(user)
        if not held.get(permission):
            return Reach()
        return self._reach_from(user, held)

    def household_reach(self, user) -> Reach:
        """The person's Household reach whatever the Permission: every accepted Household with Reach
        every Household, else their Circle. For routes whose Permissions must not widen what a person
        sees: the Health Notes routes (Spec 2.4), for Enter RSVPs (Household-scoped) and View Health
        Notes (not registered so). Ask `may` for the Permission itself first."""
        return self._reach_from(user, self._held(user))

    @staticmethod
    def _reach_from(user, held: dict) -> Reach:
        return Reach(every=True) if held.get(REACH_EVERY) else Reach(circle_of=user.id)

    def _reaches(self, reach: Reach, household: uuid.UUID) -> bool:
        clause, params = reach.clause("h")
        with self._engine.connect() as conn:
            return conn.execute(
                sa.text(f"SELECT 1 FROM households h WHERE h.id = :household AND {clause}"), {"household": household, **params}
            ).first() is not None

    # --- proposal reach (Spec 2.2, #127) -------------------------------------------------------

    def proposer_reach(self, user) -> ProposerReach:
        """The proposals `user` put forward (nothing without Propose Households)."""
        return ProposerReach(user.id) if self.may(user, "propose_households") else ProposerReach()

    def accept_reach(self, user) -> AcceptReach:
        """The Proposed Households `user` may accept or reject (nothing without Accept Households or Accept for Anyone)."""
        held = self._held(user)
        if held.get("accept_for_anyone"):
            return AcceptReach(every=True)
        if held.get("accept_households"):
            return AcceptReach(user=user.id)
        return AcceptReach()

    def may_propose(self, user, household: uuid.UUID) -> bool:
        return self._proposal_row(self.proposer_reach(user), household)

    def may_accept(self, user, household: uuid.UUID) -> bool:
        return self._proposal_row(self.accept_reach(user), household, decided=True)

    def _proposal_row(self, reach, household: uuid.UUID, decided: bool = False) -> bool:
        clause, params = reach.clause("h", decided=True) if decided else reach.clause("h")
        with self._engine.connect() as conn:
            return conn.execute(
                sa.text(f"SELECT 1 FROM households h WHERE h.id = :household AND {clause}"), {"household": household, **params}
            ).first() is not None
