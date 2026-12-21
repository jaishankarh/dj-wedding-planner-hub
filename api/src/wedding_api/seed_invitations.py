"""Seed step: Household Invitations for the seed wedding (Spec 3.3, #169).

Every Seed Cast Household is invited to the Reception; every other one (the Known Seed Guest's
first) to the Muhurtham. Made by the seeded Admin `admin-1` in the app, each with its
`invitation_added` Household history entry. Ids and times are fixed (UUIDv5, a fixed past instant),
so a second run adds nothing (`ON CONFLICT DO NOTHING`) and an Invitation ended in the app stays
ended. Dev and staging only. Writes the tables directly, like every seed step; the app's writes go
through `invitations.py`. Never commits.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_ceremonies import ceremony_id
from .seed_data import SEED_NAMESPACE, build_cast, staff_id

INVITED_AT = datetime(2026, 6, 20, 9, 0, tzinfo=UTC)  # after the Households were seeded, before any real change
BY = "admin-1"


def seed_invitations(cast) -> list[tuple[str, uuid.UUID, str]]:
    """(Household key, Household id, Ceremony key) of every seeded Household Invitation."""
    out = []
    for i, household in enumerate(cast.households):
        out.append((household.key, household.id, "reception"))
        if i % 2 == 0:
            out.append((household.key, household.id, "muhurtham"))
    return out


def invitations_step(conn: sa.Connection, ctx) -> None:
    by = staff_id(BY)
    if conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id"), {"id": by}).first() is None:
        return
    names = dict(conn.execute(sa.text("SELECT id, name FROM ceremonies")).all())
    rows, history = [], []
    for key, household_id, ceremony in seed_invitations(build_cast(ctx.size, ctx.mailbox)):
        cid = ceremony_id(ceremony)
        if cid not in names:
            continue
        rows.append({"id": uuid.uuid5(SEED_NAMESPACE, f"invitation:{key}:{ceremony}"), "h": household_id, "c": cid, "by": by, "at": INVITED_AT})
        changes = {"ceremony_id": str(cid), "ceremony": names[cid], "invited_how": "app"}
        history.append(
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"history:{key}:invited:{ceremony}"), "h": household_id, "by": by, "at": INVITED_AT,
                "changes": json.dumps({k: {"old": None, "new": v} for k, v in changes.items()}),
            }
        )
    if not rows:
        return
    conn.execute(
        sa.text(
            "INSERT INTO household_invitations (id, household_id, ceremony_id, how, created_by, created_at)"
            " SELECT :id, :h, :c, 'app', :by, :at WHERE EXISTS (SELECT 1 FROM households WHERE id = :h)"
            " ON CONFLICT DO NOTHING"
        ),
        rows,
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, actor_id, how, action, changes, at)"
            " SELECT :id, :h, :by, 'app', 'invitation_added', CAST(:changes AS jsonb), :at"
            " WHERE EXISTS (SELECT 1 FROM households WHERE id = :h) ON CONFLICT DO NOTHING"
        ),
        history,
    )
