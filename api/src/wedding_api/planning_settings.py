"""Super Admin settings: the planning rules (Spec 1.2), and the one place later specs read them.

    size_cap(conn)                 the current Household Size Cap (Spec 2.1 enforces it)
    bands(conn)                    the Age Group bands: {child_from, teen_from, adult_from}
    age_group(conn, age)           "infant", "child", "teen" or "adult" for a whole age in years
    families_names(conn)           how the families are named in the Privacy Notice (#208), or None
    effective_quota(conn, person)  {"quota", "source": "own" | "role_default"}, or None (Coordinators)
    worst_case(conn)               {"quotas", "size_cap", "guests"}: active proposers' Quotas x Size Cap

Every read goes to the database (nothing cached), so a change applies on the very next request.
Every write validates here (never in routes) and records one `settings_history` row per changed
value in the same transaction. Writes raise `SettingsError` (a code naming the rule broken, and
an HTTP status) and change nothing.

    GET /api/planning-rules     the rules every staff person works within (signed in; no Quotas)
    GET /api/planning-rules/age-group/{age}   the Age Group for that age, from the current bands (signed in)
    GET /api/settings           all settings (manage_settings, i.e. the Super Admin)
    PUT /api/settings           change some of them
    GET /api/settings/history   every change, newest first (?setting=, ?person=)
    GET /api/settings/quotas    active proposers with their effective Quota and its source (?q=, ?role=)
    PUT /api/settings/quotas/{person_id}      set a person's own Quota
    DELETE /api/settings/quotas/{person_id}   clear it: they fall back to their Role's Default Quota
    GET /api/my-quota           the caller's own Quota only (signed in)

Logs carry setting names and ids only (ADR-021).
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import logs
from .route_policy import parse_uuid, require, signed_in_user


SIZE_CAP_RANGE = (1, 50)
BAND_EDGES = ("child_from", "teen_from", "adult_from")
BANDS_MAX = 25
AGE_MAX = 130
AGE_GROUPS = ("infant", "child", "teen", "adult")
AGE_GROUP_LABELS = {"infant": "Infant", "child": "Child", "teen": "Teen", "adult": "Adult"}
PROPOSING_ROLES = ("super_admin", "admin", "inviter")  # Coordinators have no Quota
QUOTA_RANGE = (0, 1000)
FAMILIES_NAMES_MAX = 120
ROLE_LABELS = {"super_admin": "Super Admin", "admin": "Admin", "inviter": "Inviter"}

LABELS = {
    "size_cap": "Household Size Cap",
    "child_from": "Child from (age)",
    "teen_from": "Teen from (age)",
    "adult_from": "Adult from (age)",
    "person_quota": "Invitation Quota",
    "sending_account": "Sending Account",
    "daily_budget": "Daily email budget",
    **{f"default_quota_{role}": f"Default Quota ({label})" for role, label in ROLE_LABELS.items()},
    "help_number_name": "Help Number name",  # text settings (Spec 5.1, #273): old_text / new_text
    "help_number_phone": "Help Number phone",
    "rate_answered_elsewhere": "Headcount rate: answered for another Ceremony",
    "rate_local_silent": "Headcount rate: local, no answer",
    "rate_out_of_town_silent": "Headcount rate: out of town, no answer",
    "ai_fallback": "Headcount AI: fallback outside India",
    "families_names": "Families' names in the Privacy Notice",  # text (Spec 4.1, #208)
}


class SettingsError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


# ---- The service later specs call ---------------------------------------------------------------


def size_cap(conn: sa.Connection) -> int:
    return conn.execute(sa.text("SELECT household_size_cap FROM planning_settings WHERE id = 1")).scalar_one()


def families_names(conn: sa.Connection) -> str | None:
    return conn.execute(sa.text("SELECT families_names FROM planning_settings WHERE id = 1")).scalar_one()


_ROW = "SELECT household_size_cap, child_from, teen_from, adult_from FROM planning_settings WHERE id = 1"


def _row(conn: sa.Connection):
    return conn.execute(sa.text(_ROW)).one()


def bands(conn: sa.Connection) -> dict:
    row = _row(conn)
    return {edge: getattr(row, edge) for edge in BAND_EDGES}


def group_for(edges: dict, age: int) -> str:
    """The Age Group for a whole age in years under these bands (below Child from is Infant)."""
    if age >= edges["adult_from"]:
        return "adult"
    if age >= edges["teen_from"]:
        return "teen"
    if age >= edges["child_from"]:
        return "child"
    return "infant"


def age_group(conn: sa.Connection, age: int) -> str:
    """For Specs 2.1, 4.3 and 8.1: Age Groups are derived on read from the current bands, never stored."""
    return group_for(bands(conn), age)


def rules(conn: sa.Connection) -> dict:
    """What every signed-in staff person may see: no Quotas, no personal data."""
    row = _row(conn)
    return {"size_cap": row.household_size_cap, "bands": {edge: getattr(row, edge) for edge in BAND_EDGES}}


def default_quotas(conn: sa.Connection) -> dict[str, int]:
    rows = dict(conn.execute(sa.text("SELECT role, quota FROM default_quotas")).all())
    return {role: rows[role] for role in PROPOSING_ROLES}


def effective_quota(conn: sa.Connection, person_id) -> dict | None:
    """For Specs 2.2 and 2.3: a person's own Quota, else their Role's Default Quota; None for a Coordinator
    (or anyone not in a proposing Role). Counts Households, not people. Read fresh every call."""
    row = conn.execute(
        sa.text(
            "SELECT u.role, p.quota AS own, d.quota AS role_default FROM users u"
            " LEFT JOIN person_quotas p ON p.user_id = u.id LEFT JOIN default_quotas d ON d.role = u.role WHERE u.id = :id"
        ),
        {"id": person_id},
    ).one_or_none()
    if row is None or row.role not in PROPOSING_ROLES:
        return None
    if row.own is not None:
        return {"quota": row.own, "source": "own"}
    return {"quota": row.role_default, "source": "role_default"}


_PROPOSERS = (
    "SELECT u.id, u.name, u.role, u.active, p.quota AS own, d.quota AS role_default, COALESCE(p.quota, d.quota) AS quota"
    " FROM users u JOIN default_quotas d ON d.role = u.role LEFT JOIN person_quotas p ON p.user_id = u.id"
    " WHERE u.active"
)


def proposers(conn: sa.Connection, *, q: str | None = None, role: str | None = None) -> list[dict]:
    rows = conn.execute(
        sa.text(
            _PROPOSERS + " AND (CAST(:role AS text) IS NULL OR u.role = :role)"
            " AND (CAST(:q AS text) IS NULL OR strpos(lower(u.name), lower(:q)) > 0) ORDER BY lower(u.name), u.id"
        ),
        {"role": role, "q": (q or "").strip() or None},
    ).all()
    return [
        {
            "id": str(r.id), "name": r.name, "role": r.role, "quota": r.quota,
            "source": "own" if r.own is not None else "role_default", "role_default": r.role_default,
        }
        for r in rows
    ]


def worst_case(conn: sa.Connection) -> dict:
    """The ceiling the rules allow (ADR-009): every active proposer's effective Quota added up, times the Size Cap.
    A deactivated person's or a non-proposer's own Quota is kept but not counted."""
    quotas = conn.execute(sa.text(f"SELECT COALESCE(sum(quota), 0) FROM ({_PROPOSERS}) proposers")).scalar_one()
    cap = size_cap(conn)
    return {"quotas": int(quotas), "size_cap": cap, "guests": int(quotas) * cap}


def all_settings(conn: sa.Connection) -> dict:
    return {**rules(conn), "default_quotas": default_quotas(conn), "worst_case": worst_case(conn),
            "families_names": families_names(conn)}


def _record(conn: sa.Connection, setting: str, old, new, by, person_id=None) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO settings_history (setting, person_id, old_value, new_value, changed_by)"
            " VALUES (:s, :p, :old, :new, :by)"
        ),
        {"s": setting, "p": person_id, "old": old, "new": new, "by": by.id},
    )


def record_change(conn: sa.Connection, setting: str, old: int | None, new: int | None, by) -> None:
    """One `settings_history` row for a number another module keeps (the Headcount rates, Spec 6c.1)."""
    _record(conn, setting, old, new, by)


def record_text_change(conn: sa.Connection, setting: str, old: str | None, new: str | None, by) -> None:
    """One `settings_history` row for a setting that is a choice, not a number (the Sending Account, Spec 4.5)."""
    conn.execute(
        sa.text(
            "INSERT INTO settings_history (setting, old_text, new_text, changed_by) VALUES (:s, :old, :new, :by)"
        ),
        {"s": setting, "old": old, "new": new, "by": by.id},
    )


def _whole(value, low: int, high: int, code: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SettingsError(code)
    return value


class Changes(BaseModel):
    model_config = {"strict": True}  # "18" is not 18

    size_cap: int | None = None
    child_from: int | None = None
    teen_from: int | None = None
    adult_from: int | None = None
    default_quotas: dict[str, int] | None = None
    families_names: str | None = None  # left out: unchanged; "" clears


def _check_bands(edges: dict) -> None:
    if edges["child_from"] < 1:
        raise SettingsError("no_infant_band")
    if edges["adult_from"] > BANDS_MAX:
        raise SettingsError("adult_from_out_of_range")
    if not edges["child_from"] < edges["teen_from"] < edges["adult_from"]:
        raise SettingsError("bands_out_of_order")


def change(conn: sa.Connection, changes: Changes, by) -> list[str]:
    """Validate everything first, then apply what's given; returns the names of the settings that changed."""
    current = conn.execute(sa.text(_ROW + " FOR UPDATE")).one()
    new = {"size_cap": current.household_size_cap, **{edge: getattr(current, edge) for edge in BAND_EDGES}}
    if changes.size_cap is not None:
        new["size_cap"] = _whole(changes.size_cap, *SIZE_CAP_RANGE, "size_cap_out_of_range")
    for edge in BAND_EDGES:
        if getattr(changes, edge) is not None:
            new[edge] = getattr(changes, edge)
    _check_bands(new)
    quotas = dict(changes.default_quotas or {})
    for role, quota in quotas.items():
        if role not in PROPOSING_ROLES:
            raise SettingsError("not_a_proposing_role")
        _whole(quota, *QUOTA_RANGE, "quota_out_of_range")
    if changes.families_names is not None:
        named = " ".join(changes.families_names.split()) or None
        if named is not None and len(named) > FAMILIES_NAMES_MAX:
            raise SettingsError("families_names_too_long")
    old = {"size_cap": current.household_size_cap, **{edge: getattr(current, edge) for edge in BAND_EDGES}}
    changed = [name for name in ("size_cap", *BAND_EDGES) if new[name] != old[name]]
    if changed:
        conn.execute(
            sa.text(
                "UPDATE planning_settings SET household_size_cap = :size_cap, child_from = :child_from, teen_from = :teen_from,"
                " adult_from = :adult_from, updated_at = now(), updated_by = :by WHERE id = 1"
            ),
            {**new, "by": by.id},
        )
        for name in changed:
            _record(conn, name, old[name], new[name], by)
    if changes.families_names is not None:
        previous = families_names(conn)  # the row is locked above
        if named != previous:
            conn.execute(
                sa.text("UPDATE planning_settings SET families_names = :n, updated_at = now(), updated_by = :by WHERE id = 1"),
                {"n": named, "by": by.id},
            )
            record_text_change(conn, "families_names", previous, named, by)
            changed.append("families_names")
    current_defaults = default_quotas(conn)
    for role in PROPOSING_ROLES:
        if role in quotas and quotas[role] != current_defaults[role]:
            conn.execute(
                sa.text("UPDATE default_quotas SET quota = :q, updated_at = now(), updated_by = :by WHERE role = :r"),
                {"q": quotas[role], "by": by.id, "r": role},
            )
            _record(conn, f"default_quota_{role}", current_defaults[role], quotas[role], by)
            changed.append(f"default_quota_{role}")
    return changed


def _quota_person(conn: sa.Connection, person_id):
    person = conn.execute(sa.text("SELECT id, role FROM users WHERE id = :id FOR UPDATE"), {"id": person_id}).one_or_none() if person_id else None
    if person is None:
        raise SettingsError("person_not_found", 404)
    return person


def set_person_quota(conn: sa.Connection, person_id, quota, by) -> dict:
    person = _quota_person(conn, person_id)
    if person.role not in PROPOSING_ROLES:
        raise SettingsError("no_quota_for_coordinators")
    new = _whole(quota, *QUOTA_RANGE, "quota_out_of_range")
    old = conn.execute(sa.text("SELECT quota FROM person_quotas WHERE user_id = :id"), {"id": person.id}).scalar()
    if old != new:
        conn.execute(
            sa.text(
                "INSERT INTO person_quotas (user_id, quota, set_by) VALUES (:id, :q, :by)"
                " ON CONFLICT (user_id) DO UPDATE SET quota = :q, set_by = :by, set_at = now()"
            ),
            {"id": person.id, "q": new, "by": by.id},
        )
        _record(conn, "person_quota", old, new, by, person.id)
    return effective_quota(conn, person.id)


def clear_person_quota(conn: sa.Connection, person_id, by) -> dict | None:
    person = _quota_person(conn, person_id)
    old = conn.execute(sa.text("DELETE FROM person_quotas WHERE user_id = :id RETURNING quota"), {"id": person.id}).scalar()
    if old is not None:
        _record(conn, "person_quota", old, None, by, person.id)
    return effective_quota(conn, person.id)


class OwnQuota(BaseModel):
    model_config = {"strict": True}

    quota: int


def history(conn: sa.Connection, *, setting: str | None = None, person_id=None, limit: int = 200) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT h.setting, h.person_id, p.name AS person_name, h.old_value, h.new_value, h.old_text, h.new_text,"
            " b.name AS by_name, h.changed_at"
            " FROM settings_history h JOIN users b ON b.id = h.changed_by LEFT JOIN users p ON p.id = h.person_id"
            " WHERE (CAST(:s AS text) IS NULL OR h.setting = :s) AND (CAST(:p AS uuid) IS NULL OR h.person_id = :p)"
            " ORDER BY h.changed_at DESC, h.id DESC LIMIT :limit"
        ),
        {"s": setting, "p": person_id, "limit": limit},
    ).all()
    return [
        {
            "setting": r.setting,
            "setting_label": LABELS.get(r.setting, r.setting),
            "person": {"id": str(r.person_id), "name": r.person_name} if r.person_id else None,
            "old": r.old_text if r.old_value is None and r.old_text is not None else r.old_value,
            "new": r.new_text if r.new_value is None and r.new_text is not None else r.new_value,
            "by": r.by_name,
            "at": r.changed_at.isoformat(),
        }
        for r in rows
    ]


# ---- Routes ------------------------------------------------------------------------------------


def settings_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/planning-rules")
    def planning_rules(request: Request):
        signed_in_user(request)
        with engine.connect() as conn:
            return rules(conn)

    @router.get("/api/planning-rules/age-group/{age}")
    def the_age_group(age: str, request: Request):
        signed_in_user(request)
        if not age.isdigit() or int(age) > AGE_MAX:
            return JSONResponse({"error": "invalid_age"}, status_code=422)
        with engine.connect() as conn:
            group = age_group(conn, int(age))
        return {"age": int(age), "age_group": group, "label": AGE_GROUP_LABELS[group]}

    @router.get("/api/settings")
    def read(actor=require("manage_settings")):
        with engine.connect() as conn:
            return all_settings(conn)

    @router.put("/api/settings")
    def write(body: Changes, actor=require("manage_settings")):
        try:
            with engine.begin() as conn:
                changed = change(conn, body, actor)
                result = all_settings(conn)
        except SettingsError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        if changed:
            logs.event("settings changed", count=len(changed), by=actor.id)
        return result

    @router.get("/api/settings/quotas")
    def the_proposers(q: str | None = None, role: str | None = None, actor=require("manage_settings")):
        if role is not None and role not in PROPOSING_ROLES:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"people": proposers(conn, q=q, role=role)}

    def quota_write(action, person_id: str, actor, what: str):
        try:
            with engine.begin() as conn:
                result = action(conn, parse_uuid(person_id))
        except SettingsError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        logs.event(f"quota {what}", person=parse_uuid(person_id), by=actor.id)
        return result or {"quota": None, "source": None}

    @router.put("/api/settings/quotas/{person_id}")
    def set_quota(person_id: str, body: OwnQuota, actor=require("manage_settings")):
        return quota_write(lambda conn, pid: set_person_quota(conn, pid, body.quota, actor), person_id, actor, "set")

    @router.delete("/api/settings/quotas/{person_id}")
    def clear_quota(person_id: str, actor=require("manage_settings")):
        return quota_write(lambda conn, pid: clear_person_quota(conn, pid, actor), person_id, actor, "cleared")

    @router.get("/api/my-quota")
    def mine(request: Request):
        user = signed_in_user(request)  # only ever the caller: no parameter names anyone else
        with engine.connect() as conn:
            return effective_quota(conn, user.id) or {"quota": None, "source": None}

    @router.get("/api/settings/history")
    def the_history(setting: str | None = None, person: str | None = None, actor=require("manage_settings")):
        person_id = parse_uuid(person) if person else None
        if person and person_id is None:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"changes": history(conn, setting=setting, person_id=person_id)}

    return router
