"""What the setup routes (Places, Vendors, Hotels; Spec 6.1) share, so the three stay the same."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

CITY_MAX = 100
SETUP_PERMISSIONS = ("manage_setup", "manage_bookings")  # who may read the setup lists (writes need manage_setup)
FLAGS = {"true": True, "false": False, None: None}  # a `?flag=true|false` query value


async def read_json(request: Request):
    """The request's JSON body, or None when it isn't JSON."""
    try:
        return await request.json()
    except ValueError:
        return None


def refusal(error) -> JSONResponse:
    """`{"error": code}` plus the error's `fields` and `details` when it has them; never echoes a value."""
    body: dict = {"error": error.code}
    if error.fields:
        body["fields"] = error.fields
    body.update(getattr(error, "details", None) or {})
    return JSONResponse(body, status_code=error.status)


def bad_flag(name: str, value) -> JSONResponse | None:
    """The 422 for a flag query value that isn't `true` or `false`, else None."""
    if value in FLAGS:
        return None
    return JSONResponse({"error": "invalid_request", "fields": {name: f"invalid_{name}"}}, status_code=422)


def may_view_costs(request: Request, actor) -> bool:
    return bool(request.app.state.access.may(actor, "view_costs"))
