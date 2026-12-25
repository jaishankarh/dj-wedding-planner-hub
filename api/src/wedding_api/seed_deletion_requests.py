"""Seed step: one open Deletion Request (Spec 4.1, #212), asked on the Household Link of an
invented Household (household-006). Fixed id and time, so a second run adds nothing, and a request
closed or cancelled in the app stays that way. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, build_cast

ASKED_AT = datetime(2026, 12, 22, 6, 30, tzinfo=UTC)
ASKING = 5  # index in the cast
REQUEST_ID = uuid.uuid5(SEED_NAMESPACE, "deletion-request:household-006")


def deletion_requests_step(conn: sa.Connection, ctx) -> None:
    household = build_cast(ctx.size, ctx.mailbox).households[ASKING]
    conn.execute(
        sa.text(
            "INSERT INTO deletion_requests (id, household_id, via, requested_at)"
            " VALUES (:id, :h, 'household_link', :at) ON CONFLICT (id) DO NOTHING"
        ),
        {"id": REQUEST_ID, "h": household.id, "at": ASKED_AT},
    )
