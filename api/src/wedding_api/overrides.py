"""Super Admin Override (Spec 1.2): one mechanism, built once (ADR-022).

The Super Admin overrides a value; it becomes read-only to everyone else (the lock check in
`override_lock.py`), shows "Set by the Super Admin" wherever it appears, keeps its earlier value in
the history, and stays that way until the Super Admin lifts it. Lifting keeps the value as it is.

**The Override registry** (`REGISTRY`, filled with `register(Kind(...))`) lists every value that can
be overridden, once: its kind, a plain-English label, how to name a target, how to read the
current value, how to validate and apply a new value as the Super Admin (through the feature's own
service, so its invariants and its own history still hold), and the routes that write it (for the
registry contract test). The first kind is a person's View ID Proofs grant.

    POST /api/overrides                          override {kind, target, value, reason?}
    PUT  /api/overrides/{kind}/{target}          change an overridden value {value, reason?}
    POST /api/overrides/{kind}/{target}/lift     lift {note?}; the value stays as it is
    GET  /api/overrides/kinds                    the registered kinds
    GET  /api/overrides[?kind=]                  every live override, newest first, with its reason
    GET  /api/overrides/history[?kind=&target=]  every override, change and lift, newest first

Other endpoints embed the marker with `override_lock.status(conn, kind, targets)` (date only).

All are `SUPER_ADMIN_ONLY` (route policy): Override is not a Permission and nothing can grant it.
Logs carry kind names and ids only, never reasons, notes or values (ADR-021).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import grants, logs
from .permissions import SUPER_ADMIN
from .route_policy import parse_uuid, require_super_admin
from .seed_data import staff_id


REASON_MAX = 200


class OverrideError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


@dataclass(frozen=True)
class WriteRoute:
    """A route that writes a kind's value. `when` is the value to override with first so that the route
    would otherwise act (e.g. not held, before a grant); `call(conn, target)` gives its concrete path
    and JSON body for that target. `link_household` marks a Magic Link route: it gives the Household
    whose link calls it, in place of a signed-in person. Used by the registry contract test."""

    method: str
    path: str
    when: Any
    call: Callable[[sa.Connection, str], tuple[str, dict]]
    link_household: Callable[[sa.Connection, str], uuid.UUID] | None = None


@dataclass(frozen=True)
class Kind:
    name: str
    label: str
    target_label: str  # what a target is, e.g. "Person"
    describe: Callable[[sa.Connection, str], str | None]  # the target's display name; None if it doesn't exist
    read: Callable[[sa.Connection, str], Any]
    validate: Callable[[Any], Any]  # the value, normalised; raises OverrideError("invalid_value")
    apply: Callable[[sa.Connection, str, Any, Any], None]  # (conn, target, value, by) as the Super Admin
    write_routes: tuple[WriteRoute, ...] = field(default_factory=tuple)
    show: Callable[[Any], str] = str  # the value in plain English
    contract_actor: str = "admin-1"  # roster key of a seeded person who may normally write it (contract test)
    contract_target: Callable[[sa.Connection], str] | None = None  # a seeded target to try it on (contract test)


REGISTRY: dict[str, Kind] = {}


def register(kind: Kind) -> Kind:
    if kind.name in REGISTRY:
        raise ValueError(f"override kind {kind.name!r} is already registered")
    if not kind.write_routes:
        raise ValueError(f"override kind {kind.name!r} must list the routes that write it")
    REGISTRY[kind.name] = kind
    return kind


# ---- The first kind: a person's View ID Proofs grant ---------------------------------------------

ID_PROOFS = "view_id_proofs"
OVERRIDE_NOTE = "Super Admin Override"  # the grant's note: the reason stays with the Super Admin


def _person(conn: sa.Connection, target: str):
    pid = parse_uuid(target)
    if pid is None:
        return None
    return conn.execute(sa.text("SELECT id, name, role FROM users WHERE id = :id"), {"id": pid}).one_or_none()


def _describe_person(conn: sa.Connection, target: str) -> str | None:
    person = _person(conn, target)
    return person.name if person else None


def _live_id_proofs_grant(conn: sa.Connection, target: str):
    return conn.execute(
        sa.text("SELECT id, scope FROM grants WHERE user_id = :u AND permission = :p AND revoked_at IS NULL"),
        {"u": parse_uuid(target), "p": ID_PROOFS},
    ).one_or_none()


def _read_id_proofs(conn: sa.Connection, target: str) -> dict:
    live = _live_id_proofs_grant(conn, target)
    return {"held": True, "scope": live.scope} if live else {"held": False, "scope": None}


def _validate_id_proofs(value) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("held"), bool) or set(value) - {"held", "scope"}:
        raise OverrideError("invalid_value")
    if not value["held"]:
        if value.get("scope") is not None:
            raise OverrideError("invalid_value")
        return {"held": False, "scope": None}
    scope = value.get("scope", "all")
    if scope == "all":
        return {"held": True, "scope": "all"}
    if isinstance(scope, list) and scope and all(isinstance(s, str) and s.strip() for s in scope):
        return {"held": True, "scope": [s.strip() for s in scope]}
    raise OverrideError("invalid_value")


def _apply_id_proofs(conn: sa.Connection, target: str, value: dict, by) -> None:
    person = _person(conn, target)
    if person.role == SUPER_ADMIN:
        raise OverrideError("not_overridable")
    live = _live_id_proofs_grant(conn, target)
    if live and value["held"] and live.scope == value["scope"]:
        return
    try:
        if live:
            grants.revoke(conn, grant_id=live.id, revoker=by, note=OVERRIDE_NOTE)
        if value["held"]:
            grants.grant(conn, person_id=person.id, permission=ID_PROOFS, grantor=by, scope=value["scope"], note=OVERRIDE_NOTE)
    except grants.GrantError as error:
        raise OverrideError(error.code, error.status) from None


def _show_id_proofs(value: dict) -> str:
    if not value or not value.get("held"):
        return "Not held"
    return "Held, all hotels" if value["scope"] == "all" else f"Held, hotels: {', '.join(value['scope'])}"


def _grant_call(conn: sa.Connection, target: str) -> tuple[str, dict]:
    return f"/api/access/people/{target}/grants", {"permission": ID_PROOFS, "scope": "all"}


def _revoke_call(conn: sa.Connection, target: str) -> tuple[str, dict]:
    return f"/api/access/grants/{_live_id_proofs_grant(conn, target).id}/revoke", {}


register(
    Kind(
        name=ID_PROOFS,
        label="View ID Proofs",
        target_label="Person",
        describe=_describe_person,
        read=_read_id_proofs,
        validate=_validate_id_proofs,
        apply=_apply_id_proofs,
        show=_show_id_proofs,
        contract_target=lambda conn: str(staff_id("inviter-1")),
        write_routes=(
            WriteRoute("POST", "/api/access/people/{person_id}/grants", {"held": False}, _grant_call),
            WriteRoute("POST", "/api/access/grants/{grant_id}/revoke", {"held": True, "scope": "all"}, _revoke_call),
        ),
    )
)


# ---- Override, change, lift ----------------------------------------------------------------------


def _kind(name: str) -> Kind:
    kind = REGISTRY.get(name)
    if kind is None:
        raise OverrideError("kind_not_found", 404)
    return kind


def _target(conn: sa.Connection, kind: Kind, target: str) -> str:
    if kind.describe(conn, target) is None:
        raise OverrideError("target_not_found", 404)
    return target


def _clean(text: str | None) -> str | None:
    return (text or "").strip()[:REASON_MAX] or None


_COLUMNS = "id, kind, target, value, previous_value, reason, set_at, changed_at, lifted_at, lift_note"


def override_json(row, kind: Kind | None = None) -> dict:
    kind = kind or REGISTRY.get(row.kind)
    return {
        "id": str(row.id),
        "kind": row.kind,
        "kind_label": kind.label if kind else row.kind,
        "target": row.target,
        "value": row.value,
        "value_label": kind.show(row.value) if kind else None,
        "previous": row.previous_value,
        "reason": row.reason,
        "set_at": row.set_at.isoformat(),
        "changed_at": row.changed_at.isoformat() if row.changed_at else None,
        "lifted_at": row.lifted_at.isoformat() if row.lifted_at else None,
        "lift_note": row.lift_note,
    }


def _history(conn, row_id, kind, target, event, old, new, note, by) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO override_history (override_id, kind, target, event, old_value, new_value, note, by_id)"
            " VALUES (:o, :k, :t, :e, CAST(:old AS jsonb), CAST(:new AS jsonb), :note, :by)"
        ),
        {"o": row_id, "k": kind, "t": target, "e": event, "old": json.dumps(old), "new": json.dumps(new), "note": note, "by": by.id},
    )


def _live(conn: sa.Connection, kind: str, target: str):
    return conn.execute(
        sa.text(f"SELECT {_COLUMNS} FROM overrides WHERE kind = :k AND target = :t AND lifted_at IS NULL FOR UPDATE"),
        {"k": kind, "t": target},
    ).one_or_none()


def set_override(conn: sa.Connection, kind_name: str, target: str, value, reason: str | None, by) -> dict:
    kind = _kind(kind_name)
    _target(conn, kind, target)
    new = kind.validate(value)
    if _live(conn, kind.name, target) is not None:
        raise OverrideError("already_overridden", 409)
    previous = kind.read(conn, target)
    kind.apply(conn, target, new, by)
    try:
        with conn.begin_nested():
            row = conn.execute(
                sa.text(
                    "INSERT INTO overrides (id, kind, target, value, previous_value, reason, set_by)"
                    " VALUES (:id, :k, :t, CAST(:v AS jsonb), CAST(:p AS jsonb), :r, :by)"
                    f" RETURNING {_COLUMNS}"
                ),
                {"id": uuid.uuid4(), "k": kind.name, "t": target, "v": json.dumps(new), "p": json.dumps(previous), "r": _clean(reason), "by": by.id},
            ).one()
    except sa.exc.IntegrityError:  # another tab overrode it at the same moment
        raise OverrideError("already_overridden", 409) from None
    _history(conn, row.id, kind.name, target, "overridden", previous, new, row.reason, by)
    return override_json(row, kind)


def change_override(conn: sa.Connection, kind_name: str, target: str, value, reason: str | None, by) -> dict:
    kind = _kind(kind_name)
    _target(conn, kind, target)
    new = kind.validate(value)
    live = _live(conn, kind.name, target)
    if live is None:
        raise OverrideError("not_overridden", 409)
    old = kind.read(conn, target)
    kind.apply(conn, target, new, by)
    row = conn.execute(
        sa.text(
            "UPDATE overrides SET value = CAST(:v AS jsonb), reason = COALESCE(:r, reason), changed_at = now() WHERE id = :id"
            f" RETURNING {_COLUMNS}"
        ),
        {"id": live.id, "v": json.dumps(new), "r": _clean(reason)},
    ).one()
    _history(conn, row.id, kind.name, target, "changed", old, new, _clean(reason), by)
    return override_json(row, kind)


def lift_override(conn: sa.Connection, kind_name: str, target: str, note: str | None, by) -> dict:
    kind = _kind(kind_name)
    _target(conn, kind, target)
    live = _live(conn, kind.name, target)
    if live is None:
        raise OverrideError("not_overridden", 409)
    current = kind.read(conn, target)
    row = conn.execute(
        sa.text(
            "UPDATE overrides SET lifted_at = now(), lifted_by = :by, lift_note = :n WHERE id = :id"
            f" RETURNING {_COLUMNS}"
        ),
        {"id": live.id, "by": by.id, "n": _clean(note)},
    ).one()
    _history(conn, row.id, kind.name, target, "lifted", current, current, _clean(note), by)
    return override_json(row, kind)


# ---- Reading: live overrides and the history ----------------------------------------------------


def _label(kind: Kind | None, value) -> str | None:
    return kind.show(value) if kind and value is not None else None


def live_overrides(conn: sa.Connection, kind_name: str | None = None) -> list[dict]:
    if kind_name is not None:
        _kind(kind_name)
    rows = conn.execute(
        sa.text(
            f"SELECT {_COLUMNS}, (SELECT name FROM users WHERE id = set_by) AS set_by_name FROM overrides"
            " WHERE lifted_at IS NULL AND (CAST(:k AS text) IS NULL OR kind = :k) ORDER BY set_at DESC, id"
        ),
        {"k": kind_name},
    ).all()
    out = []
    for row in rows:
        kind = REGISTRY.get(row.kind)
        current = kind.read(conn, row.target) if kind else row.value  # what the feature holds now
        out.append({
            **override_json(row, kind),
            "target_name": kind.describe(conn, row.target) if kind else None,
            "current": current,
            "value_label": _label(kind, current),
            "set_by": row.set_by_name,
        })
    return out


def override_history(conn: sa.Connection, *, kind_name: str | None = None, target: str | None = None, limit: int = 200) -> list[dict]:
    if kind_name is not None:
        _kind(kind_name)
    rows = conn.execute(
        sa.text(
            "SELECT h.kind, h.target, h.event, h.old_value, h.new_value, h.note, h.at, u.name AS by_name"
            " FROM override_history h JOIN users u ON u.id = h.by_id"
            " WHERE (CAST(:k AS text) IS NULL OR h.kind = :k) AND (CAST(:t AS text) IS NULL OR h.target = :t)"
            " ORDER BY h.at DESC, h.id DESC LIMIT :limit"
        ),
        {"k": kind_name, "t": target, "limit": limit},
    ).all()
    names: dict[tuple[str, str], str | None] = {}
    out = []
    for r in rows:
        kind = REGISTRY.get(r.kind)
        if (r.kind, r.target) not in names:
            names[(r.kind, r.target)] = kind.describe(conn, r.target) if kind else None
        out.append({
            "event": r.event, "kind": r.kind, "kind_label": kind.label if kind else r.kind,
            "target": r.target, "target_name": names[(r.kind, r.target)],
            "old": r.old_value, "new": r.new_value, "old_label": _label(kind, r.old_value), "new_label": _label(kind, r.new_value),
            "note": r.note, "by": r.by_name, "at": r.at.isoformat(),
        })
    return out


# ---- Routes ------------------------------------------------------------------------------------


class NewOverride(BaseModel):
    kind: str = Field(max_length=100)
    target: str = Field(max_length=200)
    value: Any = None
    reason: str | None = Field(default=None, max_length=REASON_MAX)


class Change(BaseModel):
    value: Any = None
    reason: str | None = Field(default=None, max_length=REASON_MAX)


class Lift(BaseModel):
    note: str | None = Field(default=None, max_length=REASON_MAX)


def overrides_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    def run(action, what: str, kind: str, target: str, by, status: int = 200):
        try:
            with engine.begin() as conn:
                done = action(conn)
        except OverrideError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        logs.event(f"override {what}", kind=kind, target=target, by=by.id)
        return JSONResponse(done, status_code=status)

    def read(action):
        try:
            with engine.connect() as conn:
                return action(conn)
        except OverrideError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)

    @router.get("/api/overrides/kinds")
    def kinds(actor=require_super_admin()):
        return {"kinds": [{"name": k.name, "label": k.label, "target_label": k.target_label} for k in REGISTRY.values()]}

    @router.get("/api/overrides")
    def the_live(kind: str | None = None, actor=require_super_admin()):
        return read(lambda conn: {"overrides": live_overrides(conn, kind)})

    @router.get("/api/overrides/history")
    def the_history(kind: str | None = None, target: str | None = None, actor=require_super_admin()):
        return read(lambda conn: {"events": override_history(conn, kind_name=kind, target=target)})

    @router.post("/api/overrides", status_code=201)
    def create(body: NewOverride, actor=require_super_admin()):
        return run(lambda c: set_override(c, body.kind, body.target, body.value, body.reason, actor), "set", body.kind, body.target, actor, 201)

    @router.put("/api/overrides/{kind}/{target}")
    def update(kind: str, target: str, body: Change, actor=require_super_admin()):
        return run(lambda c: change_override(c, kind, target, body.value, body.reason, actor), "changed", kind, target, actor)

    @router.post("/api/overrides/{kind}/{target}/lift")
    def lift(kind: str, target: str, body: Lift | None = None, actor=require_super_admin()):
        return run(lambda c: lift_override(c, kind, target, body.note if body else None, actor), "lifted", kind, target, actor)

    return router
