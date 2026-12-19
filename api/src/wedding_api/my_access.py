"""My access (Spec 1.1, #82): what the caller holds, and what each Role holds by default.

    GET /api/my-access    my Role and every Permission I hold, each with where it came from
                          (any signed-in person; only ever about the caller)
    GET /api/role-bundles each Role's default bundle (manage_people, i.e. the Super Admin only)

A Permission's `sources` lists `role` (the Role's default bundle, which is everything for the Super
Admin), `granted` (a direct grant) and `via_request` (a grant that came from an Assistance Request).
The set of held Permissions comes from the one access check (`access.py`); this module only adds
the explanation and never decides access. Nothing here is logged.
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request

from . import role_defaults
from .auth import COOKIE, NotSignedIn
from .permissions import REGISTRY, ROLES, SUPER_ADMIN
from .route_policy import require

ROLE_LABELS = {"super_admin": "Super Admin", "admin": "Admin", "inviter": "Inviter", "coordinator": "Coordinator"}
SOURCE_OF_GRANT = {"direct": "granted", "request": "via_request"}


def role_default_names(conn: sa.Connection, role: str) -> list[str]:
    if role == SUPER_ADMIN:
        return list(REGISTRY)
    defaults = role_defaults.default_roles_map(conn)
    return [name for name in REGISTRY if role in defaults[name]]


def described(name: str) -> dict:
    p = REGISTRY[name]
    return {"name": name, "group": p.group, "description": p.description}


def my_access_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/my-access")
    def my_access(request: Request):
        user = request.app.state.sessions.resolve(request.cookies.get(COOKIE))
        if user is None:
            raise NotSignedIn
        held_names = request.app.state.access.effective_permissions(user)
        with engine.connect() as conn:
            by_role = set(role_default_names(conn, user.role))
            rows = conn.execute(
                sa.text("SELECT permission, scope, source FROM grants WHERE user_id = :id AND revoked_at IS NULL ORDER BY granted_at, id"),
                {"id": user.id},
            ).all()
        sources: dict[str, list[str]] = {n: ["role"] for n in held_names if n in by_role}
        scopes: dict[str, list] = {}
        for row in rows:
            if row.permission not in held_names:
                continue
            kind = SOURCE_OF_GRANT.get(row.source, "granted")
            if kind not in sources.setdefault(row.permission, []):
                sources[row.permission].append(kind)
            if row.scope is not None:
                scopes.setdefault(row.permission, []).append(row.scope)
        held = []
        for name in sorted(held_names):
            entry = {**described(name), "sources": sources.get(name, ["granted"])}
            if name in scopes:
                entry["scopes"] = scopes[name]
            held.append(entry)
        return {
            "role": user.role,
            "role_label": ROLE_LABELS.get(user.role, user.role),
            "permissions": sorted(held_names),
            "held": held,
        }

    @router.get("/api/role-bundles")
    def role_bundles(actor=require("manage_people")):
        with engine.connect() as conn:
            return {
                "roles": [
                    {"role": role, "label": ROLE_LABELS[role], "permissions": [described(n) for n in role_default_names(conn, role)]}
                    for role in ROLES
                ]
            }

    return router
