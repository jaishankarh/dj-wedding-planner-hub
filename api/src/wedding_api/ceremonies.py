"""Ceremonies and Ceremony Kinds (Spec 3.1): the only writer of Ceremony rows, and the one read
interface later specs use (the Household Link, Invitations, Bookings never query these tables).

    kinds(conn)                     both Ceremony Kinds with their default cities
    city_suggestions(conn)          the Kinds' default cities plus every city in use, de-duplicated
    ceremonies(conn)                every Ceremony not removed, in programme order
    ceremony(conn, ceremony_id)     one Ceremony (or None if unknown or removed)
    first_ceremony_date(conn)       C: the earliest date among dated Ceremonies, or None
    is_dated(conn, ceremony_id)     has it a date? (ADR-019: travel and stay questions open only then)
    add(conn, body, by)             a new Ceremony: name and Kind; city from the Kind; nothing announced
    edit(conn, ceremony_id, body, by)   rename it or change its Kind (the city never moves)
    set_kind_city(conn, kind, body, by) change a Kind's default city (new Ceremonies only; #182)
    kind_history(conn)              every Kind default-city change, newest first
    LISTED_SQL                      the Ceremonies still listed, as a subquery to join (alias it `c`; order
                                    with PROGRAMME_ORDER): for SQL that must join, e.g. the Invitation resolver

A Ceremony's **schedule** is its date, start time, venue and city. No route writes it: a create or
edit naming any of them is `schedule_change_required`. Only a confirmed Schedule Change does
(`schedule_changes.py`, #184), through `apply_schedule`. Writes raise `CeremonyError` (a code and an HTTP status) and change nothing.

    GET   /api/ceremonies                   the programme (signed in: every staff Role)
    GET   /api/ceremonies/{ceremony_id}     one Ceremony with its schedule history and waiting proposal (signed in)
    GET   /api/ceremony-kinds               the Kinds and city suggestions (signed in)
    POST  /api/ceremonies                   add one (manage_setup)
    PATCH /api/ceremonies/{ceremony_id}     rename it or change its Kind (manage_setup)
    PATCH /api/ceremony-kinds/{kind}        a Kind's default city (set_ceremony_kind_city: the Super Admin)
    GET   /api/ceremony-kinds/history       every such change (set_ceremony_kind_city)

A Ceremony's **name** is staff-written fixed text: adding or renaming one registers it with the
translation layer (`translations.register`, key `ceremony.<id>.name`) in the same transaction, and the
route machine-translates it right after the commit; a provider failure leaves it pending (Guests see
English) and never fails the save (#170). Venues and cities are names of places: never translated.
Guest-facing reads use `for_guest(conn, ceremony_id, language)` (#190): the whole Ceremony in a
Guest's language, the one render function; `name_in` is the name alone.

Logs carry ids, field names and outcomes only: never names, venues or cities (ADR-021).
"""

from __future__ import annotations

import uuid
from datetime import date, time

import sqlalchemy as sa
from babel.dates import format_date, format_time
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import logs, translations
from .route_policy import parse_uuid, require, signed_in_user

logs.register_field("code", "enum")
logs.register_field("ceremony", "id")

SCHEDULE_FIELDS = ("date", "start_time", "venue", "venue_place_id", "city")
EDITABLE_FIELDS = ("name", "kind")
NAME_MAX = 80
CITY_MAX = 60
VENUE_MAX = 120


class CeremonyError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


# ---- Reads ---------------------------------------------------------------------------------------

_SELECT = (
    "SELECT c.id, c.name, c.kind, k.label AS kind_label, k.default_city, c.city, c.date, c.start_time, c.venue,"
    " c.venue_place_id, vp.name AS venue_place_name, vp.lat AS venue_place_lat, vp.lng AS venue_place_lng,"
    " vp.pin_source AS venue_place_pin_source,"
    " (SELECT s.id FROM schedule_changes s WHERE s.ceremony_id = c.id AND s.status = 'proposed') AS proposed_change_id"
    " FROM ceremonies c JOIN ceremony_kinds k ON k.key = c.kind LEFT JOIN places vp ON vp.id = c.venue_place_id WHERE c.removed_at IS NULL"
)
PROGRAMME_ORDER = " ORDER BY c.date NULLS LAST, c.start_time NULLS LAST, c.created_at, c.name, c.id"

# The Ceremonies Spec 3.1 still lists (not removed), as a subquery another module joins where a
# function call can't go (Spec 3.3's Invitation resolver). Columns: id, name, kind, city, date,
# start_time, created_at. A Ceremony removed here drops out of every query joining it.
LISTED_SQL = "SELECT id, name, kind, city, date, start_time, created_at FROM ceremonies WHERE removed_at IS NULL"


def _time(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value is not None else None


def _venue_place(row) -> dict | None:
    """The venue Place for staff reads only (#308): never part of anything a Magic Link returns."""
    if row.venue_place_id is None:
        return None
    return {
        "id": str(row.venue_place_id),
        "name": row.venue_place_name,
        "lat": float(row.venue_place_lat) if row.venue_place_lat is not None else None,
        "lng": float(row.venue_place_lng) if row.venue_place_lng is not None else None,
        "pin_source": row.venue_place_pin_source,
    }


def _shape(row) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "kind_label": row.kind_label,
        "city": row.city,
        "date": row.date.isoformat() if row.date is not None else None,
        "start_time": _time(row.start_time),
        "venue": row.venue,
        "venue_place": _venue_place(row),
        "dated": row.date is not None,
        "has_proposed_change": row.proposed_change_id is not None,
    }


def schedule_of(row) -> dict:
    """A Ceremony's schedule as text: {date, start_time, venue, city} (null date: Date to be announced)."""
    return {
        "date": row.date.isoformat() if row.date is not None else None,
        "start_time": _time(row.start_time),
        "venue": row.venue,
        "venue_place_id": str(row.venue_place_id) if row.venue_place_id is not None else None,
        "city": row.city,
    }


def kinds(conn: sa.Connection) -> list[dict]:
    rows = conn.execute(sa.text("SELECT key, label, default_city FROM ceremony_kinds ORDER BY key")).all()
    return [{"key": r.key, "label": r.label, "default_city": r.default_city} for r in rows]


def city_suggestions(conn: sa.Connection) -> list[str]:
    """The Kinds' default cities first, then every city a Ceremony uses, one spelling per city (case-insensitive)."""
    rows = conn.execute(
        sa.text(
            "SELECT default_city AS city, 0 AS rank FROM ceremony_kinds"
            " UNION ALL SELECT city, 1 FROM ceremonies WHERE removed_at IS NULL ORDER BY rank, city"
        )
    ).all()
    seen: dict[str, str] = {}
    for row in rows:
        seen.setdefault(row.city.casefold(), row.city)
    return list(seen.values())


def ceremonies(conn: sa.Connection) -> list[dict]:
    return [_shape(r) for r in conn.execute(sa.text(_SELECT + PROGRAMME_ORDER)).all()]


def _row(conn: sa.Connection, ceremony_id, lock: bool = False):
    if ceremony_id is None:
        return None
    sql = _SELECT + " AND c.id = :id" + (" FOR UPDATE OF c" if lock else "")
    return conn.execute(sa.text(sql), {"id": ceremony_id}).one_or_none()


def ceremony(conn: sa.Connection, ceremony_id) -> dict | None:
    row = _row(conn, ceremony_id)
    return _shape(row) if row is not None else None


def locked_schedule(conn: sa.Connection, ceremony_id) -> dict | None:
    """The Ceremony's schedule, locking its row until the transaction ends (for the Schedule Change module)."""
    row = _row(conn, ceremony_id, lock=True)
    return schedule_of(row) if row is not None else None


def apply_schedule(conn: sa.Connection, ceremony_id, schedule: dict) -> None:
    """Write a whole schedule. Internal: only a confirmed Schedule Change calls this (no route does)."""
    conn.execute(
        sa.text(
            "UPDATE ceremonies SET date = CAST(:date AS date), start_time = CAST(:start_time AS time), venue = :venue, venue_place_id = CAST(:venue_place_id AS uuid), city = :city"
            " WHERE id = :id AND removed_at IS NULL"
        ),
        {**schedule, "id": ceremony_id},
    )


def name_key(ceremony_id) -> str:
    return translations.owner_key("ceremony", ceremony_id, "name")


def name_in(conn: sa.Connection, ceremony_id, language: str | None) -> str:
    """The Ceremony's name as Guests read it in `language` (correction, else machine text, else English)."""
    return translations.text(conn, name_key(ceremony_id), language)


def for_guest(conn: sa.Connection, ceremony_id, language: str | None) -> dict | None:
    """A Ceremony as a Guest reads it in `language` (en, kn, ta or hi; anything else is English): the one
    render function Guest pages and messages call (Specs 4.3, 4.4, 5.4), never formatting a Ceremony
    themselves. Its name through the translation layer; its date and start time the way that language
    writes them (CLDR, as the web's `Intl` does); the Date and Venue to be announced labels from the
    Catalogue. Venue and city are place names, never translated. None if unknown or removed. Never calls
    the translation provider and logs nothing of what it renders."""
    row = _row(conn, ceremony_id)
    if row is None:
        return None
    language = language if language in translations.LANGUAGES else "en"
    where = f"{language}_IN"
    return {
        "id": str(row.id),
        "name": name_in(conn, row.id, language),
        "kind": row.kind,
        "dated": row.date is not None,
        "date": format_date(row.date, "full", locale=where) if row.date is not None else translations.text(conn, "ceremony.date_tba", language),
        "start_time": format_time(row.start_time, "short", locale=where) if row.date is not None and row.start_time is not None else None,
        "venue": row.venue if row.venue is not None else translations.text(conn, "ceremony.venue_tba", language),
        "venue_tba": row.venue is None,
        "city": row.city,
    }


def register_name(conn: sa.Connection, ceremony_id, name: str) -> str:
    """Register a Ceremony's name for translation (in the caller's transaction); returns its key."""
    return translations.register(conn, "ceremony", ceremony_id, "name", name)


def first_ceremony_date(conn: sa.Connection) -> date | None:
    """C: the earliest date among Ceremonies that are dated and not removed. A Date to be announced
    Ceremony never holds C back; with none dated there is no C."""
    return conn.execute(sa.text("SELECT min(date) FROM ceremonies WHERE removed_at IS NULL")).scalar()


def day_of(conn: sa.Connection, ceremony_id, lock: bool = False):
    """One Ceremony's id, name, date and removed_at, removed or not, for modules that follow its day
    (Ceremony Hot Periods). `lock` holds its row until the transaction ends."""
    sql = "SELECT id, name, date, removed_at FROM ceremonies WHERE id = :id" + (" FOR UPDATE" if lock else "")
    return conn.execute(sa.text(sql), {"id": ceremony_id}).one_or_none()


def dated_days(conn: sa.Connection) -> list:
    """Every dated Ceremony that isn't removed: id, name, date."""
    return conn.execute(sa.text("SELECT id, name, date FROM ceremonies WHERE date IS NOT NULL AND removed_at IS NULL")).all()


def exists(conn: sa.Connection, ceremony_id, *, include_removed: bool = False) -> bool:
    """Whether a Ceremony with this id exists (a removed one only when asked), so other modules never query the tables."""
    if ceremony_id is None:
        return False
    sql = "SELECT 1 FROM ceremonies WHERE id = :id" + ("" if include_removed else " AND removed_at IS NULL")
    return conn.execute(sa.text(sql), {"id": ceremony_id}).first() is not None


def name_sql(column: str) -> str:
    """A SQL expression for the name of the Ceremony whose id is in `column` (null if none), so another
    module can show a Ceremony's name without querying the Ceremony tables itself."""
    return f"(SELECT c.name FROM ceremonies c WHERE c.id = {column})"


def is_dated(conn: sa.Connection, ceremony_id) -> bool:
    row = _row(conn, ceremony_id)
    return row is not None and row.date is not None


def programme(conn: sa.Connection) -> dict:
    listing = ceremonies(conn)
    first = first_ceremony_date(conn)
    return {
        "ceremonies": listing,
        "first_ceremony_date": first.isoformat() if first else None,
        "undated_count": sum(1 for c in listing if not c["dated"]),
    }


# ---- Writes --------------------------------------------------------------------------------------


def _checked(body, allowed: tuple[str, ...]) -> dict:
    if not isinstance(body, dict):
        raise CeremonyError("invalid_request")
    if any(field in body for field in SCHEDULE_FIELDS):
        raise CeremonyError("schedule_change_required")
    if any(field not in allowed for field in body):
        raise CeremonyError("invalid_request")
    return body


def _name(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= NAME_MAX:
        raise CeremonyError("invalid_name")
    return value.strip()


def _kind(conn: sa.Connection, value):
    row = conn.execute(sa.text("SELECT key, default_city FROM ceremony_kinds WHERE key = :k"), {"k": value}).one_or_none() if isinstance(value, str) else None
    if row is None:
        raise CeremonyError("unknown_kind")
    return row


def add(conn: sa.Connection, body, by) -> dict:
    body = _checked(body, EDITABLE_FIELDS)
    name = _name(body.get("name"))
    kind = _kind(conn, body.get("kind"))
    new_id = uuid.uuid4()
    conn.execute(
        sa.text("INSERT INTO ceremonies (id, name, kind, city, created_by) VALUES (:id, :name, :kind, :city, :by)"),
        {"id": new_id, "name": name, "kind": kind.key, "city": kind.default_city, "by": by.id},
    )
    register_name(conn, new_id, name)
    return ceremony(conn, new_id)


def edit(conn: sa.Connection, ceremony_id, body, by) -> tuple[dict, list[str]]:
    """Rename and/or change the Kind. Returns the Ceremony (with `kind_city_differs`) and the fields changed."""
    body = _checked(body, EDITABLE_FIELDS)
    current = _row(conn, ceremony_id, lock=True)
    if current is None:
        raise CeremonyError("not_found", 404)
    if not body:
        raise CeremonyError("nothing_changes")
    new = {"name": current.name, "kind": current.kind}
    if "name" in body:
        new["name"] = _name(body["name"])
    if "kind" in body:
        new["kind"] = _kind(conn, body["kind"]).key
    changed = [f for f in EDITABLE_FIELDS if new[f] != getattr(current, f)]
    if changed:
        conn.execute(sa.text("UPDATE ceremonies SET name = :name, kind = :kind WHERE id = :id"), {**new, "id": current.id})
    if "name" in changed:
        register_name(conn, current.id, new["name"])
    result = ceremony(conn, current.id)
    default_city = conn.execute(sa.text("SELECT default_city FROM ceremony_kinds WHERE key = :k"), {"k": new["kind"]}).scalar_one()
    result["kind_city_differs"] = default_city.casefold() != result["city"].casefold()
    return result, sorted(changed)


def _city(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= CITY_MAX:
        raise CeremonyError("invalid_city")
    return value.strip()


def set_kind_city(conn: sa.Connection, key: str, body, by) -> tuple[dict, bool]:
    """Change a Kind's default city. It pre-fills new Ceremonies only: no existing Ceremony moves.
    Returns the Kind and whether anything changed (one history row per change)."""
    if not isinstance(body, dict) or set(body) != {"default_city"}:
        raise CeremonyError("invalid_request")
    current = conn.execute(
        sa.text("SELECT key, label, default_city FROM ceremony_kinds WHERE key = :k FOR UPDATE"), {"k": key}
    ).one_or_none()
    if current is None:
        raise CeremonyError("not_found", 404)
    city = _city(body["default_city"])
    changed = city != current.default_city
    if changed:
        conn.execute(
            sa.text("UPDATE ceremony_kinds SET default_city = :c, updated_at = now(), updated_by = :by WHERE key = :k"),
            {"c": city, "by": by.id, "k": key},
        )
        conn.execute(
            sa.text("INSERT INTO ceremony_kind_history (kind, old_city, new_city, changed_by) VALUES (:k, :old, :new, :by)"),
            {"k": key, "old": current.default_city, "new": city, "by": by.id},
        )
    return {"key": current.key, "label": current.label, "default_city": city}, changed


def kind_history(conn: sa.Connection, limit: int = 200) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT h.kind, k.label, h.old_city, h.new_city, u.name AS by_name, h.changed_at FROM ceremony_kind_history h"
            " JOIN ceremony_kinds k ON k.key = h.kind JOIN users u ON u.id = h.changed_by ORDER BY h.changed_at DESC, h.id DESC LIMIT :limit"
        ),
        {"limit": limit},
    ).all()
    return [
        {"kind": r.kind, "kind_label": r.label, "old": r.old_city, "new": r.new_city, "by": r.by_name, "at": r.changed_at.isoformat()}
        for r in rows
    ]


# ---- Routes --------------------------------------------------------------------------------------


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


def _refusal(error: CeremonyError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status)


NOT_FOUND = {"error": "not_found"}


def ceremonies_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    def translate_name(request: Request, ceremony_id) -> None:
        """After the save commits: machine-translate the name if new or changed. Never fails the save."""
        try:
            translations.translate_owner_text(engine, request.app.state.providers.translation, name_key(ceremony_id))
        except Exception as error:  # noqa: BLE001 - it stays pending: retried from the edit screen or the sync
            logs.event("ceremony name not translated", level="warning", ceremony=str(ceremony_id), exc=error)

    @router.get("/api/ceremonies")
    def the_programme(request: Request):
        signed_in_user(request)
        with engine.connect() as conn:
            return programme(conn)

    @router.get("/api/ceremonies/{ceremony_id}")
    def one(ceremony_id: str, request: Request):
        from . import schedule_changes  # it builds on this module

        viewer = signed_in_user(request)
        with engine.connect() as conn:
            row = _row(conn, parse_uuid(ceremony_id))
            if row is None:
                return JSONResponse(NOT_FOUND, status_code=404)
            history = schedule_changes.history(conn, row.id, viewer)
        return {
            **_shape(row),
            "proposed_change_id": str(row.proposed_change_id) if row.proposed_change_id else None,
            "history": history,
        }

    @router.get("/api/ceremony-kinds")
    def the_kinds(request: Request):
        signed_in_user(request)
        with engine.connect() as conn:
            return {"kinds": kinds(conn), "city_suggestions": city_suggestions(conn)}

    @router.get("/api/ceremony-kinds/history")
    def the_kind_history(actor=require("set_ceremony_kind_city")):
        with engine.connect() as conn:
            return {"changes": kind_history(conn)}

    @router.patch("/api/ceremony-kinds/{kind}")
    async def change_kind_city(kind: str, request: Request, actor=require("set_ceremony_kind_city")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                result, changed = set_kind_city(conn, kind, body, actor)
        except CeremonyError as error:
            logs.event("ceremony kind refused", code=error.code, by=actor.id)
            return _refusal(error)
        if changed:
            logs.event("ceremony kind city changed", kind=result["key"], by=actor.id)
        return result

    @router.post("/api/ceremonies", status_code=201)
    async def create(request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                made = add(conn, body, actor)
        except CeremonyError as error:
            logs.event("ceremony refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("ceremony added", ceremony=made["id"], by=actor.id)
        translate_name(request, made["id"])
        return JSONResponse(made, status_code=201)

    @router.patch("/api/ceremonies/{ceremony_id}")
    async def change(ceremony_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                result, changed = edit(conn, parse_uuid(ceremony_id), body, actor)
        except CeremonyError as error:
            logs.event("ceremony refused", code=error.code, by=actor.id)
            return _refusal(error)
        if changed:
            logs.event("ceremony edited", ceremony=result["id"], count=len(changed), by=actor.id)
        if "name" in changed:
            translate_name(request, result["id"])
        return result

    return router
