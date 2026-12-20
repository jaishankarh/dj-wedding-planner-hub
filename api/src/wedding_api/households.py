"""The Households module (Spec 2.1): the only writer of Households, their Contacts and Guests.

    households = Households(engine, clock)
    households.create(actor_id, body)                         -> Household (dict)
    households.get(household_id)                              -> Household or None
    households.search(q=, side=, language=, limit=, offset=)  -> {households, total}
    households.update(actor_id, household_id, body)           -> Household
    households.add_guest(actor_id, household_id, body)        -> Household
    households.update_guest(actor_id, household_id, guest_id, body) -> Household
    households.history(household_id, limit=, offset=)         -> {entries, total}

Every write runs in one transaction that also appends a `household_history` row per change
(actor, how, action, fields with old and new values). Later specs (2.2-2.4, 4.3) call this module
and never write these tables themselves; tickets #136 (Contacts) and #138 (Guest details, removal)
add methods here. Bodies are plain dicts validated here: a bad field raises `Invalid` with one
code per field and never the submitted value. A Household that doesn't exist (or a Guest that
isn't in the Household of the path) raises `NotFound`; a removed one is not found for writes.

Nothing here logs: the route layer logs ids only (ADR-021). History holds values because it is a
database record, not a log.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

SIDES = ("bride", "groom")
LANGUAGES = ("en", "kn", "ta", "hi")
CHANNELS = ("email", "whatsapp", "signal", "telegram", "hand_delivery", "post")
HOWS = ("app", "phone", "in_person", "family_list")  # how details were given; "app" = typed in by staff
NAME_MAX = 200
CITY_MAX = 100
PAGE_MAX = 200

HOUSEHOLD_FIELDS = ("name", "default_side", "preferred_language", "preferred_channel", "home_city")
GUEST_FIELDS = ("name", "side")  # #138 adds Diet, Food and Access Needs, Staff Note


class Invalid(Exception):
    """One code per bad field, e.g. {"name": "required"}. Never carries a submitted value."""

    def __init__(self, fields: dict[str, str]):
        super().__init__("invalid")
        self.fields = fields


class NotFound(Exception):
    pass


# --- validation: each reader returns the clean value or records a code in `errors` -------------


def _name(value, errors: dict, key: str) -> str | None:
    if not isinstance(value, str) or not value.strip():
        errors[key] = "required"
        return None
    if len(value.strip()) > NAME_MAX:
        errors[key] = "too_long"
        return None
    return " ".join(value.split())


def _choice(value, choices, errors: dict, key: str, code: str, optional: bool = False):
    if value is None and optional:
        return None
    if value not in choices:
        errors[key] = code
        return None
    return value


def _city(value, errors: dict) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        errors["home_city"] = "invalid_city"
        return None
    if len(value.strip()) > CITY_MAX:
        errors["home_city"] = "too_long"
        return None
    return " ".join(value.split())


def _household_values(body: dict, errors: dict, partial: bool) -> dict:
    """The Household fields present in `body` (all of them when creating), cleaned."""
    out = {}
    readers = {
        "name": lambda v: _name(v, errors, "name"),
        "default_side": lambda v: _choice(v, SIDES, errors, "default_side", "invalid_side"),
        "preferred_language": lambda v: _choice(v, LANGUAGES, errors, "preferred_language", "invalid_language"),
        "preferred_channel": lambda v: _choice(v, CHANNELS, errors, "preferred_channel", "invalid_channel", optional=True),
        "home_city": lambda v: _city(v, errors),
    }
    defaults = {"preferred_language": "en", "preferred_channel": None, "home_city": None}
    for key, read in readers.items():
        if key in body:
            out[key] = read(body[key])
        elif not partial:
            out[key] = defaults[key] if key in defaults else read(None)
    return out


def _guest_values(body, errors: dict, prefix: str, default_side: str | None, partial: bool) -> dict:
    if not isinstance(body, dict):
        errors[prefix.rstrip(".") or "guest"] = "invalid_guest"
        return {}
    out = {}
    if "name" in body or not partial:
        out["name"] = _name(body.get("name"), errors, f"{prefix}name")
    if "side" in body:
        out["side"] = _choice(body["side"], SIDES, errors, f"{prefix}side", "invalid_side")
    elif not partial:
        out["side"] = default_side
    return out


def _how(body: dict, errors: dict) -> str:
    return _choice(body.get("how", "app"), HOWS, errors, "how", "invalid_how") or "app"


def _check(errors: dict) -> None:
    if errors:
        raise Invalid(errors)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class Households:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock

    # --- writes ---------------------------------------------------------------------------------

    def create(self, actor_id: uuid.UUID, body: dict) -> dict:
        errors: dict[str, str] = {}
        values = _household_values(body, errors, partial=False)
        how = _how(body, errors)
        guests_in = body.get("guests") or []
        if not isinstance(guests_in, list):
            errors["guests"] = "invalid_guests"
            guests_in = []
        guests = [
            _guest_values(g, errors, f"guests.{i}.", values.get("default_side"), partial=False)
            for i, g in enumerate(guests_in)
        ]
        _check(errors)
        now = self._clock()
        household_id = uuid.uuid4()
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO households (id, name, default_side, preferred_language, preferred_channel, home_city,"
                    " created_by, created_at, updated_at)"
                    " VALUES (:id, :name, :default_side, :preferred_language, :preferred_channel, :home_city, :actor, :now, :now)"
                ),
                {"id": household_id, "actor": actor_id, "now": now, **values},
            )
            self._record(conn, household_id, actor_id, how, "household_created", {k: [None, v] for k, v in values.items()}, now)
            for guest in guests:
                self._insert_guest(conn, household_id, actor_id, how, guest, now)
        return self.get(household_id)

    def update(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> dict:
        errors: dict[str, str] = {}
        values = _household_values(body, errors, partial=True)
        how = _how(body, errors)
        if not values and not errors:
            errors["body"] = "nothing_to_change"
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            row = self._lock_household(conn, household_id)
            changes = {k: [getattr(row, k), v] for k, v in values.items() if getattr(row, k) != v}
            if changes:
                sets = ", ".join(f"{k} = :{k}" for k in changes)
                conn.execute(
                    sa.text(f"UPDATE households SET {sets}, updated_at = :now WHERE id = :id"),
                    {"id": household_id, "now": now, **{k: v[1] for k, v in changes.items()}},
                )
                self._record(conn, household_id, actor_id, how, "household_changed", changes, now)
        return self.get(household_id)

    def add_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, body: dict) -> dict:
        errors: dict[str, str] = {}
        how = _how(body, errors)
        with self._engine.begin() as conn:
            row = self._lock_household(conn, household_id)
            guest = _guest_values(body, errors, "", row.default_side, partial=False)
            _check(errors)
            self._insert_guest(conn, household_id, actor_id, how, guest, self._clock())
        return self.get(household_id)

    def update_guest(self, actor_id: uuid.UUID, household_id: uuid.UUID, guest_id: uuid.UUID, body: dict) -> dict:
        errors: dict[str, str] = {}
        how = _how(body, errors)
        values = _guest_values(body, errors, "", None, partial=True)
        if not values and not errors:
            errors["body"] = "nothing_to_change"
        _check(errors)
        now = self._clock()
        with self._engine.begin() as conn:
            self._lock_household(conn, household_id)
            row = conn.execute(
                sa.text(
                    f"SELECT {', '.join(GUEST_FIELDS)} FROM guests"
                    " WHERE id = :g AND household_id = :h AND removed_at IS NULL FOR UPDATE"
                ),
                {"g": guest_id, "h": household_id},
            ).one_or_none()
            if row is None:
                raise NotFound
            changes = {k: [getattr(row, k), v] for k, v in values.items() if getattr(row, k) != v}
            if changes:
                sets = ", ".join(f"{k} = :{k}" for k in changes)
                conn.execute(
                    sa.text(f"UPDATE guests SET {sets}, updated_at = :now WHERE id = :id"),
                    {"id": guest_id, "now": now, **{k: v[1] for k, v in changes.items()}},
                )
                self._record(conn, household_id, actor_id, how, "guest_changed", changes, now, guest_id=guest_id)
        return self.get(household_id)

    # --- reads ----------------------------------------------------------------------------------

    def get(self, household_id: uuid.UUID) -> dict | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT id, name, default_side, preferred_language, preferred_channel, home_city, created_at, removed_at"
                    " FROM households WHERE id = :id"
                ),
                {"id": household_id},
            ).one_or_none()
            if row is None:
                return None
            guests = conn.execute(
                sa.text(
                    "SELECT id, name, side, diet, food_needs, access_needs, staff_note, origin FROM guests"
                    " WHERE household_id = :id AND removed_at IS NULL ORDER BY lower(name), id"
                ),
                {"id": household_id},
            ).all()
        return {
            "id": str(row.id),
            "name": row.name,
            "default_side": row.default_side,
            "preferred_language": row.preferred_language,
            "preferred_channel": row.preferred_channel,
            "home_city": row.home_city,
            "created_at": _iso(row.created_at),
            "removed": row.removed_at is not None,
            "guests": [
                {
                    "id": str(g.id),
                    "name": g.name,
                    "side": g.side,
                    "diet": g.diet,
                    "food_needs": list(g.food_needs),
                    "access_needs": list(g.access_needs),
                    "staff_note": g.staff_note,
                    "origin": g.origin,
                }
                for g in guests
            ],
            "contacts": [],  # #136
            "warnings": [],  # #136 (unreachable_on_preferred_channel), #140 (over_size_cap)
        }

    def search(
        self, q: str | None = None, side: str | None = None, language: str | None = None, limit: int = 50, offset: int = 0
    ) -> dict:
        """Live Households, by name. `q` matches the Household's or a live Guest's name (any case);
        `side` matches the default Side or any live Guest's Side; `language` the Preferred Language."""
        errors: dict[str, str] = {}
        if side is not None:
            _choice(side, SIDES, errors, "side", "invalid_side")
        if language is not None:
            _choice(language, LANGUAGES, errors, "language", "invalid_language")
        if not (1 <= limit <= PAGE_MAX):
            errors["limit"] = "invalid_limit"
        if offset < 0:
            errors["offset"] = "invalid_offset"
        _check(errors)
        where = ["h.removed_at IS NULL"]
        params: dict = {"limit": limit, "offset": offset}
        if q and q.strip():
            params["q"] = "%" + q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append(
                "(lower(h.name) LIKE :q OR EXISTS (SELECT 1 FROM guests g WHERE g.household_id = h.id"
                " AND g.removed_at IS NULL AND lower(g.name) LIKE :q))"
            )
        if side:
            params["side"] = side
            where.append(
                "(h.default_side = :side OR EXISTS (SELECT 1 FROM guests g WHERE g.household_id = h.id"
                " AND g.removed_at IS NULL AND g.side = :side))"
            )
        if language:
            params["language"] = language
            where.append("h.preferred_language = :language")
        clause = " AND ".join(where)
        with self._engine.connect() as conn:
            total = conn.execute(sa.text(f"SELECT count(*) FROM households h WHERE {clause}"), params).scalar_one()
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city,"
                    " count(g.id) FILTER (WHERE g.side = 'bride') AS bride,"
                    " count(g.id) FILTER (WHERE g.side = 'groom') AS groom"
                    " FROM households h LEFT JOIN guests g ON g.household_id = h.id AND g.removed_at IS NULL"
                    f" WHERE {clause} GROUP BY h.id ORDER BY lower(h.name), h.id LIMIT :limit OFFSET :offset"
                ),
                params,
            ).all()
        return {
            "households": [
                {
                    "id": str(r.id),
                    "name": r.name,
                    "default_side": r.default_side,
                    "preferred_language": r.preferred_language,
                    "preferred_channel": r.preferred_channel,
                    "home_city": r.home_city,
                    "guest_count": r.bride + r.groom,
                    "sides": {"bride": r.bride, "groom": r.groom},
                    "warnings": [],
                }
                for r in rows
            ],
            "total": total,
        }

    def history(self, household_id: uuid.UUID, limit: int = 50, offset: int = 0) -> dict:
        """Newest first. Readable for a removed Household too."""
        if not (1 <= limit <= PAGE_MAX) or offset < 0:
            raise Invalid({"limit": "invalid_limit"} if not (1 <= limit <= PAGE_MAX) else {"offset": "invalid_offset"})
        with self._engine.connect() as conn:
            if conn.execute(sa.text("SELECT 1 FROM households WHERE id = :id"), {"id": household_id}).first() is None:
                raise NotFound
            total = conn.execute(
                sa.text("SELECT count(*) FROM household_history WHERE household_id = :id"), {"id": household_id}
            ).scalar_one()
            rows = conn.execute(
                sa.text(
                    "SELECT e.id, e.at, e.action, e.how, e.guest_id, e.contact_id, e.changes, e.actor_id, u.name AS actor_name"
                    " FROM household_history e LEFT JOIN users u ON u.id = e.actor_id"
                    " WHERE e.household_id = :id ORDER BY e.seq DESC LIMIT :limit OFFSET :offset"
                ),
                {"id": household_id, "limit": limit, "offset": offset},
            ).all()
        return {
            "entries": [
                {
                    "id": str(r.id),
                    "at": _iso(r.at),
                    "action": r.action,
                    "how": r.how,
                    "actor": {"id": str(r.actor_id), "name": r.actor_name} if r.actor_id else None,
                    "guest_id": str(r.guest_id) if r.guest_id else None,
                    "contact_id": str(r.contact_id) if r.contact_id else None,
                    "changes": r.changes,
                }
                for r in rows
            ],
            "total": total,
        }

    # --- internals ------------------------------------------------------------------------------

    @staticmethod
    def _lock_household(conn: sa.Connection, household_id: uuid.UUID):
        """The live Household row, locked for the rest of the transaction; NotFound otherwise."""
        row = conn.execute(
            sa.text(
                f"SELECT {', '.join(HOUSEHOLD_FIELDS)} FROM households WHERE id = :id AND removed_at IS NULL FOR UPDATE"
            ),
            {"id": household_id},
        ).one_or_none()
        if row is None:
            raise NotFound
        return row

    def _insert_guest(self, conn, household_id, actor_id, how, guest: dict, now: datetime) -> uuid.UUID:
        guest_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO guests (id, household_id, name, side, origin, added_by, created_at, updated_at)"
                " VALUES (:id, :household, :name, :side, 'staff', :actor, :now, :now)"
            ),
            {"id": guest_id, "household": household_id, "actor": actor_id, "now": now, **guest},
        )
        self._record(conn, household_id, actor_id, how, "guest_added", {k: [None, v] for k, v in guest.items()}, now, guest_id=guest_id)
        return guest_id

    @staticmethod
    def _record(conn, household_id, actor_id, how, action, changes: dict, at: datetime, guest_id=None, contact_id=None) -> None:
        """One Household history entry. `changes` is {field: [old, new]}, stored as {field: {old, new}}."""
        conn.execute(
            sa.text(
                "INSERT INTO household_history (id, household_id, guest_id, contact_id, actor_id, how, action, changes, at)"
                " VALUES (:id, :household, :guest, :contact, :actor, :how, :action, :changes, :at)"
            ).bindparams(sa.bindparam("changes", type_=JSONB)),
            {
                "id": uuid.uuid4(), "household": household_id, "guest": guest_id, "contact": contact_id,
                "actor": actor_id, "how": how, "action": action,
                "changes": {k: {"old": old, "new": new} for k, (old, new) in changes.items()}, "at": at,
            },
        )
