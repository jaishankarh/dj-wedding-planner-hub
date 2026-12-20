"""Hot Periods (Spec 4.5, #185): stretches of time the app keeps itself ready for (ADR-013).

An Admin marks a Hot Period (a short name, a start and an end in India time). While it lasts, a
schedule in EventBridge Scheduler pings the API every 5 minutes (`rate(5 minutes)`), so one
instance is always warm; no provisioned concurrency. Each Hot Period is one schedule, and **every
write reconciles the row with its schedule**:

- a Hot Period that is on and not yet ended wants a schedule: `scheduler.put` (create or update);
- one that is switched off or has ended wants none: `scheduler.delete` (its row stays);
- a scheduler call that fails leaves the row saved with `schedule_state = not_in_place`; **Retry**
  reconciles again. The API says so (`schedule: "not_in_place"`), the screen offers Retry.

    list_(engine, scheduler, now)           every Hot Period, soonest first (also drops the schedules of ended ones)
    add(engine, scheduler, body, by, now)   a new one, on
    edit(engine, scheduler, id, body, by, now)   rename, move, switch on or off
    retry(engine, scheduler, id, by, now)   reconcile again
    remove(engine, scheduler, id, by, now)  delete the schedule, then the row

    GET    /api/hot-periods                  the list with state and schedule state (manage_hot_periods)
    POST   /api/hot-periods                  add (manage_hot_periods)
    PATCH  /api/hot-periods/{id}             name, starts_at, ends_at, enabled (manage_hot_periods)
    POST   /api/hot-periods/{id}/retry       reconcile the schedule again (manage_hot_periods)
    DELETE /api/hot-periods/{id}             remove it and its schedule (manage_hot_periods)

State: `off` (switched off, not ended), `upcoming`, `active`, `ended`. The warm ping itself is in
`events.py`: it touches no Household data. Logs carry ids and codes only: never names (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from . import logs
from .providers import ProviderError, Scheduler
from .route_policy import parse_uuid, require

logs.register_field("code", "enum")

IST = timezone(timedelta(hours=5, minutes=30))
WARM_PING = {"command": "warm-ping"}  # what each schedule delivers to the API
NAME_MAX = 80
MAX_LENGTH = timedelta(days=14)
EDITABLE = ("name", "starts_at", "ends_at", "enabled")
_COLUMNS = (
    "id, name, starts_at, ends_at, enabled, ceremony_id, schedule_name, schedule_state,"
    " (SELECT c.name FROM ceremonies c WHERE c.id = ceremony_id) AS ceremony_name"
)


class HotPeriodError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


# ---- Validation ----------------------------------------------------------------------------------


def _name(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= NAME_MAX:
        raise HotPeriodError("invalid_name")
    return value.strip()


def _time(value) -> datetime:
    """An ISO date and time; one without an offset is India time. Kept as UTC."""
    if not isinstance(value, str):
        raise HotPeriodError("invalid_time")
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        raise HotPeriodError("invalid_time") from None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=IST)).astimezone(UTC)


def _check_range(starts_at: datetime, ends_at: datetime, now: datetime) -> None:
    if ends_at <= starts_at:
        raise HotPeriodError("ends_before_start")
    if ends_at - starts_at > MAX_LENGTH:
        raise HotPeriodError("too_long")
    if ends_at <= now:
        raise HotPeriodError("ends_in_the_past")


# ---- Reads ---------------------------------------------------------------------------------------


def state_of(row, now: datetime) -> str:
    if row.ends_at <= now:
        return "ended"
    if not row.enabled:
        return "off"
    return "upcoming" if now < row.starts_at else "active"


def _shape(row, now: datetime) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "starts_at": row.starts_at.astimezone(IST).isoformat(timespec="minutes"),
        "ends_at": row.ends_at.astimezone(IST).isoformat(timespec="minutes"),
        "enabled": row.enabled,
        "state": state_of(row, now),
        "schedule": row.schedule_state,
        "schedule_name": row.schedule_name,
        "ceremony_id": str(row.ceremony_id) if row.ceremony_id else None,
        "ceremony_name": row.ceremony_name,
    }


def _row(conn: sa.Connection, hot_period_id):
    return conn.execute(sa.text(f"SELECT {_COLUMNS} FROM hot_periods WHERE id = :id"), {"id": hot_period_id}).one_or_none()


# ---- Reconciling a row with its schedule ---------------------------------------------------------


def _reconcile(engine: sa.Engine, scheduler: Scheduler, hot_period_id, by, now: datetime):
    """Make the schedule match the row, record the outcome, and return the row."""
    with engine.connect() as conn:
        row = _row(conn, hot_period_id)
    wanted = row.enabled and row.ends_at > now
    state = "in_place" if wanted else "deleted"
    try:
        if wanted:
            scheduler.put(row.schedule_name, row.starts_at, row.ends_at, WARM_PING)
        elif row.schedule_state != "deleted":
            scheduler.delete(row.schedule_name)
    except ProviderError:
        state = "not_in_place"
        logs.event("hot period schedule failed", level="warning", id=row.id, by=by.id, code="scheduler_refused")
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE hot_periods SET schedule_state = :state WHERE id = :id"), {"state": state, "id": row.id})
        return _row(conn, row.id)


def list_(engine: sa.Engine, scheduler: Scheduler, now: datetime, by) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(sa.text(f"SELECT {_COLUMNS} FROM hot_periods ORDER BY starts_at, id")).all()
    shaped = []
    for row in rows:
        if row.ends_at <= now and row.schedule_state != "deleted":  # ended: its schedule goes, its row stays
            row = _reconcile(engine, scheduler, row.id, by, now)
        shaped.append(_shape(row, now))
    return shaped


# ---- Writes --------------------------------------------------------------------------------------


def add(engine: sa.Engine, scheduler: Scheduler, body, by, now: datetime) -> dict:
    if not isinstance(body, dict) or not {"name", "starts_at", "ends_at"} <= set(body) or set(body) - set(EDITABLE[:3]):
        raise HotPeriodError("invalid_request")
    name, starts_at, ends_at = _name(body["name"]), _time(body["starts_at"]), _time(body["ends_at"])
    _check_range(starts_at, ends_at, now)
    hot_period_id = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO hot_periods (id, name, starts_at, ends_at, schedule_name, created_by, updated_by) "
                "VALUES (:id, :name, :starts_at, :ends_at, :schedule, :by, :by)"
            ),
            {"id": hot_period_id, "name": name, "starts_at": starts_at, "ends_at": ends_at,
             "schedule": f"hot-period-{hot_period_id}", "by": by.id},
        )
    row = _reconcile(engine, scheduler, hot_period_id, by, now)
    logs.event("hot period added", id=hot_period_id, by=by.id)
    return _shape(row, now)


def edit(engine: sa.Engine, scheduler: Scheduler, hot_period_id, body, by, now: datetime) -> dict:
    if not isinstance(body, dict) or not body or set(body) - set(EDITABLE):
        raise HotPeriodError("invalid_request")
    with engine.connect() as conn:
        row = _row(conn, hot_period_id)
    if row is None:
        raise HotPeriodError("not_found", 404)
    if row.ends_at <= now:
        raise HotPeriodError("already_ended", 409)
    changes = {}
    if "name" in body:
        changes["name"] = _name(body["name"])
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise HotPeriodError("invalid_request")
        changes["enabled"] = body["enabled"]
    starts_at = changes["starts_at"] = _time(body["starts_at"]) if "starts_at" in body else row.starts_at
    ends_at = changes["ends_at"] = _time(body["ends_at"]) if "ends_at" in body else row.ends_at
    _check_range(starts_at, ends_at, now)
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "UPDATE hot_periods SET "
                + ", ".join(f"{column} = :{column}" for column in changes)
                + ", updated_by = :by, updated_at = now() WHERE id = :id"
            ),
            {**changes, "by": by.id, "id": hot_period_id},
        )
    saved = _reconcile(engine, scheduler, hot_period_id, by, now)
    logs.event("hot period changed", id=hot_period_id, by=by.id)
    return _shape(saved, now)


def retry(engine: sa.Engine, scheduler: Scheduler, hot_period_id, by, now: datetime) -> dict:
    with engine.connect() as conn:
        if _row(conn, hot_period_id) is None:
            raise HotPeriodError("not_found", 404)
    return _shape(_reconcile(engine, scheduler, hot_period_id, by, now), now)


def remove(engine: sa.Engine, scheduler: Scheduler, hot_period_id, by, now: datetime) -> None:
    """Delete the schedule first. If the scheduler refuses, the row stays, switched off and *not in
    place*, so nothing is left running that the screen no longer shows; Retry, then delete again."""
    with engine.connect() as conn:
        row = _row(conn, hot_period_id)
    if row is None:
        raise HotPeriodError("not_found", 404)
    if row.schedule_state != "deleted":
        try:
            scheduler.delete(row.schedule_name)
        except ProviderError:
            with engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "UPDATE hot_periods SET enabled = false, schedule_state = 'not_in_place', "
                        "updated_by = :by, updated_at = now() WHERE id = :id"
                    ),
                    {"by": by.id, "id": hot_period_id},
                )
            logs.event("hot period schedule failed", level="warning", id=hot_period_id, by=by.id, code="scheduler_refused")
            raise HotPeriodError("scheduler_unavailable", 502) from None
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM hot_periods WHERE id = :id"), {"id": hot_period_id})
    logs.event("hot period deleted", id=hot_period_id, by=by.id)


# ---- Routes --------------------------------------------------------------------------------------


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


def _refusal(error: HotPeriodError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status)


def hot_periods_router(engine: sa.Engine, scheduler: Scheduler, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()

    @router.get("/api/hot-periods")
    def the_list(actor=require("manage_hot_periods")):
        return {"hot_periods": list_(engine, scheduler, clock(), actor)}

    @router.post("/api/hot-periods", status_code=201)
    async def make(request: Request, actor=require("manage_hot_periods")):
        try:
            return JSONResponse(add(engine, scheduler, await _json(request), actor, clock()), status_code=201)
        except HotPeriodError as error:
            logs.event("hot period refused", code=error.code, by=actor.id)
            return _refusal(error)

    @router.patch("/api/hot-periods/{hot_period_id}")
    async def change(hot_period_id: str, request: Request, actor=require("manage_hot_periods")):
        try:
            return edit(engine, scheduler, parse_uuid(hot_period_id), await _json(request), actor, clock())
        except HotPeriodError as error:
            logs.event("hot period refused", code=error.code, by=actor.id)
            return _refusal(error)

    @router.post("/api/hot-periods/{hot_period_id}/retry")
    def again(hot_period_id: str, actor=require("manage_hot_periods")):
        try:
            return retry(engine, scheduler, parse_uuid(hot_period_id), actor, clock())
        except HotPeriodError as error:
            return _refusal(error)

    @router.delete("/api/hot-periods/{hot_period_id}")
    def delete(hot_period_id: str, actor=require("manage_hot_periods")):
        try:
            remove(engine, scheduler, parse_uuid(hot_period_id), actor, clock())
        except HotPeriodError as error:
            return _refusal(error)
        return Response(status_code=204)

    return router
