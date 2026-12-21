"""Seed step: example Permission grants for the seed wedding (Spec 1.1, #84).

Invented grants to seeded staff, so the People screen has something to show on a fresh seed:
three live (a Setup maintainer, a Travel & Stay approver, a Tech Deputy) and one granted then revoked
(so the history shows both), plus View Health Notes and Reach every Household for `coordinator-2`
(Spec 2.4: the seed holder of Health Notes). Ids are fixed (UUIDv5) so a second run adds nothing. The grantor is
the Super Admin found by Role; where there is none yet (staging before `ensure-super-admin`), the
step writes nothing. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, staff_id

# (key of the example, person, Permission, note, revoked?)
EXAMPLES = [
    ("setup", "admin-2", "manage_setup", "Seed example: maintains Places and Hotels", False),
    ("travel", "inviter-2", "approve_travel_stay", "Seed example: Bride's Side approver, wedding week", False),
    ("docs", "coordinator-2", "view_developer_docs", "Seed example: Tech Deputy", False),
    ("bulk", "inviter-3", "bulk_send", "Seed example: sent the save-the-dates", True),
    # Spec 2.4 (#150): a Coordinator trusted with Health Notes, for every accepted Household.
    ("health-view", "coordinator-2", "view_health_notes", "Seed example: looks after Guests at pickups", False),
    ("health-reach", "coordinator-2", "reach_every_household", "Seed example: with View Health Notes, for every Household", False),
]
LONG_AGO = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)  # fixed and in the past, so real grants always sort after it


def grants_step(conn: sa.Connection, ctx) -> None:
    boss = conn.execute(sa.text("SELECT id FROM users WHERE role = 'super_admin' LIMIT 1")).scalar()
    if boss is None:
        return
    for key, person, permission, note, revoked in EXAMPLES:
        conn.execute(
            sa.text(
                "INSERT INTO grants (id, user_id, permission, grantor_id, note, source, granted_at, revoked_at, revoked_by, revoke_note)"
                " SELECT :id, :user, :permission, :boss, :note, 'direct', :at, :revoked_at, :revoked_by, :revoke_note"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :user)"
                " ON CONFLICT DO NOTHING"
            ),
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"grant:{key}"), "user": staff_id(person), "permission": permission,
                "boss": boss, "note": note, "at": LONG_AGO,
                "revoked_at": LONG_AGO.replace(day=8) if revoked else None,
                "revoked_by": boss if revoked else None,
                "revoke_note": "Seed example: done" if revoked else None,
            },
        )
