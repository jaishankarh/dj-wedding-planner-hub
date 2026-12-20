"""Vendors and Vehicle Types (Spec 6.1, #306): the only writer of `vendors` and `vehicle_types`, and the read
interface later specs use (Hotels name a Vendor, Travel Options name a Vendor and a Vehicle Type, Cab Pooling
reads seats; none query the tables themselves).

    vendor_get(conn, id, costs)  /  vendor_list(conn, active=None, kind=None, city=None, costs=False)
    vehicle_type_get(conn, id, costs)  /  vehicle_type_list(conn, active=None, city=None, costs=False)
    vendor_create(conn, body, by)   vendor_edit(conn, id, body)
    vehicle_type_create(conn, body, by, costs)   vehicle_type_edit(conn, id, body, costs)

`costs` says whether the caller holds View Costs: without it the usual price is absent from every read, and a
write that mentions it is `422 price_needs_view_costs`. Cities are `cities` (names) or `all_cities: true`
(then `cities` is empty). Rows are deactivated (`active: false`), never deleted. Writes raise `VendorError`
(a code, a status, optional field codes) and change nothing; no error echoes a value. Nothing is logged here.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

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

_VENDOR = "id, name, kind, cities, all_cities, contact_phone, contact_email, note, active"


def _vendor_shape(row) -> dict:
    return {
        "id": str(row.id), "name": row.name, "kind": row.kind, "cities": list(row.cities), "all_cities": row.all_cities,
        "contact_phone": row.contact_phone, "contact_email": row.contact_email, "note": row.note, "active": row.active,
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
