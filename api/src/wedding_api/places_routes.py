"""Places routes (Spec 6.1, #303). The Places module (`places.py`) does the work; place search is the provider's.

    GET   /api/places/search?q=&session=&city=   suggestions as you type; nothing stored  (manage_setup or manage_bookings)
    POST  /api/places                            `{place_ref, session, kind?, city?}` or typed `{name, address?, city, kind?, pin?}`
    GET   /api/places?city=&unpinned=            shared Places not merged away
    GET   /api/places/{place_id}                 one Place (a merged one shows `merged_into`)
    PATCH /api/places/{place_id}                 name, address, city, kind
    POST  /api/places/{place_id}/pin             `{place_ref, session}` (source google) or `{pin}` (link or `lat,lng`; source hand)
    POST  /api/places/{place_id}/merge           `{into}` (manage_setup only)

Search text, typed addresses and pins are personal data: they are never logged (the access log carries only the
route template, `request_ids.py`), never put in a path, and never echoed in an error. Errors are `{"error": code}`
(422 also `fields`, 409 `google_place_taken` also `place_id`); an unknown id is `404 not_found`;
`place_search_unavailable` is `503` with the provider's code.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import logs, places
from .providers import PLACE_SESSION, PlaceNotFound, PlaceSearchUnavailable, ProviderError
from .route_policy import parse_uuid, require, require_any

logs.register_field("code", "enum")
logs.register_field("place", "id")

QUERY_MAX = 100
CITY_MAX = 100


def _refusal(error: places.PlaceError) -> JSONResponse:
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


def _session_ok(value) -> bool:
    return isinstance(value, str) and PLACE_SESSION.fullmatch(value) is not None


def _unavailable(error: PlaceSearchUnavailable) -> JSONResponse:
    logs.event("place search unavailable", level="warning", code=error.code)
    return JSONResponse({"error": error.error, "code": error.code}, status_code=503)


def places_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    staff = ("manage_setup", "manage_bookings")

    def details_of(request: Request, body: dict):
        """The provider's details for a `{place_ref, session}` body, or a JSONResponse refusal."""
        ref, session = body.get("place_ref"), body.get("session")
        if not isinstance(ref, str) or not 1 <= len(ref) <= 400 or not _session_ok(session):
            return JSONResponse({"error": "invalid_request", "fields": {"place_ref": "invalid_place_ref", "session": "invalid_session"}}, status_code=422)
        try:
            return request.app.state.providers.place_search.details(ref, session)
        except PlaceNotFound:
            return JSONResponse({"error": "place_not_found"}, status_code=404)
        except PlaceSearchUnavailable as error:
            return _unavailable(error)
        except ProviderError:
            return JSONResponse({"error": "invalid_request"}, status_code=422)

    @router.get("/api/places/search")
    def search(request: Request, q: str = "", session: str = "", city: str | None = None, actor=require_any(*staff)):
        if not q.strip():  # nothing typed yet: nothing to ask (and the release smoke GETs every route bare)
            return {"suggestions": []}
        if len(q) > QUERY_MAX or not _session_ok(session) or (city is not None and len(city) > CITY_MAX):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        try:
            found = request.app.state.providers.place_search.suggest(q, session, city)
        except PlaceSearchUnavailable as error:
            return _unavailable(error)
        logs.event("place search", count=len(found), by=actor.id)
        return {"suggestions": [{"place_ref": s.place_ref, "name": s.name, "secondary": s.secondary, "city": s.city} for s in found]}

    @router.post("/api/places")
    async def create(request: Request, actor=require_any(*staff)):
        body = await _json(request)
        if not isinstance(body, dict):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        try:
            if "place_ref" in body:
                details = details_of(request, body)
                if isinstance(details, JSONResponse):
                    return details
                with engine.begin() as conn:
                    place, created = places.find_or_create_from_search(conn, details, actor, body.get("kind"), body.get("city"))
            else:
                with engine.begin() as conn:
                    place, created = places.create_typed(conn, body, actor), True
        except places.PlaceError as error:
            logs.event("place refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("place added" if created else "place reused", place=place["id"], by=actor.id)
        return JSONResponse(place, status_code=201 if created else 200)

    @router.get("/api/places")
    def listing(city: str | None = None, unpinned: str | None = None, actor=require_any(*staff)):
        flags = {"true": True, "false": False, None: None}
        if unpinned not in flags:
            return JSONResponse({"error": "invalid_request", "fields": {"unpinned": "invalid_unpinned"}}, status_code=422)
        with engine.connect() as conn:
            return {"places": places.list_places(conn, city, flags[unpinned])}

    @router.get("/api/places/{place_id}")
    def one(place_id: str, actor=require_any(*staff)):
        with engine.connect() as conn:
            place = places.get(conn, parse_uuid(place_id))
        return place if place else JSONResponse({"error": "not_found"}, status_code=404)

    @router.patch("/api/places/{place_id}")
    async def change(place_id: str, request: Request, actor=require_any(*staff)):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                place, changed = places.edit(conn, parse_uuid(place_id), body)
        except places.PlaceError as error:
            logs.event("place refused", code=error.code, by=actor.id)
            return _refusal(error)
        if changed:
            logs.event("place edited", place=place["id"], count=len(changed), by=actor.id)
        return place

    @router.post("/api/places/{place_id}/pin")
    async def set_pin(place_id: str, request: Request, actor=require_any(*staff)):
        body = await _json(request)
        if not isinstance(body, dict) or (("pin" in body) == ("place_ref" in body)):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        details = None
        if "place_ref" in body:
            details = details_of(request, body)
            if isinstance(details, JSONResponse):
                return details
        try:
            with engine.begin() as conn:
                place = places.pin(conn, parse_uuid(place_id), body.get("pin"), details)
        except places.PlaceError as error:
            logs.event("place refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("place pinned", place=place["id"], result=place["pin_source"], by=actor.id)
        return place

    @router.post("/api/places/{place_id}/merge")
    async def merge(place_id: str, request: Request, actor=require("manage_setup")):
        body = await _json(request)
        into = parse_uuid(body.get("into")) if isinstance(body, dict) else None
        if not isinstance(body, dict) or set(body) != {"into"}:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        try:
            with engine.begin() as conn:
                place = places.merge(conn, parse_uuid(place_id), into, actor)
        except places.PlaceError as error:
            logs.event("place refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("places merged", place=place["id"], by=actor.id)
        return place

    return router
