"""RSVP status for staff, and attendance recorded on a Household's behalf (Spec 4.3, #199).

    GET /api/households/{household_id}/rsvp             who is invited to what, and each answer
    PUT /api/households/{household_id}/rsvp/attendance  {"how": "phone"|"in_person"|"message", "answers": [...]}
    GET /api/rsvp/summary                               counts per Ceremony and each Household's status, in reach

All need Record Attendance or Enter RSVPs (both Household-scoped; the panel also opens to Request
Assistance, whose holders are not sent the attendance `answers`), so a Household outside the caller's reach is `404 not_found` like a missing one. A
panel carries `stays` (Stay Window, Stay Need, Assistance Request state; #200) and `travel` (Travel
Legs, their answers and request states, and stale answers; #201) and `transfers` (rides with the
typed place and time, request states and stale answers; #202) only for holders of Request Assistance
or Enter RSVPs. Never bookings or costs. Writing goes through the one RSVP module (`rsvp.answer_attendance`), as
entered on behalf; its rules (the invited pairs, the override lock, one history entry a change) apply.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import override_lock, rsvp
from .ceremonies import LISTED_SQL, PROGRAMME_ORDER
from .households import HEARD_HOWS, Households
from .invitations import invited_in_household, invited_pairs_sql
from .route_policy import NOT_FOUND_BODY, parse_uuid, require_any, require_household

NEEDS = ("record_attendance", "enter_rsvps")
SEES_NEEDS = ("request_assistance", "enter_rsvps")  # who sees stay and travel answers and request states


def _not_found() -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404)


def _invalid(field: str, code: str) -> JSONResponse:
    return JSONResponse({"error": "invalid_request", "fields": {field: code}}, status_code=422)


def _listed(conn: sa.Connection, ids: set) -> list[dict]:
    """These Ceremonies in programme order, as the panel and summary name them."""
    rows = conn.execute(
        sa.text(f"SELECT c.id, c.name, c.date FROM ({LISTED_SQL}) c WHERE c.id = ANY(:ids){PROGRAMME_ORDER}"), {"ids": list(ids)}
    )
    return [
        {"id": str(r.id), "name": r.name, "date": r.date.isoformat() if r.date else None, "date_tba": r.date is None}
        for r in rows
    ]


def household_rsvp(
    conn: sa.Connection, households: Households, household_id: uuid.UUID, needs: bool, attendance: bool = True
) -> dict | None:
    """One Household's RSVP as staff see it; None unless it is accepted and not removed."""
    found = households.for_link(conn, household_id)  # names and Age Groups only, nothing staff wrote
    if found is None:
        return None
    invited = invited_in_household(conn, household_id)
    guests = {g["id"] for g in found["guests"]}
    asked = {
        "stays": rsvp.stays_of(conn, guests, invited, staff=True),
        "travel": rsvp.travel_of(conn, household_id, guests, invited, staff=True),
        "transfers": rsvp.transfers_of(conn, guests, invited, staff=True),
    } if needs else {}
    return {
        **asked,
        "household": {"id": str(household_id), "name": found["name"]},
        "guests": [
            {"id": str(g["id"]), "name": g["name"], "age_group": g["age_group"],
             "ceremonies": [str(c) for c in invited.get(g["id"], [])]}
            for g in found["guests"]
        ],
        "ceremonies": _listed(conn, {c for ids in invited.values() for c in ids}),
        **({"answers": rsvp.answers_of(conn, guests, invited, staff=True)} if attendance else {}),
    }


def _status(invited: int, answered: int) -> str:
    if invited == 0:
        return "not_invited"
    if answered == 0:
        return "not_answered"
    return "answered" if answered == invited else "partly"


def summary(conn: sa.Connection, reach_sql: str, params: dict) -> dict:
    """Counts per Ceremony and each Household's status, over the Households in reach."""
    households = conn.execute(
        sa.text(f"SELECT h.id, h.name FROM households h WHERE h.removed_at IS NULL AND {reach_sql} ORDER BY lower(h.name), h.id"),
        params,
    ).all()
    pairs = conn.execute(
        sa.text(
            "SELECT i.household_id, i.ceremony_id, a.answer"
            f" FROM ({invited_pairs_sql()}) i JOIN households h ON h.id = i.household_id"
            " LEFT JOIN attendance a ON a.guest_id = i.guest_id AND a.ceremony_id = i.ceremony_id"
            f" WHERE h.removed_at IS NULL AND {reach_sql}"
        ),
        params,
    ).all()
    counts: dict = {}
    per_household: dict = {}
    for p in pairs:
        ceremony = counts.setdefault(p.ceremony_id, {"attending": 0, "not_attending": 0, "unanswered": 0})
        ceremony[p.answer or "unanswered"] += 1
        tally = per_household.setdefault(p.household_id, [0, 0])
        tally[0] += 1
        tally[1] += p.answer is not None
    rows = []
    for h in households:
        invited, answered = per_household.get(h.id, (0, 0))
        rows.append({"id": str(h.id), "name": h.name, "invited": invited, "answered": answered, "status": _status(invited, answered)})
    return {
        "ceremonies": [{**c, **counts[uuid.UUID(c["id"])]} for c in _listed(conn, set(counts))],
        "households": rows,
    }


def rsvp_staff_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    def holds(request: Request, actor, household_id: uuid.UUID, names: tuple[str, ...]) -> bool:
        return any(request.app.state.access.may(actor, name, household=household_id) for name in names)

    @router.get("/api/households/{household_id}/rsvp")
    def panel(household_id: str, request: Request, actor=require_household(*NEEDS, "request_assistance")):
        hid = parse_uuid(household_id)
        with engine.connect() as conn:
            found = household_rsvp(
                conn, households, hid, holds(request, actor, hid, SEES_NEEDS), holds(request, actor, hid, NEEDS)
            ) if hid else None
        return found if found else _not_found()

    @router.put("/api/households/{household_id}/rsvp/attendance")
    def record(household_id: str, request: Request, body: Any = Body(None), actor=require_household(*NEEDS)):
        hid = parse_uuid(household_id)
        if hid is None:
            return _not_found()
        body = body if isinstance(body, dict) else {}
        how = body.get("how")
        if how is None:
            return _invalid("how", "required")
        if how not in HEARD_HOWS:
            return _invalid("how", "invalid_how")
        staff = rsvp.Actor(rsvp.STAFF, actor.id, how=how, role=actor.role)
        try:
            with engine.begin() as conn:
                rsvp.answer_attendance(conn, staff, hid, body.get("answers"), clock())
                return household_rsvp(conn, households, hid, holds(request, actor, hid, SEES_NEEDS))
        except rsvp.Invalid as error:
            return _invalid("answers", error.code)
        except rsvp.OutOfScope:
            return _not_found()
        except override_lock.Overridden:
            return JSONResponse(override_lock.OVERRIDDEN_BODY, status_code=409)

    @router.get("/api/rsvp/summary")
    def totals(request: Request, actor=require_any(*NEEDS)):
        reach_sql, params = request.app.state.access.household_reach(actor).clause("h")
        with engine.connect() as conn:
            return summary(conn, reach_sql, params)

    return router
