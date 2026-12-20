"""Seed step: invented Ceremonies for the seed wedding (Spec 3.1, #181).

Both Ceremony Kinds, all Date to be announced at first (later tickets date some through a confirmed
Schedule Change). Dev and staging only: production never runs a seed, and gets just the two Kinds
from the migration. Ids are fixed (UUIDv5) so a second run adds nothing, and a rename made in the app
survives a re-seed. Added by the seeded Admin who holds Manage Setup. Never commits.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, staff_id

# (key, name, Kind)
CEREMONIES = [
    ("haldi", "Haldi", "marriage"),
    ("mehendi", "Mehendi & Sangeet", "marriage"),
    ("muhurtham", "Muhurtham", "marriage"),
    ("reception", "Reception", "reception_party"),
    ("beach-party", "Beach Party", "reception_party"),
]


def ceremony_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"ceremony:{key}")


def ceremonies_step(conn: sa.Connection, ctx) -> None:
    for key, name, kind in CEREMONIES:
        conn.execute(
            sa.text(
                "INSERT INTO ceremonies (id, name, kind, city, created_by)"
                " SELECT :id, :name, :kind, k.default_city, :by FROM ceremony_kinds k"
                " WHERE k.key = :kind AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": ceremony_id(key), "name": name, "kind": kind, "by": staff_id("admin-2")},
        )
