"""Seed step: a few Headcount Items on the seed Ceremonies (Spec 6c.1, #300), and the Vendors serving them
(#325).

Ids are fixed (UUIDv5), so a second run adds nothing and an Item renamed or removed in the app stays
so. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_ceremonies import ceremony_id
from .seed_data import SEED_NAMESPACE, staff_id
from .seed_vendors import vendor_id

# (key, Ceremony key, name, Kind, Vendor key)
ITEMS = [
    ("muhurtham-lunch", "muhurtham", "Muhurtham lunch", "meals", "tiffin-caterers"),
    ("reception-dinner", "reception", "Reception dinner", "meals", "tiffin-caterers"),
    ("reception-chairs", "reception", "Chairs", "seats", "garden-decor"),
    ("reception-gifts", "reception", "Return gifts", "return_gifts", None),
]
MADE_AT = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def item_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"headcount-item:{key}")


def headcount_items_step(conn: sa.Connection, ctx) -> None:
    for key, ceremony in sorted({(vendor, ceremony) for _, ceremony, _, _, vendor in ITEMS if vendor}):
        conn.execute(
            sa.text(
                "INSERT INTO vendor_ceremonies (vendor_id, ceremony_id, added_by)"
                " SELECT :vendor, :ceremony, :by WHERE EXISTS (SELECT 1 FROM vendors WHERE id = :vendor)"
                " AND EXISTS (SELECT 1 FROM users WHERE id = :by) ON CONFLICT DO NOTHING"
            ),
            {"vendor": vendor_id(key), "ceremony": ceremony_id(ceremony), "by": staff_id("admin-2")},
        )
    for index, (key, ceremony, name, kind, vendor) in enumerate(ITEMS):
        conn.execute(
            sa.text(
                "INSERT INTO headcount_items (id, ceremony_id, kind, name, vendor_id, created_by, created_at)"
                " SELECT :id, :ceremony, :kind, :name, v.vendor_id, :by, :at FROM (SELECT 1) one"
                " LEFT JOIN vendor_ceremonies v ON v.vendor_id = :vendor AND v.ceremony_id = :ceremony"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {
                "id": item_id(key), "ceremony": ceremony_id(ceremony), "kind": kind, "name": name,
                "vendor": vendor_id(vendor) if vendor else None, "by": staff_id("admin-1"),
                "at": MADE_AT.replace(minute=index),
            },
        )
