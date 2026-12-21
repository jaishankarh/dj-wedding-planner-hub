"""Seed step: an Own Household and an Admin-added Circle entry (Spec 2.2, #131, story 61).

`inviter-3` has an Own Household (a family accepted under `admin-1`: say, a cousin an Admin proposed) and a
Household an Admin added (one accepted under `admin-2`), so My Circle shows both reasons and the Inviter's
Circle panel has something to remove or mark. Added by `admin-1`, with the planning history rows. Neither
changes anyone's Quota (usage counts the Proposer only). Ids are fixed (UUIDv5) and every insert is
`ON CONFLICT DO NOTHING`, so a second run adds nothing and a change made in the app survives a re-seed. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, build_cast, household_proposers, staff_id

INVITER = "inviter-3"
ADDED_BY = "admin-1"
AT = datetime(2026, 6, 2, 9, 0, tzinfo=UTC)  # after the households are accepted, before any real change
# (kind, accepted under)
ENTRIES = (("own", "admin-1"), ("added", "admin-2"))


def circles_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    proposers = household_proposers(cast)
    for kind, under in ENTRIES:
        household = next((h for h in cast.households if proposers[h.key] == under), None)
        if household is None:
            continue
        entry_id = uuid.uuid5(SEED_NAMESPACE, f"circle-entry:{INVITER}:{kind}")
        conn.execute(
            sa.text(
                "INSERT INTO circle_entries (id, inviter_id, household_id, kind, added_by, added_at)"
                " SELECT :id, :inviter, :h, :kind, :by, :at WHERE EXISTS (SELECT 1 FROM users WHERE id = :inviter)"
                " AND EXISTS (SELECT 1 FROM users WHERE id = :by) AND EXISTS (SELECT 1 FROM households WHERE id = :h)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": entry_id, "inviter": staff_id(INVITER), "h": household.id, "kind": kind, "by": staff_id(ADDED_BY), "at": AT},
        )
        conn.execute(
            sa.text(
                "INSERT INTO planning_history (id, household_id, event, actor_id, proposers, at)"
                " SELECT :id, :h, :event, :by, ARRAY[CAST(:inviter AS uuid)], :at"
                " WHERE EXISTS (SELECT 1 FROM circle_entries WHERE id = :entry) ON CONFLICT DO NOTHING"
            ),
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"circle-history:{INVITER}:{kind}"), "h": household.id, "entry": entry_id,
                "event": "own_household_marked" if kind == "own" else "circle_added",
                "by": staff_id(ADDED_BY), "inviter": staff_id(INVITER), "at": AT,
            },
        )
