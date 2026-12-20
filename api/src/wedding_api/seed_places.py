"""Seed step: pinned shared Places for the seed wedding's cities (Spec 6.1, #303).

The fake place search's own places for the three Ceremony cities (Bengaluru, Puducherry and Chennai, where
host-arranged travel begins), so their Google place IDs (`fake:<slug>`) match what picking them from the fake
search returns. Plus two by-hand Places so the screens have both pin sources and a waiting Unpinned queue:
a hand-pinned family home and a typed guest house with no pin yet. Dev and staging only. Ids are fixed
(UUIDv5): a second run adds nothing and a change made in the app survives a re-seed. Added by the seeded Admin
who holds Manage Setup. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .providers.fake_places import PLACES
from .seed_data import SEED_NAMESPACE, staff_id

SEED_CITIES = ("Bengaluru", "Puducherry", "Chennai")
FETCHED_AT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)  # fixed, in the past
KIND_BY_SLUG = {
    "maa": "airport", "blr": "airport",
    "chennai-central": "station", "chennai-egmore": "station", "puducherry-station": "station", "puducherry-bus-stand": "station",
    "ksr-bengaluru": "station", "yesvantpur": "station", "bengaluru-cantonment": "station",
    "chennai-marina-residency": "hotel", "puducherry-promenade-hotel": "hotel", "bengaluru-gulmohar-hotel": "hotel",
    "puducherry-ocean-hall": "venue", "bengaluru-lalbagh-hall": "venue",
}
# (key, name, address, city, kind, pin or None): invented, by hand.
BY_HAND = [
    ("testwani-family-home", "Testwani family home", None, "Bengaluru", "home", (12.9716, 77.5946)),
    ("seed-guest-house", "Seed Guest House", "Invented Street, Puducherry", "Puducherry", "hotel", None),
]


def place_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"place:{key}")


def places_step(conn: sa.Connection, ctx) -> None:
    by = staff_id("admin-2")
    for fake in PLACES:
        if fake.city not in SEED_CITIES:
            continue
        conn.execute(
            sa.text(
                "INSERT INTO places (id, name, address, city, kind, lat, lng, pin_source, google_place_id, pin_fetched_at, created_by)"
                " SELECT :id, :name, :address, :city, :kind, :lat, :lng, 'google', :g, :at, :by"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by) ON CONFLICT DO NOTHING"
            ),
            {
                "id": place_id(fake.slug), "name": fake.name, "address": fake.address, "city": fake.city,
                "kind": KIND_BY_SLUG.get(fake.slug, "other"), "lat": fake.lat, "lng": fake.lng,
                "g": f"fake:{fake.slug}", "at": FETCHED_AT, "by": by,
            },
        )
    for key, name, address, city, kind, pin in BY_HAND:
        conn.execute(
            sa.text(
                "INSERT INTO places (id, name, address, city, kind, lat, lng, pin_source, unpinned_reason, created_by)"
                " SELECT :id, :name, :address, :city, :kind, :lat, :lng, :source, :reason, :by"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by) ON CONFLICT DO NOTHING"
            ),
            {
                "id": place_id(key), "name": name, "address": address, "city": city, "kind": kind,
                "lat": pin[0] if pin else None, "lng": pin[1] if pin else None,
                "source": "hand" if pin else None, "reason": None if pin else "never_pinned", "by": by,
            },
        )
