"""Vendors and Vehicle Types (Spec 6.1, #306): the only writer of `vendors` and `vehicle_types`, and the read
interface later specs use (Hotels name a Vendor, Travel Options name a Vendor and a Vehicle Type, Cab Pooling
reads seats; none query the tables themselves).

    vendor_get(conn, id, costs)  /  vendor_list(conn, active=None, kind=None, city=None, costs=False)
    vehicle_type_get(conn, id, costs)  /  vehicle_type_list(conn, active=None, city=None, costs=False)
    vendor_create(conn, body, by)   vendor_edit(conn, id, body)
    set_ceremonies(conn, id, body, by)     which Ceremonies a Vendor serves (Spec 6c.1, #325)
    serving(conn, ceremony_id)             the Vendors that serve a Ceremony: {id, name, kind, active}
    serves(conn, id, ceremony_id, lock)
    vehicle_type_create(conn, body, by, costs)   vehicle_type_edit(conn, id, body, costs)

`costs` says whether the caller holds View Costs: without it the usual price is absent from every read, and a
write that mentions it is `422 price_needs_view_costs`. Cities are `cities` (names) or `all_cities: true`
(then `cities` is empty). Rows are deactivated (`active: false`), never deleted. Writes raise `VendorError`
(a code, a status, optional field codes) and change nothing; no error echoes a value. Nothing is logged here.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from . import ceremonies

VENDOR_KINDS = ("caterer", "event_organizer", "decorator", "hotel", "cab_agency", "other")
CITY_MAX, MAX_CITIES = 100, 30


class VendorError(Exception):
    def __init__(self, code: str, status: int = 422, fields: dict | None = None):
        super().__init__(code)
        self.code, self.status, self.fields = code, status, fields


def _bad(field: str) -> VendorError:
    return VendorError("invalid_request", fields={field: f"invalid_{field}"})


def _text(value, field: str, maximum: int, required: bool = False) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise _bad(field)
    return value.strip() or None


def _bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise _bad(field)
    return value


def _cities(body: dict, current: tuple[list, bool] | None) -> tuple[list[str], bool]:
    cities, all_cities = current if current else ([], False)
    if "all_cities" in body:
        all_cities = _bool(body["all_cities"], "all_cities")
    if "cities" in body:
        raw = body["cities"]
        if not isinstance(raw, list) or len(raw) > MAX_CITIES:
            raise _bad("cities")
        cities, seen = [], set()
        for item in raw:
            name = _text(item, "cities", CITY_MAX, required=True)
            if name.lower() not in seen:
                seen.add(name.lower())
                cities.append(name)
    if all_cities and "cities" in body and cities:
        raise _bad("cities")
    return ([] if all_cities else cities), all_cities


def _in_city(city: str | None) -> tuple[str, dict]:
    if city is None:
        return "", {}
    return " AND (all_cities OR EXISTS (SELECT 1 FROM unnest(cities) c WHERE lower(c) = lower(:city)))", {"city": city.strip()}


# ---- Vendors -------------------------------------------------------------------------------------

_VENDOR = (
    "id, name, kind, cities, all_cities, contact_phone, contact_email, note, active,"
    f" ARRAY(SELECT c.id FROM vendor_ceremonies vc JOIN ({ceremonies.LISTED_SQL}) c ON c.id = vc.ceremony_id"
    f" WHERE vc.vendor_id = vendors.id{ceremonies.PROGRAMME_ORDER}) AS ceremony_ids"
)


def _vendor_shape(row) -> dict:
    return {
        "id": str(row.id), "name": row.name, "kind": row.kind, "cities": list(row.cities), "all_cities": row.all_cities,
        "contact_phone": row.contact_phone, "contact_email": row.contact_email, "note": row.note, "active": row.active,
        "ceremony_ids": [str(i) for i in row.ceremony_ids],
    }


def vendor_get(conn: sa.Connection, vendor_id) -> dict | None:
    if vendor_id is None:
        return None
    row = conn.execute(sa.text(f"SELECT {_VENDOR} FROM vendors WHERE id = :id"), {"id": vendor_id}).one_or_none()
    return _vendor_shape(row) if row else None


def vendor_list(conn: sa.Connection, active: bool | None = None, kind: str | None = None, city: str | None = None) -> list[dict]:
    where, params = " WHERE true", {}
    if active is not None:
        where, params["active"] = where + " AND active = :active", active
    if kind is not None:
        where, params["kind"] = where + " AND kind = :kind", kind
    clause, more = _in_city(city)
    sql = f"SELECT {_VENDOR} FROM vendors{where}{clause} ORDER BY lower(name), id"
    return [_vendor_shape(r) for r in conn.execute(sa.text(sql), {**params, **more}).all()]


def _vendor_fields(body: dict, current: dict | None) -> dict:
    allowed = {"name", "kind", "cities", "all_cities", "contact_phone", "contact_email", "note", "active"}
    if not isinstance(body, dict) or set(body) - allowed or (current is None and not {"name", "kind"} <= set(body)):
        raise VendorError("invalid_request")
    out: dict = {}
    if "name" in body:
        out["name"] = _text(body["name"], "name", 200, required=True)
    if "kind" in body:
        if body["kind"] not in VENDOR_KINDS:
            raise _bad("kind")
        out["kind"] = body["kind"]
    if "cities" in body or "all_cities" in body:
        out["cities"], out["all_cities"] = _cities(body, (current["cities"], current["all_cities"]) if current else None)
    for field, maximum in (("contact_phone", 40), ("contact_email", 200), ("note", 1000)):
        if field in body:
            out[field] = _text(body[field], field, maximum)
    if "contact_email" in out and out["contact_email"] and "@" not in out["contact_email"]:
        raise _bad("contact_email")
    if "active" in body:
        out["active"] = _bool(body["active"], "active")
    return out


def vendor_create(conn: sa.Connection, body: dict, by) -> dict:
    fields = _vendor_fields(body, None)
    new_id = uuid.uuid4()
    fields.setdefault("cities", [])
    fields.setdefault("all_cities", False)
    columns = ["id", "created_by", *fields]
    conn.execute(
        sa.text(f"INSERT INTO vendors ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})"),
        {"id": new_id, "created_by": by.id, **fields},
    )
    return vendor_get(conn, new_id)


def vendor_edit(conn: sa.Connection, vendor_id, body: dict) -> dict:
    current = vendor_get(conn, vendor_id)
    if current is None:
        raise VendorError("not_found", 404)
    fields = _vendor_fields(body, current)
    if fields:
        sets = ", ".join(f"{c} = :{c}" for c in fields)
        conn.execute(sa.text(f"UPDATE vendors SET {sets}, updated_at = now() WHERE id = :id"), {"id": vendor_id, **fields})
    return vendor_get(conn, vendor_id)


# ---- the Ceremonies a Vendor serves (Spec 6c.1, #325) --------------------------------------------


def set_ceremonies(conn: sa.Connection, vendor_id, body: dict, by) -> dict:
    """Replace the listed Ceremonies this Vendor serves with `{ceremony_ids}`. `409 linked_items` when one
    being taken away still has a Headcount Item linked to the Vendor."""
    locked = conn.execute(sa.text("SELECT 1 FROM vendors WHERE id = :id FOR UPDATE"), {"id": vendor_id}).first()
    if vendor_id is None or locked is None:
        raise VendorError("not_found", 404)
    raw = body.get("ceremony_ids") if isinstance(body, dict) and set(body) == {"ceremony_ids"} else None
    if not isinstance(raw, list):
        raise VendorError("invalid_request")
    listed = {str(r.id) for r in conn.execute(sa.text(f"SELECT id FROM ({ceremonies.LISTED_SQL}) c"))}
    if not all(isinstance(i, str) and i in listed for i in raw):
        raise VendorError("invalid_request", fields={"ceremony_ids": "unknown"})
    wanted, current = set(raw), set(vendor_get(conn, vendor_id)["ceremony_ids"])
    for ceremony_id in current - wanted:
        where = {"v": vendor_id, "c": ceremony_id}
        if conn.execute(
            sa.text("SELECT 1 FROM headcount_items WHERE vendor_id = :v AND ceremony_id = :c"), where
        ).first():
            raise VendorError("linked_items", 409)
        conn.execute(sa.text("DELETE FROM vendor_ceremonies WHERE vendor_id = :v AND ceremony_id = :c"), where)
    for ceremony_id in wanted - current:
        conn.execute(
            sa.text("INSERT INTO vendor_ceremonies (vendor_id, ceremony_id, added_by) VALUES (:v, :c, :by)"),
            {"v": vendor_id, "c": ceremony_id, "by": by.id},
        )
    return vendor_get(conn, vendor_id)


def serves(conn: sa.Connection, vendor_id, ceremony_id, lock: bool = False) -> bool:
    """`lock` holds the answer until the caller commits: it waits for a running `set_ceremonies`, and the
    next one waits for the caller (so it sees the Item the caller links)."""
    if lock:
        conn.execute(sa.text("SELECT 1 FROM vendors WHERE id = :v FOR SHARE"), {"v": vendor_id})
    return conn.execute(
        sa.text("SELECT 1 FROM vendor_ceremonies WHERE vendor_id = :v AND ceremony_id = :c"),
        {"v": vendor_id, "c": ceremony_id},
    ).first() is not None


def serving(conn: sa.Connection, ceremony_id) -> list[dict]:
    rows = conn.execute(
        sa.text(
            "SELECT v.id, v.name, v.kind, v.active FROM vendors v JOIN vendor_ceremonies vc ON vc.vendor_id = v.id"
            " WHERE vc.ceremony_id = :c ORDER BY lower(v.name), v.id"
        ),
        {"c": ceremony_id},
    )
    return [{"id": str(r.id), "name": r.name, "kind": r.kind, "active": r.active} for r in rows]


# ---- Vehicle Types -------------------------------------------------------------------------------

_VEHICLE = "id, name, seats, usual_price_per_trip, step_free, wheelchair_ready, cities, all_cities, active"


def _vehicle_shape(row, costs: bool) -> dict:
    out = {
        "id": str(row.id), "name": row.name, "seats": row.seats, "step_free": row.step_free,
        "wheelchair_ready": row.wheelchair_ready, "cities": list(row.cities), "all_cities": row.all_cities, "active": row.active,
    }
    if costs:
        out["usual_price_per_trip"] = row.usual_price_per_trip
    return out


def vehicle_type_get(conn: sa.Connection, vehicle_type_id, costs: bool = False) -> dict | None:
    if vehicle_type_id is None:
        return None
    row = conn.execute(sa.text(f"SELECT {_VEHICLE} FROM vehicle_types WHERE id = :id"), {"id": vehicle_type_id}).one_or_none()
    return _vehicle_shape(row, costs) if row else None


def vehicle_type_list(conn: sa.Connection, active: bool | None = None, city: str | None = None, costs: bool = False) -> list[dict]:
    where, params = " WHERE true", {}
    if active is not None:
        where, params["active"] = where + " AND active = :active", active
    clause, more = _in_city(city)
    sql = f"SELECT {_VEHICLE} FROM vehicle_types{where}{clause} ORDER BY seats, lower(name), id"
    return [_vehicle_shape(r, costs) for r in conn.execute(sa.text(sql), {**params, **more}).all()]


def _vehicle_fields(body: dict, current: dict | None, costs: bool) -> dict:
    allowed = {"name", "seats", "usual_price_per_trip", "step_free", "wheelchair_ready", "cities", "all_cities", "active"}
    if not isinstance(body, dict) or set(body) - allowed or (current is None and not {"name", "seats"} <= set(body)):
        raise VendorError("invalid_request")
    if "usual_price_per_trip" in body and not costs:
        raise VendorError("price_needs_view_costs")
    out: dict = {}
    if "name" in body:
        out["name"] = _text(body["name"], "name", 100, required=True)
    if "seats" in body:
        seats = body["seats"]
        if isinstance(seats, bool) or not isinstance(seats, int):
            raise _bad("seats")
        if seats < 1:
            raise VendorError("seats_below_one", fields={"seats": "seats_below_one"})
        if seats > 100:
            raise _bad("seats")
        out["seats"] = seats
    if "usual_price_per_trip" in body:
        price = body["usual_price_per_trip"]
        if price is not None and (isinstance(price, bool) or not isinstance(price, int) or not 0 <= price <= 10_000_000):
            raise _bad("usual_price_per_trip")
        out["usual_price_per_trip"] = price
    for field in ("step_free", "wheelchair_ready", "active"):
        if field in body:
            out[field] = _bool(body[field], field)
    if "cities" in body or "all_cities" in body:
        out["cities"], out["all_cities"] = _cities(body, (current["cities"], current["all_cities"]) if current else None)
    step_free = out.get("step_free", current["step_free"] if current else False)
    wheelchair = out.get("wheelchair_ready", current["wheelchair_ready"] if current else False)
    if wheelchair and not step_free:
        raise VendorError("wheelchair_needs_step_free", fields={"wheelchair_ready": "wheelchair_needs_step_free"})
    return out


def vehicle_type_create(conn: sa.Connection, body: dict, by, costs: bool) -> dict:
    fields = _vehicle_fields(body, None, costs)
    new_id = uuid.uuid4()
    fields.setdefault("cities", [])
    fields.setdefault("all_cities", False)
    columns = ["id", "created_by", *fields]
    conn.execute(
        sa.text(f"INSERT INTO vehicle_types ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})"),
        {"id": new_id, "created_by": by.id, **fields},
    )
    return vehicle_type_get(conn, new_id, costs)


def vehicle_type_edit(conn: sa.Connection, vehicle_type_id, body: dict, costs: bool) -> dict:
    current = vehicle_type_get(conn, vehicle_type_id)
    if current is None:
        raise VendorError("not_found", 404)
    fields = _vehicle_fields(body, current, costs)
    if fields:
        sets = ", ".join(f"{c} = :{c}" for c in fields)
        conn.execute(sa.text(f"UPDATE vehicle_types SET {sets}, updated_at = now() WHERE id = :id"), {"id": vehicle_type_id, **fields})
    return vehicle_type_get(conn, vehicle_type_id, costs)
