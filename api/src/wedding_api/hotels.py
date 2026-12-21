"""Hotels, Room Types and Room Blocks (Spec 6.1, #305): the only writer of these rows and the read interface later
specs use (Room Drafting 6a.2, bookings 6.3, ID Proofs 9.1 never query the tables themselves).

    list_hotels(conn, city=None, costs=False)            Hotels (live Places), by city then name
    get_hotel(conn, hotel_id, costs=False)               one Hotel with its Room Types, or None
    create_hotel(conn, body, by) / edit_hotel(conn, hotel_id, body)   `vendor_id`: an optional Vendor (422 `unknown_vendor`)
    id_required_at_check_in(conn, hotel_id)              Spec 9.1: True / False, or None for an unknown Hotel
    list_room_types(conn, hotel_id, costs=False)         active and inactive
    create_room_type(conn, hotel_id, body, costs)        `costs` = the caller holds View Costs
    edit_room_type(conn, room_type_id, body, costs)      `active: false` deactivates; Room Types are never deleted
    list_blocks(conn, room_type_id)
    set_block_run(conn, room_type_id, body)              one row per night of a run (upsert)
    edit_block_night(conn, room_type_id, night, body)     one night only

**Features** (a Room Type's set; Spec 6a.2 maps Access Needs onto these codes): `ground_floor_or_lift`
(ground floor or lift access), `accessible_bathroom`, `western_toilet`, `ac`, `extra_bed_allowed`.

Prices (`usual_price_per_night`, `extra_bed_price`, whole rupees) are in a read only when `costs` is true,
and a write that names either without it is `price_needs_view_costs`. Writes raise `HotelError` (a code, an
HTTP status, optional field codes) and change nothing. Never logs a name, note or price.

Merging Places: a Hotel's `place_id` follows the merge (`register_reference_mover`); if the surviving Place
already has a Hotel the merge is refused, 409 `hotel_on_both_places`.
"""

from __future__ import annotations

import uuid
from datetime import date, time, timedelta

import sqlalchemy as sa

from . import places, vendors

FEATURES = ("ground_floor_or_lift", "accessible_bathroom", "western_toilet", "ac", "extra_bed_allowed")
NAME_MAX, NOTE_MAX, OCCUPANCY_MAX, ROOMS_MAX, RUN_MAX_NIGHTS, PRICE_MAX = 100, 1000, 50, 1000, 60, 10_000_000
PRICE_FIELDS = ("usual_price_per_night", "extra_bed_price")


class HotelError(Exception):
    def __init__(self, code: str, status: int = 422, fields: dict | None = None, **details):
        super().__init__(code)
        self.code, self.status, self.fields, self.details = code, status, fields, details


def _bad(field: str, code: str | None = None) -> HotelError:
    return HotelError("invalid_request", fields={field: code or f"invalid_{field}"})


# ---- Shapes and reads ----------------------------------------------------------------------------

_HOTEL = (
    "SELECT h.id, h.place_id, h.id_required_at_check_in, h.check_in_time, h.check_out_time, h.note,"
    " h.vendor_id, v.name AS vendor_name, p.name, p.city, p.address, p.lat IS NULL AS unpinned,"
    " (SELECT count(*) FROM room_types r WHERE r.hotel_id = h.id AND r.active) AS active_room_types"
    " FROM hotels h JOIN places p ON p.id = h.place_id LEFT JOIN vendors v ON v.id = h.vendor_id"
)


def _hhmm(value: time | None) -> str | None:
    return value.strftime("%H:%M") if value else None


def _hotel_shape(row) -> dict:
    return {
        "id": str(row.id), "place_id": str(row.place_id), "name": row.name, "city": row.city, "address": row.address,
        "unpinned": row.unpinned, "vendor_id": str(row.vendor_id) if row.vendor_id else None, "vendor_name": row.vendor_name,
        "id_required_at_check_in": row.id_required_at_check_in,
        "check_in_time": _hhmm(row.check_in_time), "check_out_time": _hhmm(row.check_out_time), "note": row.note,
        "active_room_types": row.active_room_types,
    }


def _room_shape(row, costs: bool) -> dict:
    shape = {
        "id": str(row.id), "hotel_id": str(row.hotel_id), "name": row.name, "sleeps": row.sleeps, "max_occupancy": row.max_occupancy,
        "features": sorted(row.features), "active": row.active,
    }
    if costs:
        shape.update(usual_price_per_night=row.usual_price_per_night, extra_bed_price=row.extra_bed_price)
    return shape


_ROOM = "SELECT id, hotel_id, name, sleeps, max_occupancy, usual_price_per_night, extra_bed_price, features, active FROM room_types"


def _hotel_row(conn, hotel_id):
    if hotel_id is None:
        return None
    return conn.execute(sa.text(_HOTEL + " WHERE h.id = :id"), {"id": hotel_id}).one_or_none()


def list_hotels(conn: sa.Connection, city: str | None = None) -> list[dict]:
    sql, params = _HOTEL, {}
    if city is not None:
        sql += " WHERE lower(p.city) = lower(:city)"
        params["city"] = city.strip()
    sql += " ORDER BY lower(p.city), lower(p.name), h.id"
    return [_hotel_shape(r) for r in conn.execute(sa.text(sql), params).all()]


def get_hotel(conn: sa.Connection, hotel_id, costs: bool = False) -> dict | None:
    row = _hotel_row(conn, hotel_id)
    if row is None:
        return None
    return {**_hotel_shape(row), "room_types": list_room_types(conn, row.id, costs)}


def id_required_at_check_in(conn: sa.Connection, hotel_id) -> bool | None:
    """Whether this Hotel needs ID at check-in (Spec 9.1 asks for ID Proofs only where a booking needs one);
    None for an unknown Hotel."""
    if hotel_id is None:
        return None
    return conn.execute(sa.text("SELECT id_required_at_check_in FROM hotels WHERE id = :id"), {"id": hotel_id}).scalar()


def list_room_types(conn: sa.Connection, hotel_id, costs: bool = False) -> list[dict]:
    rows = conn.execute(sa.text(_ROOM + " WHERE hotel_id = :h ORDER BY NOT active, lower(name), id"), {"h": hotel_id}).all()
    return [_room_shape(r, costs) for r in rows]


def get_room_type(conn: sa.Connection, room_type_id, costs: bool = False) -> dict | None:
    if room_type_id is None:
        return None
    row = conn.execute(sa.text(_ROOM + " WHERE id = :id"), {"id": room_type_id}).one_or_none()
    return _room_shape(row, costs) if row is not None else None


def list_blocks(conn: sa.Connection, room_type_id) -> list[dict]:
    rows = conn.execute(
        sa.text("SELECT night, rooms_held, release_date FROM room_block_nights WHERE room_type_id = :r ORDER BY night"), {"r": room_type_id}
    ).all()
    return [_block_shape(r) for r in rows]


def _block_shape(row) -> dict:
    return {"night": row.night.isoformat(), "rooms_held": row.rooms_held, "release_date": row.release_date.isoformat()}


# ---- Validation ----------------------------------------------------------------------------------


def _only(body, allowed) -> dict:
    if not isinstance(body, dict) or any(k not in allowed for k in body):
        raise HotelError("invalid_request")
    return body


def _int(value, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise _bad(field)
    return value


def _time(value, field: str) -> time | None:
    if value is None:
        return None
    try:
        if not isinstance(value, str) or len(value) != 5:
            raise ValueError
        return time.fromisoformat(value)
    except ValueError:
        raise _bad(field) from None


def _date(value, field: str) -> date:
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise _bad(field) from None


def _note(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value.strip()) > NOTE_MAX:
        raise _bad("note")
    return value.strip() or None


def _bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise _bad(field)
    return value


# ---- Hotels: writes ------------------------------------------------------------------------------


def create_hotel(conn: sa.Connection, body, by) -> dict:
    body = _only(body, ("place_id", "vendor_id", "id_required_at_check_in", "check_in_time", "check_out_time", "note"))
    place_id = _uuid(body.get("place_id"), "place_id")
    id_required = _bool(body.get("id_required_at_check_in", False), "id_required_at_check_in")
    check_in, check_out, note = _time(body.get("check_in_time"), "check_in_time"), _time(body.get("check_out_time"), "check_out_time"), _note(body.get("note"))
    vendor_id = _vendor(conn, body.get("vendor_id"))
    place = conn.execute(sa.text("SELECT id, merged_into, scope FROM places WHERE id = :id FOR UPDATE"), {"id": place_id}).one_or_none()
    if place is None or place.merged_into is not None or place.scope != "shared":
        raise _bad("place_id", "unknown_place")
    held = conn.execute(sa.text("SELECT id FROM hotels WHERE place_id = :p"), {"p": place_id}).scalar()
    if held is not None:
        raise HotelError("hotel_exists", 409, hotel_id=str(held))
    new_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO hotels (id, place_id, vendor_id, id_required_at_check_in, check_in_time, check_out_time, note, created_by)"
            " VALUES (:id, :p, :v, :idr, :ci, :co, :note, :by)"
        ),
        {"id": new_id, "p": place_id, "v": vendor_id, "idr": id_required, "ci": check_in, "co": check_out, "note": note, "by": by.id},
    )
    return get_hotel(conn, new_id)


def edit_hotel(conn: sa.Connection, hotel_id, body) -> tuple[dict, list[str]]:
    body = _only(body, ("vendor_id", "id_required_at_check_in", "check_in_time", "check_out_time", "note"))
    row = conn.execute(sa.text("SELECT id FROM hotels WHERE id = :id FOR UPDATE"), {"id": hotel_id}).one_or_none() if hotel_id else None
    if row is None:
        raise HotelError("not_found", 404)
    if not body:
        raise HotelError("nothing_changes")
    sets, params = [], {"id": hotel_id}
    if "vendor_id" in body:
        sets.append("vendor_id = :v")
        params["v"] = _vendor(conn, body["vendor_id"])
    if "id_required_at_check_in" in body:
        sets.append("id_required_at_check_in = :idr")
        params["idr"] = _bool(body["id_required_at_check_in"], "id_required_at_check_in")
    if "check_in_time" in body:
        sets.append("check_in_time = :ci")
        params["ci"] = _time(body["check_in_time"], "check_in_time")
    if "check_out_time" in body:
        sets.append("check_out_time = :co")
        params["co"] = _time(body["check_out_time"], "check_out_time")
    if "note" in body:
        sets.append("note = :note")
        params["note"] = _note(body["note"])
    conn.execute(sa.text(f"UPDATE hotels SET {', '.join(sets)}, updated_at = now() WHERE id = :id"), params)
    return get_hotel(conn, hotel_id), sorted(body)


def _vendor(conn, value) -> uuid.UUID | None:
    """The Vendor a Hotel links to: None to have none, else an existing Vendor (`unknown_vendor` otherwise)."""
    if value is None:
        return None
    vendor_id = _uuid(value, "vendor_id")
    if vendors.vendor_get(conn, vendor_id) is None:
        raise _bad("vendor_id", "unknown_vendor")
    return vendor_id


def _uuid(value, field: str) -> uuid.UUID:
    try:
        if not isinstance(value, str):
            raise ValueError
        return uuid.UUID(value)
    except ValueError:
        raise _bad(field) from None


# ---- Room Types: writes --------------------------------------------------------------------------


def _name(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= NAME_MAX:
        raise _bad("name")
    return value.strip()


def _features(value) -> list[str]:
    if not isinstance(value, list) or any(f not in FEATURES for f in value):
        raise _bad("features")
    return sorted(set(value))


def _price(value, field: str) -> int | None:
    return None if value is None else _int(value, field, 0, PRICE_MAX)


def _live_hotel(conn, hotel_id) -> None:
    if hotel_id is None or conn.execute(sa.text("SELECT id FROM hotels WHERE id = :id FOR UPDATE"), {"id": hotel_id}).one_or_none() is None:
        raise HotelError("not_found", 404)


def _name_free(conn, hotel_id, name: str, except_id=None) -> None:
    clash = conn.execute(
        sa.text("SELECT id FROM room_types WHERE hotel_id = :h AND lower(btrim(name)) = lower(:n) AND id IS DISTINCT FROM :x"),
        {"h": hotel_id, "n": name, "x": except_id},
    ).scalar()
    if clash is not None:
        raise HotelError("room_type_name_taken", 409)


def create_room_type(conn: sa.Connection, hotel_id, body, costs: bool) -> dict:
    allowed = ("name", "sleeps", "max_occupancy", "features", "active", *PRICE_FIELDS)
    _live_hotel(conn, hotel_id)
    body = _only(body, allowed)
    name = _name(body.get("name"))
    sleeps = _int(body.get("sleeps"), "sleeps", 1, OCCUPANCY_MAX)
    maximum = _int(body.get("max_occupancy", sleeps), "max_occupancy", 1, OCCUPANCY_MAX)
    features = _features(body.get("features", []))
    active = _bool(body.get("active", True), "active")
    prices = {f: _price(body.get(f), f) for f in PRICE_FIELDS}
    if any(f in body for f in PRICE_FIELDS) and not costs:
        raise HotelError("price_needs_view_costs")
    if maximum < sleeps:
        raise HotelError("max_below_sleeps")
    _name_free(conn, hotel_id, name)
    new_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO room_types (id, hotel_id, name, sleeps, max_occupancy, usual_price_per_night, extra_bed_price, features, active)"
            " VALUES (:id, :h, :name, :sleeps, :max, :usual, :extra, :features, :active)"
        ),
        {"id": new_id, "h": hotel_id, "name": name, "sleeps": sleeps, "max": maximum, "usual": prices["usual_price_per_night"],
         "extra": prices["extra_bed_price"], "features": features, "active": active},
    )
    return get_room_type(conn, new_id, costs)


def _room_row(conn, room_type_id):
    if room_type_id is None:
        raise HotelError("not_found", 404)
    row = conn.execute(sa.text(_ROOM + " WHERE id = :id FOR UPDATE"), {"id": room_type_id}).one_or_none()
    if row is None:
        raise HotelError("not_found", 404)
    return row


def edit_room_type(conn: sa.Connection, room_type_id, body, costs: bool) -> tuple[dict, list[str]]:
    row = _room_row(conn, room_type_id)
    body = _only(body, ("name", "sleeps", "max_occupancy", "features", "active", *PRICE_FIELDS))
    if not body:
        raise HotelError("nothing_changes")
    new = {
        "name": _name(body["name"]) if "name" in body else row.name,
        "sleeps": _int(body["sleeps"], "sleeps", 1, OCCUPANCY_MAX) if "sleeps" in body else row.sleeps,
        "max_occupancy": _int(body["max_occupancy"], "max_occupancy", 1, OCCUPANCY_MAX) if "max_occupancy" in body else row.max_occupancy,
        "features": _features(body["features"]) if "features" in body else list(row.features),
        "active": _bool(body["active"], "active") if "active" in body else row.active,
        "usual": _price(body["usual_price_per_night"], "usual_price_per_night") if "usual_price_per_night" in body else row.usual_price_per_night,
        "extra": _price(body["extra_bed_price"], "extra_bed_price") if "extra_bed_price" in body else row.extra_bed_price,
    }
    if any(f in body for f in PRICE_FIELDS) and not costs:
        raise HotelError("price_needs_view_costs")
    if new["max_occupancy"] < new["sleeps"]:
        raise HotelError("max_below_sleeps")
    if new["name"].lower() != row.name.strip().lower():
        _name_free(conn, row.hotel_id, new["name"], row.id)
    conn.execute(
        sa.text(
            "UPDATE room_types SET name = :name, sleeps = :sleeps, max_occupancy = :max_occupancy, features = :features, active = :active,"
            " usual_price_per_night = :usual, extra_bed_price = :extra, updated_at = now() WHERE id = :id"
        ),
        {**new, "id": row.id},
    )
    return get_room_type(conn, row.id, costs), sorted(body)


# ---- Room Blocks: writes -------------------------------------------------------------------------


def set_block_run(conn: sa.Connection, room_type_id, body) -> list[dict]:
    """A run of nights, `first_night` to `last_night` inclusive: one row per night with the same rooms held and
    release date. Existing nights of the run are overwritten. Returns the run's rows."""
    _room_row(conn, room_type_id)
    body = _only(body, ("first_night", "last_night", "rooms_held", "release_date"))
    first, last = _date(body.get("first_night"), "first_night"), _date(body.get("last_night"), "last_night")
    if last < first or (last - first).days + 1 > RUN_MAX_NIGHTS:
        raise _bad("last_night")
    held = _int(body.get("rooms_held"), "rooms_held", 0, ROOMS_MAX)
    release = _date(body.get("release_date"), "release_date")
    if release > first:
        raise HotelError("block_release_after_night", fields={"release_date": "block_release_after_night"})
    nights = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    conn.execute(
        sa.text(
            "INSERT INTO room_block_nights (room_type_id, night, rooms_held, release_date)"
            " SELECT :r, n, :held, :release FROM unnest(CAST(:nights AS date[])) AS n"
            " ON CONFLICT (room_type_id, night) DO UPDATE SET rooms_held = EXCLUDED.rooms_held, release_date = EXCLUDED.release_date, updated_at = now()"
        ),
        {"r": room_type_id, "held": held, "release": release, "nights": nights},
    )
    return [b for b in list_blocks(conn, room_type_id) if first.isoformat() <= b["night"] <= last.isoformat()]


def edit_block_night(conn: sa.Connection, room_type_id, night: str, body) -> dict:
    """Change one night of a block; no other night changes."""
    _room_row(conn, room_type_id)
    try:
        day = _date(night, "night")
    except HotelError:
        raise HotelError("not_found", 404) from None
    row = conn.execute(
        sa.text("SELECT night, rooms_held, release_date FROM room_block_nights WHERE room_type_id = :r AND night = :n FOR UPDATE"),
        {"r": room_type_id, "n": day},
    ).one_or_none()
    if row is None:
        raise HotelError("not_found", 404)
    body = _only(body, ("rooms_held", "release_date"))
    if not body:
        raise HotelError("nothing_changes")
    held = _int(body["rooms_held"], "rooms_held", 0, ROOMS_MAX) if "rooms_held" in body else row.rooms_held
    release = _date(body["release_date"], "release_date") if "release_date" in body else row.release_date
    if release > day:
        raise HotelError("block_release_after_night", fields={"release_date": "block_release_after_night"})
    conn.execute(
        sa.text("UPDATE room_block_nights SET rooms_held = :held, release_date = :release, updated_at = now() WHERE room_type_id = :r AND night = :n"),
        {"held": held, "release": release, "r": room_type_id, "n": day},
    )
    return {"night": day.isoformat(), "rooms_held": held, "release_date": release.isoformat()}


# ---- Merging Places ------------------------------------------------------------------------------


def _follow_merge(conn: sa.Connection, from_id, into_id) -> None:
    """A Hotel follows its Place into the survivor; one Hotel per Place, so two Hotels can't merge."""
    mine = conn.execute(sa.text("SELECT id FROM hotels WHERE place_id = :f"), {"f": from_id}).scalar()
    if mine is None:
        return
    if conn.execute(sa.text("SELECT 1 FROM hotels WHERE place_id = :i"), {"i": into_id}).scalar():
        raise places.PlaceError("hotel_on_both_places", 409)
    conn.execute(sa.text("UPDATE hotels SET place_id = :i, updated_at = now() WHERE id = :h"), {"i": into_id, "h": mine})


places.register_reference_mover(_follow_merge)
