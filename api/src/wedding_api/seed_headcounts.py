"""Seed step: a few Headcount Items on the seed Ceremonies (Spec 6c.1, #300).

Ids are fixed (UUIDv5), so a second run adds nothing and an Item renamed or removed in the app stays
so. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_ceremonies import ceremony_id
from .seed_data import SEED_NAMESPACE, staff_id

# (key, Ceremony key, name, Kind)
ITEMS = [
    ("muhurtham-lunch", "muhurtham", "Muhurtham lunch", "meals"),
    ("reception-dinner", "reception", "Reception dinner", "meals"),
    ("reception-chairs", "reception", "Chairs", "seats"),
    ("reception-gifts", "reception", "Return gifts", "return_gifts"),
]
MADE_AT = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def item_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"headcount-item:{key}")


def headcount_items_step(conn: sa.Connection, ctx) -> None:
    for index, (key, ceremony, name, kind) in enumerate(ITEMS):
        conn.execute(
            sa.text(
                "INSERT INTO headcount_items (id, ceremony_id, kind, name, created_by, created_at)"
                " SELECT :id, :ceremony, :kind, :name, :by, :at"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {
                "id": item_id(key), "ceremony": ceremony_id(ceremony), "kind": kind, "name": name,
                "by": staff_id("admin-1"), "at": MADE_AT.replace(minute=index),
            },
        )
