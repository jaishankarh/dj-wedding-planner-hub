"""The one staff access check (ADR-024): may this User do this Permission, optionally for a scope?

    access = Access(engine)
    access.may(user, "view_costs")                       # any scope
    access.may(user, "view_id_proofs", scope="hotel-1")  # this hotel
    access.effective_permissions(user)                   # {name, ...}

Effective Permissions = the Role's default bundle + live grants (a revoked grant is ignored). The
Super Admin holds every registered Permission, including ones registered later, with no rows. Every
call reads the database: nothing is cached, so a grant, a revocation, a Role change or a
deactivation applies on the very next request. The Magic Link check is separate (Spec 0.2).
"""

from __future__ import annotations

import sqlalchemy as sa

from . import permissions, role_defaults
from .permissions import REGISTRY, SUPER_ADMIN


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

    def may(self, user, permission: str, scope: str | None = None) -> bool:
        entry = permissions.REGISTRY.get(permission)
        if entry is None:
            return False
        scopes = self._held(user).get(permission)
        if not scopes:
            return False
        if scope is None or not entry.takes_scope:
            return True
        return any(s == "all" or (isinstance(s, list) and scope in s) for s in scopes)
