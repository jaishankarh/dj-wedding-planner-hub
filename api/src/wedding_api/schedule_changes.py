"""Schedule Changes (Spec 3.1, #184): the only way a Ceremony's schedule (date, start time, venue,
city) changes. Any Admin or Manage Setup holder proposes; only the Super Admin confirms (ADR-019).

    propose(conn, ceremony_id, body, by, today)   a Proposed change (the Super Admin's supersedes a waiting one)
    changes(conn, viewer, status=, ceremony_id=)  the list: all for the Super Admin; for others every
                                                  Proposed one plus their own decided ones
    preview(conn, change_id)                      before, after, changed fields, proposer, reason, reach
    confirm(conn, change_id, reach_seen, by)      apply, record, run every reaction: one transaction
    history(conn, ceremony_id, viewer)            a Ceremony's confirmed changes (its schedule history)

Two extension points, each set once in code by a later spec:

- **Reach provider** `reach_provider(conn, ceremony_id) -> {"households": n, "no_invitations_sent_yet": bool}`:
  how many Households were already sent an Invitation to the Ceremony. The default says 0 with
  `no_invitations_sent_yet`; Spec 4.4 (#25) replaces it from the Invitation Dispatch log.
- **Confirmed-change reactions** `REACTIONS`: each `reaction(conn, change_id, ceremony_id, before, after)`
  runs inside the confirm transaction; one that raises rolls the whole confirm back. None here; Spec
  5.4 (#31) marks Households as needing a Ceremony Update, Epic 6 re-derives Required Nights, Legs
  and Transfers. Register with `register_reaction(fn)`.

    POST /api/ceremonies/{ceremony_id}/schedule-changes   propose (propose_schedule_change or manage_setup)
    GET  /api/schedule-changes                            the list (propose_schedule_change or manage_setup)
    GET  /api/schedule-changes/{change_id}/preview        the confirm screen (confirm_schedule_change)
    POST /api/schedule-changes/{change_id}/confirm        confirm (confirm_schedule_change)

Logs (one `logs.event` each) carry ids, codes and the reach count only: never reasons, notes, venues, cities or dates (ADR-021).
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from . import ceremonies, ceremony_hot_periods, logs, places
from .ceremonies import CITY_MAX, SCHEDULE_FIELDS, VENUE_MAX, CeremonyError
from .permissions import SUPER_ADMIN
from .route_policy import parse_uuid, require, require_any

logs.register_field("code", "enum")
logs.register_field("ceremony", "id")
logs.register_field("change", "id")
logs.register_field("reach", "count")


def _move_venue_place(conn: sa.Connection, from_id, into_id) -> None:
    """A merged Place's references follow it: Ceremonies, what Schedule Changes were proposed against, and
    waiting proposals' new venue Place."""
    ids = {"f": str(from_id), "i": str(into_id)}
    conn.execute(sa.text("UPDATE ceremonies SET venue_place_id = :i WHERE venue_place_id = :f"), ids)
    conn.execute(sa.text("UPDATE schedule_changes SET against_venue_place_id = :i WHERE against_venue_place_id = :f"), ids)
    conn.execute(
        sa.text("UPDATE schedule_changes SET changes = jsonb_set(changes, '{venue_place_id}', to_jsonb(CAST(:i AS text))) WHERE changes->>'venue_place_id' = :f"),
        ids,
    )


places.register_reference_mover(_move_venue_place)

IST = timedelta(hours=5, minutes=30)  # dates are local calendar dates in India; no other time zone
REASON_MAX = 300
STATUSES = ("proposed", "confirmed", "declined", "withdrawn", "superseded")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


# ---- Extension points ----------------------------------------------------------------------------


def no_invitations_yet(conn: sa.Connection, ceremony_id) -> dict:
    """The default reach until Spec 4.4's Invitation Dispatch log exists."""
    return {"households": 0, "no_invitations_sent_yet": True}


reach_provider: Callable[[sa.Connection, uuid.UUID], dict] = no_invitations_yet

Reaction = Callable[[sa.Connection, uuid.UUID, uuid.UUID, dict, dict], None]
REACTIONS: list[Reaction] = []


def set_reach_provider(provider: Callable[[sa.Connection, uuid.UUID], dict]) -> None:
    global reach_provider
    reach_provider = provider


def register_reaction(reaction: Reaction) -> None:
    REACTIONS.append(reaction)


def reach(conn: sa.Connection, ceremony_id) -> dict:
    return reach_provider(conn, ceremony_id)


# ---- Validation ----------------------------------------------------------------------------------


def confirmed_after_sql(ceremony_column: str, moment_column: str) -> str:
    """A SQL condition: a Schedule Change of the Ceremony in `ceremony_column` was confirmed after `moment_column`
    (so another module can flag what predates a change without querying the Schedule Change tables itself)."""
    return (
        f"EXISTS (SELECT 1 FROM schedule_changes s WHERE s.ceremony_id = {ceremony_column}"
        f" AND s.status = 'confirmed' AND s.decided_at > {moment_column})"
    )


def india_today(now: datetime) -> date:
    """Today's calendar date in India for a UTC (or naive UTC) instant."""
    if now.tzinfo is not None:
        now = now.astimezone(UTC).replace(tzinfo=None)
    return (now + IST).date()


def _date(value, today: date) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise CeremonyError("invalid_date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise CeremonyError("invalid_date") from None
    if len(value) != 10:
        raise CeremonyError("invalid_date")
    if parsed < today:
        raise CeremonyError("date_in_past")
    return parsed.isoformat()


def _start_time(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not TIME.match(value):
        raise CeremonyError("invalid_time")
    return value


def _venue(value) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= VENUE_MAX:
        raise CeremonyError("invalid_venue")
    return value.strip()


def _city(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= CITY_MAX:
        raise CeremonyError("invalid_city")
    return value.strip()


VENUE_PLACE_KINDS = ("venue", "hotel")  # weddings are held at hotels too


def _venue_place(conn: sa.Connection, value) -> str | None:
    """A venue Place: null clears it; otherwise a live `shared` Place of kind venue or hotel (never merged, never a Household's)."""
    if value is None:
        return None
    try:
        place_id = uuid.UUID(value) if isinstance(value, str) else None
    except ValueError:
        place_id = None
    place = places.get(conn, place_id) if place_id is not None else None
    if place is None:
        raise CeremonyError("unknown_venue_place", 422)
    if place["merged_into"] is not None:
        raise CeremonyError("venue_place_merged", 422)
    if place["scope"] != "shared":
        raise CeremonyError("venue_place_not_shared", 422)
    if place["kind"] not in VENUE_PLACE_KINDS:
        raise CeremonyError("venue_place_wrong_kind", 422)
    return str(place_id)


def _reason(value, required: bool) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise CeremonyError("reason_required")
        return None
    if not isinstance(value, str) or len(value.strip()) > REASON_MAX:
        raise CeremonyError("invalid_reason")
    return value.strip()


def _proposed_fields(conn: sa.Connection, body: dict, today: date) -> dict:
    """The named schedule fields, validated: each a new value or None (cleared)."""
    checks = {
        "date": lambda v: _date(v, today), "start_time": _start_time, "venue": _venue, "city": _city,
        "venue_place_id": lambda v: _venue_place(conn, v),
    }
    return {field: checks[field](body[field]) for field in SCHEDULE_FIELDS if field in body}


def applied(schedule: dict, fields: dict) -> dict:
    return {**schedule, **fields}


def changed_fields(before: dict, after: dict) -> list[str]:
    return [f for f in SCHEDULE_FIELDS if before[f] != after[f]]


# ---- Reads ---------------------------------------------------------------------------------------

_SELECT = (
    "SELECT s.*, c.name AS ceremony_name, p.name AS proposer_name, d.name AS decider_name"
    " FROM schedule_changes s JOIN ceremonies c ON c.id = s.ceremony_id JOIN users p ON p.id = s.proposed_by"
    " LEFT JOIN users d ON d.id = s.decided_by"
)


def _against(row) -> dict:
    return {
        "date": row.against_date.isoformat() if row.against_date is not None else None,
        "start_time": row.against_start_time.strftime("%H:%M") if row.against_start_time is not None else None,
        "venue": row.against_venue,
        "venue_place_id": str(row.against_venue_place_id) if row.against_venue_place_id is not None else None,
        "city": row.against_city,
    }


def _may_see_words(row, viewer) -> bool:
    """Reasons and decision notes are the proposer's and the Super Admin's only."""
    return viewer.role == SUPER_ADMIN or row.proposed_by == viewer.id


def _place_view(conn: sa.Connection, place_id) -> dict | None:
    """What the Super Admin sees of a venue Place with a change: name, city and pin (staff only)."""
    place = places.get(conn, uuid.UUID(place_id)) if place_id else None
    if place is None:
        return None
    return {k: place[k] for k in ("id", "name", "city", "lat", "lng", "pin_source")}


def _shape(row, viewer, conn: sa.Connection) -> dict:
    before = _against(row)
    after = applied(before, row.changes)
    words = _may_see_words(row, viewer)
    return {
        "id": str(row.id),
        "ceremony": {"id": str(row.ceremony_id), "name": row.ceremony_name},
        "status": row.status,
        "before": before,
        "after": after,
        "changed": changed_fields(before, after),
        "before_venue_place": _place_view(conn, before["venue_place_id"]),
        "after_venue_place": _place_view(conn, after["venue_place_id"]),
        "proposed_by": {"id": str(row.proposed_by), "name": row.proposer_name},
        "proposed_at": row.proposed_at.isoformat(),
        "reason": row.reason if words else None,
        "mine": row.proposed_by == viewer.id,
        "decided_by": row.decider_name,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "decision_note": row.decision_note if words else None,
        "reach_seen": row.reach_seen,
    }


def _one(conn: sa.Connection, change_id, lock: bool = False):
    if change_id is None:
        return None
    sql = _SELECT + " WHERE s.id = :id" + (" FOR UPDATE OF s" if lock else "")
    return conn.execute(sa.text(sql), {"id": change_id}).one_or_none()


def changes(conn: sa.Connection, viewer, *, status: str | None = None, ceremony_id=None) -> list[dict]:
    """Proposed ones oldest first (the queue), then decided ones newest first."""
    rows = conn.execute(
        sa.text(
            _SELECT + " WHERE (CAST(:status AS text) IS NULL OR s.status = :status)"
            " AND (CAST(:ceremony AS uuid) IS NULL OR s.ceremony_id = :ceremony)"
            " AND (:all OR s.status = 'proposed' OR s.proposed_by = :viewer)"
            " ORDER BY (s.status = 'proposed') DESC,"
            " CASE WHEN s.status = 'proposed' THEN s.proposed_at END ASC, s.decided_at DESC, s.id"
        ),
        {"status": status, "ceremony": ceremony_id, "all": viewer.role == SUPER_ADMIN, "viewer": viewer.id},
    ).all()
    return [_shape(r, viewer, conn) for r in rows]


def history(conn: sa.Connection, ceremony_id, viewer) -> list[dict]:
    """The Ceremony's confirmed Schedule Changes, newest first."""
    rows = conn.execute(
        sa.text(_SELECT + " WHERE s.ceremony_id = :id AND s.status = 'confirmed' ORDER BY s.decided_at DESC, s.id"),
        {"id": ceremony_id},
    ).all()
    out = []
    for row in rows:
        before = _against(row)
        after = applied(before, row.changes)
        out.append(
            {
                "id": str(row.id),
                "before": before,
                "after": after,
                "changed": changed_fields(before, after),
                "proposed_by": row.proposer_name,
                "proposed_at": row.proposed_at.isoformat(),
                "confirmed_by": row.decider_name,
                "confirmed_at": row.decided_at.isoformat(),
                "reason": row.reason if _may_see_words(row, viewer) else None,
            }
        )
    return out


def preview(conn: sa.Connection, change_id, viewer) -> dict:
    row = _one(conn, change_id)
    if row is None:
        raise CeremonyError("not_found", 404)
    shaped = _shape(row, viewer, conn)
    current = _current(conn, row.ceremony_id)
    seen = reach(conn, row.ceremony_id)
    return {
        **shaped,
        "before": current or shaped["before"],
        "before_venue_place": _place_view(conn, (current or shaped["before"])["venue_place_id"]),
        "stale": current is not None and current != shaped["before"],
        "reach": seen["households"],
        "no_invitations_sent_yet": seen["no_invitations_sent_yet"],
    }


def _current(conn: sa.Connection, ceremony_id) -> dict | None:
    row = ceremonies._row(conn, ceremony_id)
    return ceremonies.schedule_of(row) if row is not None else None


# ---- Writes --------------------------------------------------------------------------------------


def propose(conn: sa.Connection, ceremony_id, body, by, now: datetime) -> dict:
    if not isinstance(body, dict) or any(k not in (*SCHEDULE_FIELDS, "reason") for k in body):
        raise CeremonyError("invalid_request")
    current = ceremonies.locked_schedule(conn, ceremony_id)
    if current is None:
        raise CeremonyError("not_found", 404)
    boss = by.role == SUPER_ADMIN
    fields = _proposed_fields(conn, body, india_today(now))
    reason = _reason(body.get("reason"), required=not boss)
    after = applied(current, fields)
    if after["start_time"] is not None and after["date"] is None:
        raise CeremonyError("time_without_date")
    if not changed_fields(current, after):
        raise CeremonyError("nothing_changes")
    waiting = conn.execute(
        sa.text("SELECT id FROM schedule_changes WHERE ceremony_id = :c AND status = 'proposed' FOR UPDATE"), {"c": ceremony_id}
    ).scalar()
    if waiting is not None:
        if not boss:
            raise ChangeAlreadyProposed(waiting)
        conn.execute(
            sa.text("UPDATE schedule_changes SET status = 'superseded', decided_by = :by, decided_at = :now WHERE id = :id"),
            {"by": by.id, "now": now, "id": waiting},
        )
        logs.event("schedule change superseded", change=waiting, by=by.id)
    only_changed = {f: after[f] for f in changed_fields(current, after)}
    new_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO schedule_changes (id, ceremony_id, proposed_by, proposed_at, reason, against_date, against_start_time,"
            " against_venue, against_venue_place_id, against_city, changes) VALUES (:id, :c, :by, :now, :reason, CAST(:d AS date),"
            " CAST(:t AS time), :v, CAST(:vp AS uuid), :city, CAST(:changes AS jsonb))"
        ),
        {
            "id": new_id, "c": ceremony_id, "by": by.id, "now": now, "reason": reason, "d": current["date"],
            "t": current["start_time"], "v": current["venue"], "vp": current["venue_place_id"], "city": current["city"], "changes": json.dumps(only_changed),
        },
    )
    return _shape(_one(conn, new_id), by, conn)


class ChangeAlreadyProposed(CeremonyError):
    def __init__(self, change_id):
        super().__init__("change_already_proposed", 409)
        self.change_id = change_id


class ReachChanged(CeremonyError):
    def __init__(self, households: int):
        super().__init__("reach_changed", 409)
        self.households = households


def confirm(conn: sa.Connection, change_id, reach_seen, by, now: datetime) -> dict:
    """Apply the schedule, mark it Confirmed with the reach seen, and run every reaction, in the caller's
    transaction. Any refusal or a failing reaction leaves nothing changed (the caller rolls back)."""
    if isinstance(reach_seen, bool) or not isinstance(reach_seen, int) or reach_seen < 0:
        raise CeremonyError("invalid_request")
    row = _one(conn, change_id, lock=True)
    if row is None:
        raise CeremonyError("not_found", 404)
    if row.status != "proposed":
        raise CeremonyError("not_proposed", 409)
    current = ceremonies.locked_schedule(conn, row.ceremony_id)
    against = _against(row)
    if current != against:
        raise CeremonyError("schedule_moved_since_proposal", 409)
    households = reach(conn, row.ceremony_id)["households"]
    if households != reach_seen:
        raise ReachChanged(households)
    after = applied(against, row.changes)
    _venue_place(conn, after["venue_place_id"]) if "venue_place_id" in row.changes else None  # merged or gone since
    ceremonies.apply_schedule(conn, row.ceremony_id, after)
    conn.execute(
        sa.text("UPDATE schedule_changes SET status = 'confirmed', decided_by = :by, decided_at = :now, reach_seen = :r WHERE id = :id"),
        {"by": by.id, "now": now, "r": households, "id": row.id},
    )
    for reaction in list(REACTIONS):
        reaction(conn, row.id, row.ceremony_id, against, after)
    return _shape(_one(conn, row.id), by, conn)


# ---- Routes --------------------------------------------------------------------------------------


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


def _refusal(error: CeremonyError) -> JSONResponse:
    body: dict = {"error": error.code}
    if isinstance(error, ChangeAlreadyProposed):
        body["change_id"] = str(error.change_id)
    if isinstance(error, ReachChanged):
        body["reach"] = error.households
    return JSONResponse(body, status_code=error.status)


def schedule_changes_router(engine: sa.Engine, clock: Callable[[], datetime], scheduler=None) -> APIRouter:
    router = APIRouter()
    may_propose = ("propose_schedule_change", "manage_setup")

    @router.post("/api/ceremonies/{ceremony_id}/schedule-changes", status_code=201)
    async def make(ceremony_id: str, request: Request, actor=require_any(*may_propose)):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                made = propose(conn, parse_uuid(ceremony_id), body, actor, clock())
        except CeremonyError as error:
            logs.event("schedule change refused", code=error.code, by=actor.id)
            return _refusal(error)
        logs.event("schedule change proposed", change=made["id"], ceremony=made["ceremony"]["id"], by=actor.id)
        return JSONResponse(made, status_code=201)

    @router.get("/api/schedule-changes")
    def the_list(status: str | None = None, ceremony: str | None = None, actor=require_any(*may_propose)):
        ceremony_id = parse_uuid(ceremony) if ceremony else None
        if (status is not None and status not in STATUSES) or (ceremony and ceremony_id is None):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"changes": changes(conn, actor, status=status, ceremony_id=ceremony_id)}

    @router.get("/api/schedule-changes/{change_id}/preview")
    def the_preview(change_id: str, actor=require("confirm_schedule_change")):
        try:
            with engine.connect() as conn:
                return preview(conn, parse_uuid(change_id), actor)
        except CeremonyError as error:
            return _refusal(error)

    @router.post("/api/schedule-changes/{change_id}/confirm")
    async def the_confirm(change_id: str, request: Request, actor=require("confirm_schedule_change")):
        body = await _json(request)
        seen = body.get("reach_seen") if isinstance(body, dict) else None
        try:
            with engine.begin() as conn:
                done = confirm(conn, parse_uuid(change_id), seen, actor, clock())
        except CeremonyError as error:
            logs.event("schedule change refused", code=error.code, by=actor.id)
            return _refusal(error)
        except Exception as error:  # a reaction failed: the transaction rolled back, nothing changed
            # The exception's type only: its message could carry what a reaction was working on (ADR-021).
            logs.event("schedule change reaction failed", level="error", exc=error, change=parse_uuid(change_id), by=actor.id)
            return JSONResponse({"error": "reaction_failed"}, status_code=500)
        if scheduler is not None:  # after the commit: the scheduler can't join the transaction (#193)
            try:
                ceremony_hot_periods.sync(engine, scheduler, parse_uuid(done["ceremony"]["id"]), actor, clock())
            except Exception as error:  # the Schedule Change stands; the Hot Period can be fixed with Retry
                logs.event("ceremony hot period sync failed", level="error", exc=error, ceremony=done["ceremony"]["id"], by=actor.id)
        logs.event("schedule change confirmed", change=done["id"], ceremony=done["ceremony"]["id"], reach=done["reach_seen"], by=actor.id)
        return done

    return router
