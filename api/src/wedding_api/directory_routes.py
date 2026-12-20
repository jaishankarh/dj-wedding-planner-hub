"""What an Admin sees (Spec 1.1, #85), mounted in `app.py` with one line.

    GET /api/directory/staff              the staff directory: active people, Role, reporting Admin (view_staff_directory)
    GET /api/directory/id-proof-holders   who holds View ID Proofs by grant, with scope, note and the grant to revoke (view_staff_directory)

Admins don't hold `manage_permissions`, so the Super Admin's views under `/api/access` stay closed to
them. These two answer from fixed queries that can only ever name View ID Proofs: no email, no other
Permission, no cost, no Approve Travel & Stay or Health Notes grant. Granting and revoking use the
shared routes in `grants_routes.py` (the registry's `grantable_by` lets an Admin do View ID Proofs only).
Each person and holder carries `override`: `{"since": ...}` while the Super Admin has overridden their
View ID Proofs (Spec 1.2), else null. Never the reason.
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter

from . import override_lock
from .route_policy import require

ID_PROOFS = "view_id_proofs"


def directory_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/directory/staff")
    def staff(actor=require("view_staff_directory")):
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT u.id, u.name, u.role, u.reports_to, r.name AS reports_to_name FROM users u"
                    " LEFT JOIN users r ON r.id = u.reports_to WHERE u.active ORDER BY lower(u.name), u.id"
                )
            ).all()
            marks = override_lock.status(conn, ID_PROOFS, [r.id for r in rows])
        return {
            "people": [
                {
                    "id": str(r.id), "name": r.name, "role": r.role,
                    "reports_to": str(r.reports_to) if r.reports_to else None, "reports_to_name": r.reports_to_name,
                    "override": marks.get(str(r.id)),
                }
                for r in rows
            ]
        }

    @router.get("/api/directory/id-proof-holders")
    def id_proof_holders(actor=require("view_staff_directory")):
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT g.id, g.user_id, u.name, u.role, g.scope, g.note, g.granted_at, a.name AS granted_by"
                    " FROM grants g JOIN users u ON u.id = g.user_id JOIN users a ON a.id = g.grantor_id"
                    " WHERE g.permission = :p AND g.revoked_at IS NULL AND u.active ORDER BY g.granted_at DESC, g.id"
                ),
                {"p": ID_PROOFS},
            ).all()
            marks = override_lock.status(conn, ID_PROOFS, [r.user_id for r in rows])
        return {
            "permission": ID_PROOFS,
            "holders": [
                {
                    "grant_id": str(r.id), "person_id": str(r.user_id), "name": r.name, "role": r.role,
                    "scope": r.scope, "note": r.note, "granted_by": r.granted_by, "granted_at": r.granted_at.isoformat(),
                    "override": marks.get(str(r.user_id)),
                }
                for r in rows
            ],
        }

    return router
