"""Hotels, Room Types and Room Blocks routes (Spec 6.1, #305). The Hotels module (`hotels.py`) does the work.

    GET   /api/hotels?city=                       Hotels with their Place's name and city      (manage_setup or manage_bookings)
    POST  /api/hotels                             `{place_id, id_required_at_check_in?, check_in_time?, check_out_time?, note?}`  (manage_setup)
    GET   /api/hotels/{id}                        one Hotel with its Room Types
    PATCH /api/hotels/{id}                        id_required_at_check_in, check_in_time, check_out_time, note
    GET   /api/hotels/{id}/room-types             active and inactive Room Types
    POST  /api/hotels/{id}/room-types             `{name, sleeps, max_occupancy?, features?, usual_price_per_night?, extra_bed_price?}`
    PATCH /api/room-types/{id}                    any of those, and `active` (Room Types are deactivated, never deleted)
    GET   /api/room-types/{id}/blocks             one row per night
    POST  /api/room-types/{id}/blocks             `{first_night, last_night, rooms_held, release_date}`: a run of nights, one row each, upsert
    PATCH /api/room-types/{id}/blocks/{night}     `{rooms_held?, release_date?}` for one night

Reads are open to `manage_setup` and `manage_bookings`, writes to `manage_setup`. The two prices are in a read only
for a `view_costs` holder, and a write naming either without it is `422 price_needs_view_costs`. Errors are
`{"error": code}` (422 also `fields`; 409 `hotel_exists` also `hotel_id`); unknown ids are `404 not_found`.
Names, notes and prices are never logged.
"""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import hotels, logs
from .route_policy import parse_uuid, require, require_any

logs.register_field("hotel", "id")
logs.register_field("room_type", "id")

CITY_MAX = 100


def _refusal(error: hotels.HotelError) -> JSONResponse:
    body: dict = {"error": error.code}
    if error.fields:
        body["fields"] = error.fields
    body.update(error.details)
    return JSONResponse(body, status_code=error.status)


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


def hotels_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()
    reads = ("manage_setup", "manage_bookings")

    def costs(request: Request, actor) -> bool:
        return request.app.state.access.may(actor, "view_costs")

    def refused(error: hotels.HotelError, actor) -> JSONResponse:
        logs.event("hotel refused", code=error.code, by=actor.id)
        return _refusal(error)

    @router.get("/api/hotels")
    def listing(city: str | None = None, actor=require_any(*reads)):
        if city is not None and len(city) > CITY_MAX:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"hotels": hotels.list_hotels(conn, city)}

    @router.post("/api/hotels")
    async def create(request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                hotel = hotels.create_hotel(conn, body, actor)
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("hotel added", hotel=hotel["id"], by=actor.id)
        return JSONResponse(hotel, status_code=201)

    @router.get("/api/hotels/{hotel_id}")
    def one(hotel_id: str, request: Request, actor=require_any(*reads)):
        with engine.connect() as conn:
            hotel = hotels.get_hotel(conn, parse_uuid(hotel_id), costs(request, actor))
        return hotel if hotel else JSONResponse({"error": "not_found"}, status_code=404)

    @router.patch("/api/hotels/{hotel_id}")
    async def change(hotel_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                hotel, changed = hotels.edit_hotel(conn, parse_uuid(hotel_id), body)
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("hotel edited", hotel=hotel["id"], count=len(changed), by=actor.id)
        return hotel

    @router.get("/api/hotels/{hotel_id}/room-types")
    def room_types(hotel_id: str, request: Request, actor=require_any(*reads)):
        with engine.connect() as conn:
            if hotels.get_hotel(conn, parse_uuid(hotel_id)) is None:
                return JSONResponse({"error": "not_found"}, status_code=404)
            return {"room_types": hotels.list_room_types(conn, parse_uuid(hotel_id), costs(request, actor))}

    @router.post("/api/hotels/{hotel_id}/room-types")
    async def add_room_type(hotel_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                room = hotels.create_room_type(conn, parse_uuid(hotel_id), body, costs(request, actor))
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("room type added", hotel=hotel_id, room_type=room["id"], by=actor.id)
        return JSONResponse(room, status_code=201)

    @router.patch("/api/room-types/{room_type_id}")
    async def change_room_type(room_type_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                room, changed = hotels.edit_room_type(conn, parse_uuid(room_type_id), body, costs(request, actor))
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("room type edited", room_type=room["id"], count=len(changed), by=actor.id)
        return room

    @router.get("/api/room-types/{room_type_id}/blocks")
    def blocks(room_type_id: str, actor=require_any(*reads)):
        with engine.connect() as conn:
            if hotels.get_room_type(conn, parse_uuid(room_type_id)) is None:
                return JSONResponse({"error": "not_found"}, status_code=404)
            return {"blocks": hotels.list_blocks(conn, parse_uuid(room_type_id))}

    @router.post("/api/room-types/{room_type_id}/blocks")
    async def block_run(room_type_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                run = hotels.set_block_run(conn, parse_uuid(room_type_id), body)
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("room block set", room_type=room_type_id, count=len(run), by=actor.id)
        return JSONResponse({"blocks": run}, status_code=201)

    @router.patch("/api/room-types/{room_type_id}/blocks/{night}")
    async def block_night(room_type_id: str, night: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                block = hotels.edit_block_night(conn, parse_uuid(room_type_id), night, body)
        except hotels.HotelError as error:
            return refused(error, actor)
        logs.event("room block night edited", room_type=room_type_id, by=actor.id)
        return block

    return router
