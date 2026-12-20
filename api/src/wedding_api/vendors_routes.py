"""Vendors and Vehicle Types routes (Spec 6.1, #306). `vendors.py` does the work.

    GET   /api/vendors?active=&kind=&city=       (manage_setup or manage_bookings)
    POST  /api/vendors                           (manage_setup)
    GET   /api/vendors/{id}                      (manage_setup or manage_bookings)
    PATCH /api/vendors/{id}                      (manage_setup; `active: false` deactivates, nothing is deleted)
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

logs.register_field("code", "enum")
logs.register_field("vendor", "id")
logs.register_field("vehicle_type", "id")


def _refusal(error: vendors.VendorError) -> JSONResponse:
    body: dict = {"error": error.code}
    if error.fields:
        body["fields"] = error.fields
    return JSONResponse(body, status_code=error.status)


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


_FLAGS = {"true": True, "false": False, None: None}
_NOT_FOUND = JSONResponse({"error": "not_found"}, status_code=404)


def vendors_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()
    staff = ("manage_setup", "manage_bookings")

    def costs_for(request: Request, actor) -> bool:
        return bool(request.app.state.access.may(actor, "view_costs"))

    def bad_flag(active):
        return JSONResponse({"error": "invalid_request", "fields": {"active": "invalid_active"}}, status_code=422) if active not in _FLAGS else None

    @router.get("/api/vendors")
    def list_vendors(active: str | None = None, kind: str | None = None, city: str | None = None, actor=require_any(*staff)):
        if bad_flag(active) or (kind is not None and kind not in vendors.VENDOR_KINDS):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"vendors": vendors.vendor_list(conn, _FLAGS[active], kind, city)}

    @router.post("/api/vendors")
    async def add_vendor(request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                vendor = vendors.vendor_create(conn, body, actor)
        except vendors.VendorError as error:
            logs.event("vendor refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("vendor added", vendor=vendor["id"], by=actor.id)
        return JSONResponse(vendor, status_code=201)

    @router.get("/api/vendors/{vendor_id}")
    def one_vendor(vendor_id: str, actor=require_any(*staff)):
        with engine.connect() as conn:
            vendor = vendors.vendor_get(conn, parse_uuid(vendor_id))
        return vendor if vendor else _NOT_FOUND

    @router.patch("/api/vendors/{vendor_id}")
    async def change_vendor(vendor_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                vendor = vendors.vendor_edit(conn, parse_uuid(vendor_id), body)
        except vendors.VendorError as error:
            logs.event("vendor refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("vendor edited", vendor=vendor["id"], count=len(body), by=actor.id)
        return vendor

    @router.get("/api/vehicle-types")
    def list_vehicle_types(request: Request, active: str | None = None, city: str | None = None, actor=require_any(*staff)):
        if bad_flag(active):
            return bad_flag(active)
        with engine.connect() as conn:
            return {"vehicle_types": vendors.vehicle_type_list(conn, _FLAGS[active], city, costs_for(request, actor))}

    @router.post("/api/vehicle-types")
    async def add_vehicle_type(request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                row = vendors.vehicle_type_create(conn, body, actor, costs_for(request, actor))
        except vendors.VendorError as error:
            logs.event("vehicle type refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("vehicle type added", vehicle_type=row["id"], by=actor.id)
        return JSONResponse(row, status_code=201)

    @router.get("/api/vehicle-types/{vehicle_type_id}")
    def one_vehicle_type(vehicle_type_id: str, request: Request, actor=require_any(*staff)):
        with engine.connect() as conn:
            row = vendors.vehicle_type_get(conn, parse_uuid(vehicle_type_id), costs_for(request, actor))
        return row if row else _NOT_FOUND

    @router.patch("/api/vehicle-types/{vehicle_type_id}")
    async def change_vehicle_type(vehicle_type_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                row = vendors.vehicle_type_edit(conn, parse_uuid(vehicle_type_id), body, costs_for(request, actor))
        except vendors.VendorError as error:
            logs.event("vehicle type refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("vehicle type edited", vehicle_type=row["id"], count=len(body), by=actor.id)
        return row

    return router
