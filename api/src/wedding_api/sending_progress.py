"""Sending progress (Spec 4.4, #218): how many Households in a reach have each Invitation status,
overall and per Proposer, and the Households behind each count. Counts and lists come from the same
join on `Dispatches.status_query`, so a count always equals the list it opens. Nothing here logs.

    GET /api/sending-progress                                    counts
    GET /api/sending-progress/households?status=&proposer_id=    the Households behind a count

Both need Manage Invitations and answer for that Permission's reach."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .access import Reach
from .dispatch import NO_PROPOSER, Dispatches
from .dispatch_access import STATUSES
from .route_policy import parse_uuid, require

NEEDS = "manage_invitations"
PAGE_MAX = 200


_PROPOSER_NAME = " LEFT JOIN users u ON u.id = h.proposer_id"


def _person(user_id, name) -> dict | None:
    return {"id": str(user_id), "name": name} if user_id else None


def _zero() -> dict:
    return {**{s: 0 for s in STATUSES}, "households": 0}


class SendingProgress:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._log = Dispatches(engine, clock)

    def counts(self, reach: Reach) -> dict:
        with self._engine.connect() as conn:
            source, _, params = self._log.households_by_status(conn, reach)
            rows = conn.execute(
                sa.text(
                    f"SELECT h.proposer_id, u.name AS proposer_name, st.status, count(*) AS n {source}{_PROPOSER_NAME}"
                    " GROUP BY h.proposer_id, u.name, st.status ORDER BY lower(u.name) NULLS LAST, h.proposer_id"
                ),
                params,
            ).all()
        total, proposers = _zero(), {}
        for r in rows:
            row = proposers.setdefault(r.proposer_id, {"proposer": _person(r.proposer_id, r.proposer_name), **_zero()})
            for counts in (total, row):
                counts[r.status] += r.n
                counts["households"] += r.n
        return {"total": total, "proposers": list(proposers.values())}

    def households(self, reach: Reach, status: str | None, proposer: str | None, limit: int, offset: int) -> dict:
        """`proposer` is a User id or `NO_PROPOSER`; None for either filter means any."""
        with self._engine.connect() as conn:
            source, clause, params = self._log.households_by_status(conn, reach, status=status, proposer=proposer)
            source += _PROPOSER_NAME
            total = conn.execute(sa.text(f"SELECT count(*) {source} WHERE {clause}"), params).scalar_one()
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, h.proposer_id, u.name AS proposer_name, st.status, st.mode"
                    f" {source} WHERE {clause} ORDER BY lower(h.name), h.id LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": limit, "offset": offset},
            ).all()
        return {
            "households": [
                {
                    "id": str(r.id), "name": r.name, "proposer": _person(r.proposer_id, r.proposer_name),
                    "invitation_status": {"status": r.status, "mode": r.mode},
                }
                for r in rows
            ],
            "total": total,
        }


def sending_progress_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    progress = SendingProgress(engine, clock)

    @router.get("/api/sending-progress")
    def counts(request: Request, actor=require(NEEDS)):
        return progress.counts(request.app.state.access.reach(actor, NEEDS))

    @router.get("/api/sending-progress/households")
    def households(
        request: Request, status: str | None = None, proposer_id: str | None = None,
        limit: int = 50, offset: int = 0, actor=require(NEEDS),
    ):
        errors = {}
        if status is not None and status not in STATUSES:
            errors["status"] = "invalid_invitation_status"
        if proposer_id not in (None, NO_PROPOSER) and parse_uuid(proposer_id) is None:
            errors["proposer_id"] = "invalid_proposer"
        if not (1 <= limit <= PAGE_MAX):
            errors["limit"] = "invalid_limit"
        if offset < 0:
            errors["offset"] = "invalid_offset"
        if errors:
            return JSONResponse({"error": "invalid_request", "fields": errors}, status_code=422)
        return progress.households(request.app.state.access.reach(actor, NEEDS), status, proposer_id, limit, offset)

    return router
