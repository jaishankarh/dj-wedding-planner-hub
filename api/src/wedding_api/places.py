"""Places (Spec 6.1, #303): the only writer of Place rows, and the one read interface later specs use
(Gateways, Hotels, Transfer Needs, Cab Pooling never query `places` themselves).

    get(conn, place_id)                       one Place, merged ones included (None if unknown)
    list_places(conn, city=None, unpinned=None)   shared Places not merged away, by city then name
    unpinned(conn)                            the Unpinned queue: shared Places with no pin
    find_or_create_from_search(conn, details, by, kind=None, city=None)   one Place per Google place ID
    create_typed(conn, body, by)              a Place typed by hand (name, city, optional address, kind, pin)
    edit(conn, place_id, body)                rename, address, city, kind (never the pin)
    pin(conn, place_id, pin_input, now, details=None)   a pasted Google Maps link or `lat,lng` (source `hand`), or a
                                              search pick's `details` (source `google`)
    merge(conn, from_id, into_id, by)         fold a duplicate into another; see `REFERENCE_MOVERS`
    register_reference_mover(fn)              later tickets register how their rows follow a merge

A Place's **pin source** is `google` (the pin came from place search and is refreshed every 25 days,
#311) or `hand` (pasted by an Admin; never overwritten). A Place with no pin is **Unpinned**
(`unpinned_reason`: `never_pinned`, or `refresh_failed` once #311 clears a pin Google no longer has).
Moving a Google pin by hand makes it `hand`; the Google place ID stays so the same station is still one Place.

**Merge** sets `merged_into` on the duplicate and hides it from lists; the row is kept. Everything that
points at a Place (Gateways, Hotels, Transfer Needs, venues...) must follow, so each such ticket calls
`register_reference_mover(fn)` once at import with `fn(conn, from_id, into_id)` that re-points its rows;
`merge` runs every mover in the merge's own transaction, so a failure leaves nothing half moved.
A Google place ID held by a merged Place still resolves, to the Place it was merged into.

Only `shared` Places are created here; `household` ones come with #309. Writes raise `PlaceError`
(a code, an HTTP status, optional field codes) and change nothing. Never logs a name, address or pin.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa

from .home_location import InvalidLocation, parse_home_location

KINDS = ("station", "airport", "hotel", "venue", "home", "other")
NAME_MAX, ADDRESS_MAX, CITY_MAX = 200, 500, 100
EDITABLE = ("name", "address", "city", "kind")

# How other modules' rows follow a merge: each is `fn(conn, from_id, into_id)`.
REFERENCE_MOVERS: list[Callable[[sa.Connection, uuid.UUID, uuid.UUID], None]] = []


def register_reference_mover(mover: Callable[[sa.Connection, uuid.UUID, uuid.UUID], None]) -> None:
    REFERENCE_MOVERS.append(mover)


class PlaceError(Exception):
    def __init__(self, code: str, status: int = 422, fields: dict | None = None, **details):
        super().__init__(code)
        self.code, self.status, self.fields, self.details = code, status, fields, details


_COLUMNS = (
    "id, name, address, city, kind, lat, lng, pin_source, google_place_id, pin_fetched_at, unpinned_reason,"
    " scope, household_id, merged_into, created_at"
)


def _shape(row) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "address": row.address,
        "city": row.city,
        "kind": row.kind,
        "lat": float(row.lat) if row.lat is not None else None,
        "lng": float(row.lng) if row.lng is not None else None,
        "pin_source": row.pin_source,
        "unpinned": row.lat is None,
        "unpinned_reason": row.unpinned_reason,
        "google_place_id": row.google_place_id,
        "pin_fetched_at": row.pin_fetched_at.isoformat() if row.pin_fetched_at else None,
        "scope": row.scope,
        "merged_into": str(row.merged_into) if row.merged_into else None,
    }


# ---- Reads ---------------------------------------------------------------------------------------


def _row(conn, place_id, lock: bool = False):
    if place_id is None:
        return None
    sql = f"SELECT {_COLUMNS} FROM places WHERE id = :id" + (" FOR UPDATE" if lock else "")
    return conn.execute(sa.text(sql), {"id": place_id}).one_or_none()


def get(conn: sa.Connection, place_id) -> dict | None:
    row = _row(conn, place_id)
    return _shape(row) if row is not None else None


def list_places(conn: sa.Connection, city: str | None = None, unpinned: bool | None = None) -> list[dict]:
    """Shared Places not merged away, by city then name. Household Places are never listed here (#309)."""
    sql = f"SELECT {_COLUMNS} FROM places WHERE scope = 'shared' AND merged_into IS NULL"
    params: dict = {}
    if city is not None:
        sql += " AND lower(city) = lower(:city)"
        params["city"] = city.strip()
    if unpinned is not None:
        sql += " AND (lat IS NULL) = :unpinned"
        params["unpinned"] = unpinned
    sql += " ORDER BY lower(city), lower(name), id"
    return [_shape(r) for r in conn.execute(sa.text(sql), params).all()]


def unpinned(conn: sa.Connection) -> list[dict]:
    return list_places(conn, unpinned=True)


# ---- Writes --------------------------------------------------------------------------------------


def _text(value, field: str, maximum: int, required: bool) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or (required and not value.strip()) or len(value.strip()) > maximum:
        raise PlaceError("invalid_request", fields={field: f"invalid_{field}"})
    return value.strip() or None


def _kind(value) -> str:
    if value not in KINDS:
        raise PlaceError("invalid_request", fields={"kind": "invalid_kind"})
    return value


def _parse_pin(raw) -> tuple[float, float]:
    try:
        return parse_home_location(raw)
    except InvalidLocation:
        raise PlaceError("pin_unreadable") from None  # never the code of the parser, never the input


def _resolve(conn, row):
    """Follow `merged_into` to the live Place."""
    seen = set()
    while row is not None and row.merged_into is not None and row.id not in seen:
        seen.add(row.id)
        row = _row(conn, row.merged_into)
    return row


def find_or_create_from_search(conn: sa.Connection, details, by, kind: str | None = None, city: str | None = None) -> tuple[dict, bool]:
    """The Place for a picked suggestion (`PlaceDetails`): the existing one for its Google place ID, or a new
    pinned one (source `google`). Returns (Place, created). `city` fills in when the provider gave none."""
    kind = _kind(kind or "other")
    found = conn.execute(
        sa.text(f"SELECT {_COLUMNS} FROM places WHERE google_place_id = :g FOR UPDATE"), {"g": details.google_place_id}
    ).one_or_none()
    if found is not None:
        return _shape(_resolve(conn, found)), False
    place_city = _text(details.city or city, "city", CITY_MAX, True)
    new_id = uuid.uuid4()
    inserted = conn.execute(
        sa.text(
            "INSERT INTO places (id, name, address, city, kind, lat, lng, pin_source, google_place_id, pin_fetched_at, created_by)"
            " VALUES (:id, :name, :address, :city, :kind, :lat, :lng, 'google', :g, now(), :by)"
            " ON CONFLICT (google_place_id) WHERE google_place_id IS NOT NULL DO NOTHING"
        ),
        {
            "id": new_id, "name": details.name.strip()[:NAME_MAX], "address": (details.address or "")[:ADDRESS_MAX] or None,
            "city": place_city, "kind": kind, "lat": round(details.lat, 6), "lng": round(details.lng, 6),
            "g": details.google_place_id, "by": by.id,
        },
    )
    if inserted.rowcount == 0:  # a concurrent pick made it first
        return find_or_create_from_search(conn, details, by, kind, city)[0], False
    return get(conn, new_id), True


def create_typed(conn: sa.Connection, body, by) -> dict:
    """A Place typed by hand. Unpinned unless `pin` (a pasted link or `lat,lng`) is given, then source `hand`."""
    if not isinstance(body, dict) or any(k not in ("name", "address", "city", "kind", "pin") for k in body):
        raise PlaceError("invalid_request")
    name = _text(body.get("name"), "name", NAME_MAX, True)
    city = _text(body.get("city"), "city", CITY_MAX, True)
    address = _text(body.get("address"), "address", ADDRESS_MAX, False)
    kind = _kind(body.get("kind", "other"))
    pin = _parse_pin(body["pin"]) if body.get("pin") not in (None, "") else None
    new_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO places (id, name, address, city, kind, lat, lng, pin_source, unpinned_reason, created_by)"
            " VALUES (:id, :name, :address, :city, :kind, :lat, :lng, :source, :reason, :by)"
        ),
        {
            "id": new_id, "name": name, "address": address, "city": city, "kind": kind,
            "lat": pin[0] if pin else None, "lng": pin[1] if pin else None,
            "source": "hand" if pin else None, "reason": None if pin else "never_pinned", "by": by.id,
        },
    )
    return get(conn, new_id)


def _live(conn, place_id):
    row = _row(conn, place_id, lock=True)
    if row is None:
        raise PlaceError("not_found", 404)
    if row.merged_into is not None:
        raise PlaceError("place_merged", 409)
    return row


def edit(conn: sa.Connection, place_id, body) -> tuple[dict, list[str]]:
    """Rename, change the address, correct the city or change the kind. Returns the Place and the fields changed."""
    if not isinstance(body, dict) or any(k not in EDITABLE for k in body):
        raise PlaceError("invalid_request")
    current = _live(conn, place_id)
    if not body:
        raise PlaceError("nothing_changes")
    new = {"name": current.name, "address": current.address, "city": current.city, "kind": current.kind}
    if "name" in body:
        new["name"] = _text(body["name"], "name", NAME_MAX, True)
    if "address" in body:
        new["address"] = _text(body["address"], "address", ADDRESS_MAX, False)
    if "city" in body:
        new["city"] = _text(body["city"], "city", CITY_MAX, True)
    if "kind" in body:
        new["kind"] = _kind(body["kind"])
    changed = sorted(f for f in EDITABLE if new[f] != getattr(current, f))
    if changed:
        conn.execute(sa.text("UPDATE places SET name = :name, address = :address, city = :city, kind = :kind, updated_at = now() WHERE id = :id"), {**new, "id": current.id})
    return get(conn, current.id), changed


def pin(conn: sa.Connection, place_id, pin_input=None, details=None) -> dict:
    """Set the pin. `details` (a search pick's `PlaceDetails`) gives source `google` and takes its Google place ID
    (409 `google_place_taken` naming the Place that already holds it); otherwise `pin_input` (a pasted Google Maps
    link or `lat,lng`) gives source `hand`, and the Google place ID, if any, stays."""
    current = _live(conn, place_id)
    if details is not None:
        holder = conn.execute(
            sa.text("SELECT id FROM places WHERE google_place_id = :g AND id <> :id"), {"g": details.google_place_id, "id": current.id}
        ).one_or_none()
        if holder is not None:
            raise PlaceError("google_place_taken", 409, place_id=str(holder.id))
        conn.execute(
            sa.text(
                "UPDATE places SET lat = :lat, lng = :lng, pin_source = 'google', google_place_id = :g, pin_fetched_at = now(),"
                " unpinned_reason = NULL, updated_at = now() WHERE id = :id"
            ),
            {"lat": round(details.lat, 6), "lng": round(details.lng, 6), "g": details.google_place_id, "id": current.id},
        )
    else:
        lat, lng = _parse_pin(pin_input)
        conn.execute(
            sa.text(
                "UPDATE places SET lat = :lat, lng = :lng, pin_source = 'hand', pin_fetched_at = NULL,"
                " unpinned_reason = NULL, updated_at = now() WHERE id = :id"
            ),
            {"lat": lat, "lng": lng, "id": current.id},
        )
    return get(conn, current.id)


def merge(conn: sa.Connection, from_id, into_id, by) -> dict:
    """Fold `from_id` into `into_id` and return the surviving Place."""
    if from_id is None or into_id is None:
        raise PlaceError("not_found", 404)
    if from_id == into_id:
        raise PlaceError("same_place")
    first, second = sorted((from_id, into_id), key=str)  # lock in one order
    for place_id in (first, second):
        if _row(conn, place_id, lock=True) is None:
            raise PlaceError("not_found", 404)
    source, target = _row(conn, from_id), _row(conn, into_id)
    if source.merged_into is not None or target.merged_into is not None:
        raise PlaceError("already_merged", 409)
    if source.scope != "shared" or target.scope != "shared":
        raise PlaceError("not_shared")
    for mover in REFERENCE_MOVERS:
        mover(conn, from_id, into_id)
    conn.execute(sa.text("UPDATE places SET merged_into = :into, updated_at = now() WHERE id = :id"), {"into": into_id, "id": from_id})
    return get(conn, into_id)
