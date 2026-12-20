"""Grants: the one place a Permission is given to a person or taken away (Spec 1.1, #84).

    grant(conn, person_id=..., permission="view_costs", grantor=user, note="...")
    revoke(conn, grant_id=..., revoker=user, note="...")

Both take an open connection and never commit, so a caller can do more in the same transaction
(ticket #86: approving an Enter RSVPs request grants with `source="request"` and its `request_id`
and marks the request approved together). Both raise `GrantError` (code and HTTP status) for a
refusal and write nothing. `grantor` and `revoker` are anything with `.id` and `.role`. A grant or
revocation of an overridable Permission (`OVERRIDABLE`, Spec 1.2) asks the override lock check after
the Permission check: anyone but the Super Admin gets `overridden` (409) while it is overridden.

Who may grant is driven by the registry (`permissions.REGISTRY[name].grantable_by`, a list of Roles),
never by code here: a later slice that lets Admins grant View ID Proofs (#85) changes only its
registry entry. Nothing is ever deleted: revoking sets `revoked_at`, `revoked_by` and `revoke_note`,
and `history()` is read from those rows, so it is append-only by construction. Reading who holds
what (`people_access`) mirrors `access.Access`; a test keeps the two in agreement.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

import sqlalchemy as sa

from . import override_lock, permissions, role_defaults
from .permissions import REGISTRY, SUPER_ADMIN

NOTE_MAX = 200
SOURCES = ("direct", "request")
# Overridable grants (Spec 1.2): Permission name -> Override kind. The target is the person's id.
OVERRIDABLE = {"view_id_proofs": "view_id_proofs"}


def _ask_lock(conn: sa.Connection, permission: str, person_id, actor) -> None:
    kind = OVERRIDABLE.get(permission)
    if kind is not None:
        try:
            override_lock.check(conn, kind, str(person_id), actor)
        except override_lock.Overridden:
            raise GrantError("overridden", 409) from None


class GrantError(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code = code
        self.status = status


def grantable_by(permission: str, role: str) -> bool:
    """May someone with this Role grant (and revoke) this Permission? The registry decides."""
    entry = REGISTRY.get(permission)
    return entry is not None and role in entry.grantable_by


def grantable_permissions(role: str) -> list[permissions.Permission]:
    return [p for p in REGISTRY.values() if role in p.grantable_by]


def clean_note(note: str | None) -> str | None:
    note = (note or "").strip()
    return note[:NOTE_MAX] or None


def _scope_for(entry: permissions.Permission, scope):
    """The scope to store: null for an unscoped Permission, "all" or a non-empty list of ids for a scoped one."""
    if not entry.takes_scope:
        if scope is not None:
            raise GrantError("scope_not_allowed")
        return None
    if scope is None or scope == "all":
        return "all"
    if isinstance(scope, list) and scope and all(isinstance(s, str) and s.strip() for s in scope):
        return [s.strip() for s in scope]
    raise GrantError("invalid_scope")


def grant_json(row) -> dict:
    return {
        "id": str(row.id),
        "person_id": str(row.user_id),
        "permission": row.permission,
        "scope": row.scope,
        "note": row.note,
        "source": row.source,
        "request_id": str(row.request_id) if row.request_id else None,
        "granted_by": str(row.grantor_id),
        "granted_at": row.granted_at.isoformat(),
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        "revoke_note": row.revoke_note,
    }


_COLUMNS = "id, user_id, permission, scope, grantor_id, note, source, request_id, granted_at, revoked_at, revoked_by, revoke_note"


def grant(
    conn: sa.Connection,
    *,
    person_id: uuid.UUID,
    permission: str,
    grantor,
    scope=None,
    note: str | None = None,
    source: str = "direct",
    request_id: uuid.UUID | None = None,
) -> dict:
    entry = REGISTRY.get(permission)
    if entry is None or not entry.grantable_by or "override" in permission:
        # Only the Super Admin is told a name is not grantable; everyone else gets the fixed 403,
        # so naming Permissions never reveals which exist (story 62).
        raise GrantError("not_grantable") if grantor.role == SUPER_ADMIN else GrantError("forbidden", 403)
    if grantor.role not in entry.grantable_by or (str(person_id) == str(grantor.id) and grantor.role != SUPER_ADMIN):
        raise GrantError("forbidden", 403)  # includes granting oneself, unless you are the Super Admin
    _ask_lock(conn, permission, person_id, grantor)
    if source not in SOURCES or (source == "request") != (request_id is not None):
        raise GrantError("invalid_source")
    stored = _scope_for(entry, scope)
    person = conn.execute(
        sa.text("SELECT role, active FROM users WHERE id = :id FOR UPDATE"), {"id": person_id}
    ).one_or_none()
    if person is None:
        raise GrantError("person_not_found", 404)
    if not person.active:
        raise GrantError("person_not_active", 409)
    if person.role == SUPER_ADMIN:
        raise GrantError("holds_everything")
    if person.role in role_defaults.default_roles(conn, permission):
        raise GrantError("already_held_by_role", 409)
    live = conn.execute(
        sa.text("SELECT 1 FROM grants WHERE user_id = :u AND permission = :p AND revoked_at IS NULL"),
        {"u": person_id, "p": permission},
    ).first()
    if live:
        raise GrantError("already_granted", 409)
    row = conn.execute(
        sa.text(
            "INSERT INTO grants (id, user_id, permission, scope, grantor_id, note, source, request_id)"
            " VALUES (:id, :u, :p, CAST(:scope AS jsonb), :g, :note, :source, :request)"
            f" RETURNING {_COLUMNS}"
        ),
        {
            "id": uuid.uuid4(), "u": person_id, "p": permission,
            "scope": None if stored is None else json.dumps(stored),
            "g": grantor.id, "note": clean_note(note), "source": source, "request": request_id,
        },
    ).one()
    return grant_json(row)


def revoke(conn: sa.Connection, *, grant_id: uuid.UUID, revoker, note: str | None = None) -> dict:
    row = conn.execute(
        sa.text(f"SELECT {_COLUMNS}, (SELECT role FROM users WHERE id = grants.user_id) AS holder_role FROM grants WHERE id = :id FOR UPDATE"),
        {"id": grant_id},
    ).one_or_none()
    if row is None:
        raise GrantError("grant_not_found", 404)
    if row.holder_role == SUPER_ADMIN:
        raise GrantError("super_admin_permissions_fixed")
    if not grantable_by(row.permission, revoker.role):
        raise GrantError("forbidden", 403)
    _ask_lock(conn, row.permission, row.user_id, revoker)
    if row.revoked_at is not None:
        raise GrantError("already_revoked", 409)
    done = conn.execute(
        sa.text(
            "UPDATE grants SET revoked_at = now(), revoked_by = :by, revoke_note = :note WHERE id = :id"
            f" RETURNING {_COLUMNS}"
        ),
        {"id": grant_id, "by": revoker.id, "note": clean_note(note)},
    ).one()
    return grant_json(done)


# ---- Reading: who holds what, and why ----------------------------------------------------------

ROLE_ORDER = {"super_admin": 0, "admin": 1, "inviter": 2, "coordinator": 3}


def _holdings(conn: sa.Connection, person_id: uuid.UUID | None = None) -> list[dict]:
    """One entry per active person, with `held`: every Permission they hold and why.

    `source` is `super_admin` (holds every Permission), `role_default`, `granted` or `via_request`.
    A Permission held two ways appears twice. Deactivated people hold nothing, as in `Access`.
    """
    defaults = role_defaults.default_roles_map(conn)
    where = "WHERE u.id = :id" if person_id else ""
    people = conn.execute(
        sa.text(f"SELECT u.id, u.name, u.email, u.role, u.active, u.reports_to FROM users u {where} ORDER BY lower(u.name), u.id"),
        {"id": person_id},
    ).all()
    live = conn.execute(
        sa.text(
            "SELECT g.id, g.user_id, g.permission, g.scope, g.note, g.source, g.request_id, g.granted_at, g.grantor_id,"
            " (SELECT name FROM users WHERE id = g.grantor_id) AS grantor_name"
            " FROM grants g WHERE g.revoked_at IS NULL ORDER BY g.granted_at"
        )
    ).all()
    by_user: dict[uuid.UUID, list] = {}
    for g in live:
        if g.permission in REGISTRY:
            by_user.setdefault(g.user_id, []).append(g)
    result = []
    for p in people:
        held: list[dict] = []
        if p.active:
            if p.role == SUPER_ADMIN:
                held = [{"permission": name, "source": "super_admin"} for name in sorted(REGISTRY)]
            else:
                held = [{"permission": name, "source": "role_default"} for name in sorted(REGISTRY) if p.role in defaults[name]]
                for g in by_user.get(p.id, []):
                    held.append({
                        "permission": g.permission,
                        "source": "via_request" if g.source == "request" else "granted",
                        "scope": g.scope,
                        "note": g.note,
                        "grant_id": str(g.id),
                        "granted_at": g.granted_at.isoformat(),
                        "granted_by": g.grantor_name,
                        "request_id": str(g.request_id) if g.request_id else None,
                    })
        result.append({
            "id": str(p.id), "name": p.name, "email": p.email, "role": p.role, "active": p.active,
            "reports_to": str(p.reports_to) if p.reports_to else None, "held": held,
        })
    return result


def person_access(conn: sa.Connection, person_id: uuid.UUID) -> dict | None:
    found = _holdings(conn, person_id)
    return found[0] if found else None


def people_access(conn: sa.Connection, *, q: str | None = None, role: str | None = None, permission: str | None = None) -> list[dict]:
    """Staff, searchable by name or email (`q`), filtered by Role and by a Permission they hold."""
    needle = (q or "").strip().lower()
    out = []
    for person in _holdings(conn):
        if needle and needle not in person["name"].lower() and needle not in person["email"].lower():
            continue
        if role and person["role"] != role:
            continue
        if permission and permission not in {h["permission"] for h in person["held"]}:
            continue
        out.append(person)
    return out


def holders(conn: sa.Connection, permission: str | None = None) -> list[dict]:
    """For each Permission (or the one asked for): who holds it, and why."""
    people = _holdings(conn)
    names = [permission] if permission else sorted(REGISTRY, key=lambda n: (REGISTRY[n].group, n))
    out = []
    for name in names:
        entry = REGISTRY[name]
        who = [
            {"id": p["id"], "name": p["name"], "role": p["role"], **{k: v for k, v in h.items() if k != "permission"}}
            for p in people for h in p["held"] if h["permission"] == name
        ]
        out.append({
            "permission": name, "group": entry.group, "description": entry.description,
            "grantable": bool(entry.grantable_by), "holders": who,
        })
    return out


def history(conn: sa.Connection, *, person_id: uuid.UUID | None = None, permission: str | None = None, limit: int = 200) -> list[dict]:
    """Every grant and revocation, newest first (who, what, when, note, where it came from)."""
    rows = conn.execute(
        sa.text(
            "SELECT g.id, g.user_id, g.permission, g.scope, g.note, g.source, g.request_id, g.granted_at, g.revoked_at, g.revoke_note,"
            " h.name AS person_name, a.name AS grantor_name, r.name AS revoker_name"
            " FROM grants g JOIN users h ON h.id = g.user_id JOIN users a ON a.id = g.grantor_id"
            " LEFT JOIN users r ON r.id = g.revoked_by"
            " WHERE (CAST(:person AS uuid) IS NULL OR g.user_id = :person) AND (CAST(:perm AS text) IS NULL OR g.permission = :perm)"
        ),
        {"person": person_id, "perm": permission},
    ).all()
    events = []
    for r in rows:
        base = {
            "grant_id": str(r.id), "person": {"id": str(r.user_id), "name": r.person_name},
            "permission": r.permission, "scope": r.scope, "source": r.source,
            "request_id": str(r.request_id) if r.request_id else None,
        }
        events.append({**base, "event": "granted", "at": r.granted_at, "by": r.grantor_name, "note": r.note})
        if r.revoked_at:
            events.append({**base, "event": "revoked", "at": r.revoked_at, "by": r.revoker_name, "note": r.revoke_note})
    events.sort(key=lambda e: (e["at"], e["event"] == "revoked"), reverse=True)
    return [{**e, "at": e["at"].isoformat()} for e in events[:limit]]
