"""Seed step: invented per-person Invitation Quotas for the seed wedding (Spec 1.2, #137).

So the Settings screen has exceptions to show on a fresh seed: one Inviter with a big circle (40),
one with a tight one (16: 15 used), and the deactivated Inviter's (12, kept but never counted). Dev and staging
only: production never runs a seed. Set by the Super Admin found by Role; where there is none yet
(staging before `ensure-super-admin`), the step writes nothing. Only fills a blank, so a change made
in the app survives a re-seed. Never commits.
"""

from __future__ import annotations

import sqlalchemy as sa

from .seed_data import staff_id

EXAMPLES = {"super-admin": 100, "inviter-1": 40, "inviter-2": 16, "inviter-deactivated": 12}


def quotas_step(conn: sa.Connection, ctx) -> None:
    boss = conn.execute(sa.text("SELECT id FROM users WHERE role = 'super_admin' LIMIT 1")).scalar()
    if boss is None:
        return
    for key, quota in EXAMPLES.items():
        conn.execute(
            sa.text(
                "INSERT INTO person_quotas (user_id, quota, set_by) SELECT :u, :q, :boss"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :u) ON CONFLICT DO NOTHING"
            ),
            {"u": staff_id(key), "q": quota, "boss": boss},
        )
