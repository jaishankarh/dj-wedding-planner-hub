"""The one staff access check (ADR-024): may this User do this Permission, optionally for a scope?

    access = Access(engine)
    access.may(user, "view_costs")                       # any scope
    access.may(user, "view_id_proofs", scope="hotel-1")  # this hotel
    access.effective_permissions(user)                   # {name, ...}
    access.may(user, "manage_households", household=hid) # and is this Household within their reach?
    access.reach(user, "manage_households")              # Reach: the reachable Households, as SQL to join

Household reach (Spec 2.2, #126): a Permission registered `household_scoped` holds only for the
Households within the person's reach. Reach is every accepted Household for a holder of Reach every
Household; anyone else reaches their **Circle**: the accepted Households whose Proposer they are
(Circle entries join it in #131). Proposed, Rejected and Withdrawn Households are in nobody's reach.
`reach()` answers with a `Reach`, whose `clause(alias)` is a WHERE fragment and its parameters for
the caller to put in its own query: never a list the handler filters afterwards.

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


def circle_sql(alias: str = "h") -> str:
    """The Circle of the User `:reach_user`, as a condition on the Household `alias` (accepted under
    them). The one definition: #131 adds live Circle entries here."""
    return f"{alias}.proposer_id = :reach_user"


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

    @staticmethod
    def _reach_from(user, held: dict) -> Reach:
        return Reach(every=True) if held.get(REACH_EVERY) else Reach(circle_of=user.id)

    def _reaches(self, reach: Reach, household: uuid.UUID) -> bool:
        clause, params = reach.clause("h")
        with self._engine.connect() as conn:
            return conn.execute(
                sa.text(f"SELECT 1 FROM households h WHERE h.id = :household AND {clause}"), {"household": household, **params}
            ).first() is not None
