"""Vendors and Vehicle Types routes (Spec 6.1, #306). `vendors.py` does the work.

    GET   /api/vendors?active=&kind=&city=       (manage_setup or manage_bookings)
    POST  /api/vendors                           (manage_setup)
    GET   /api/vendors/{id}                      (manage_setup or manage_bookings)
    PATCH /api/vendors/{id}                      (manage_setup; `active: false` deactivates, nothing is deleted)
    PUT   /api/vendors/{id}/ceremonies           (manage_setup; `{ceremony_ids}`, Spec 6c.1 #325)
    GET/POST /api/vehicle-types, GET/PATCH /api/vehicle-types/{id}    the same

The usual price per trip is in a Vehicle Type read only for callers holding View Costs, and a write that
mentions it without View Costs is `422 price_needs_view_costs`. Errors are `{"error": code}` (422 may add
`fields`), never echoing a value; an unknown id is `404 not_found`. Logs carry ids, enums and counts only.
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import logs, vendors
from .route_policy import parse_uuid, require, require_any
from .setup_routes import FLAGS, SETUP_PERMISSIONS, bad_flag, may_view_costs, read_json, refusal

logs.register_field("code", "enum")
logs.register_field("vendor", "id")
logs.register_field("vehicle_type", "id")


_NOT_FOUND = JSONResponse({"error": "not_found"}, status_code=404)


def vendors_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()
    staff = SETUP_PERMISSIONS

    @router.get("/api/vendors")
    def list_vendors(active: str | None = None, kind: str | None = None, city: str | None = None, actor=require_any(*staff)):
        if bad := bad_flag("active", active):
            return bad
        if kind is not None and kind not in vendors.VENDOR_KINDS:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"vendors": vendors.vendor_list(conn, FLAGS[active], kind, city)}

    @router.post("/api/vendors")
    async def add_vendor(request: Request, actor=require("manage_setup")):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                vendor = vendors.vendor_create(conn, body, actor)
        except vendors.VendorError as error:
            logs.event("vendor refused", code=error.code, by=actor.id)
            return refusal(error)
        logs.event("vendor added", vendor=vendor["id"], by=actor.id)
        return JSONResponse(vendor, status_code=201)

    @router.get("/api/vendors/{vendor_id}")
    def one_vendor(vendor_id: str, actor=require_any(*staff)):
        with engine.connect() as conn:
            vendor = vendors.vendor_get(conn, parse_uuid(vendor_id))
        return vendor if vendor else _NOT_FOUND

    @router.patch("/api/vendors/{vendor_id}")
    async def change_vendor(vendor_id: str, request: Request, actor=require("manage_setup")):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                vendor = vendors.vendor_edit(conn, parse_uuid(vendor_id), body)
        except vendors.VendorError as error:
            logs.event("vendor refused", code=error.code, by=actor.id)
            return refusal(error)
        logs.event("vendor edited", vendor=vendor["id"], count=len(body), by=actor.id)
        return vendor

    @router.put("/api/vendors/{vendor_id}/ceremonies")
    async def set_ceremonies(vendor_id: str, request: Request, actor=require("manage_setup")):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                vendor = vendors.set_ceremonies(conn, parse_uuid(vendor_id), body, actor)
        except vendors.VendorError as error:
            logs.event("vendor refused", code=error.code, by=actor.id)
            return refusal(error)
        logs.event("vendor ceremonies changed", vendor=vendor["id"], count=len(vendor["ceremony_ids"]), by=actor.id)
        return vendor

    @router.get("/api/vehicle-types")
    def list_vehicle_types(request: Request, active: str | None = None, city: str | None = None, actor=require_any(*staff)):
        if bad := bad_flag("active", active):
            return bad
        with engine.connect() as conn:
            return {"vehicle_types": vendors.vehicle_type_list(conn, FLAGS[active], city, may_view_costs(request, actor))}

    @router.post("/api/vehicle-types")
    async def add_vehicle_type(request: Request, actor=require("manage_setup")):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                row = vendors.vehicle_type_create(conn, body, actor, may_view_costs(request, actor))
        except vendors.VendorError as error:
            logs.event("vehicle type refused", code=error.code, by=actor.id)
            return refusal(error)
        logs.event("vehicle type added", vehicle_type=row["id"], by=actor.id)
        return JSONResponse(row, status_code=201)

    @router.get("/api/vehicle-types/{vehicle_type_id}")
    def one_vehicle_type(vehicle_type_id: str, request: Request, actor=require_any(*staff)):
        with engine.connect() as conn:
            row = vendors.vehicle_type_get(conn, parse_uuid(vehicle_type_id), may_view_costs(request, actor))
        return row if row else _NOT_FOUND

    @router.patch("/api/vehicle-types/{vehicle_type_id}")
    async def change_vehicle_type(vehicle_type_id: str, request: Request, actor=require("manage_setup")):
        body = await read_json(request)
        try:
            with engine.begin() as conn:
                row = vendors.vehicle_type_edit(conn, parse_uuid(vehicle_type_id), body, may_view_costs(request, actor))
        except vendors.VendorError as error:
            logs.event("vehicle type refused", code=error.code, by=actor.id)
            return refusal(error)
        logs.event("vehicle type edited", vehicle_type=row["id"], count=len(body), by=actor.id)
        return row

    return router
