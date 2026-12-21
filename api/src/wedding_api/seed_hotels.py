"""Seed step: Hotels in Puducherry with Room Types and a Room Block (Spec 6.1, #305).

Two Hotels on seeded Places (`seed_places.py`): the Promenade Heritage Hotel (ID required at check-in) with three
Room Types, prices, and a block for the wedding nights, and the Seed Guest House (an Unpinned Place) with
one Room Type and no block yet. Dev and staging only. Ids are fixed (UUIDv5): a second run adds nothing and
a change made in the app survives a re-seed. Never commits.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, staff_id
from .seed_places import place_id

# (key, place key, ID required, check-in, check-out, note)
HOTELS = [
    ("promenade", "puducherry-promenade-hotel", True, "14:00", "11:00", "Front desk keeps the wedding block under the family name."),
    ("guest-house", "seed-guest-house", False, None, None, None),
]
# (key, hotel key, name, sleeps, max occupancy, usual price, extra-bed price, features)
ROOM_TYPES = [
    ("deluxe-double", "promenade", "Deluxe Double", 2, 3, 6500, 1200, ["ac", "western_toilet", "extra_bed_allowed"]),
    ("garden-suite", "promenade", "Garden Suite", 4, 5, 11000, 1500, ["ac", "western_toilet", "extra_bed_allowed", "ground_floor_or_lift", "accessible_bathroom"]),
    ("standard-twin", "promenade", "Standard Twin", 2, 2, 4200, None, ["western_toilet", "ground_floor_or_lift"]),
    ("gh-standard", "guest-house", "Standard", 2, 3, 2800, 800, ["ac", "extra_bed_allowed"]),
]
# (room type key, first night, last night, rooms held, release date): the wedding is on 13 Feb 2027.
BLOCKS = [
    ("deluxe-double", "2027-02-11", "2027-02-14", 12, "2027-01-20"),
    ("garden-suite", "2027-02-12", "2027-02-14", 3, "2027-01-20"),
]


def hotel_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"hotel:{key}")


def room_type_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"room-type:{key}")


def hotels_step(conn: sa.Connection, ctx) -> None:
    by = staff_id("admin-2")
    for key, place, id_required, check_in, check_out, note in HOTELS:
        conn.execute(
            sa.text(
                "INSERT INTO hotels (id, place_id, id_required_at_check_in, check_in_time, check_out_time, note, created_by)"
                " SELECT :id, :place, :idr, CAST(:ci AS time), CAST(:co AS time), :note, :by"
                " WHERE EXISTS (SELECT 1 FROM places WHERE id = :place) AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
                " ON CONFLICT DO NOTHING"
            ),
            {"id": hotel_id(key), "place": place_id(place), "idr": id_required, "ci": check_in, "co": check_out, "note": note, "by": by},
        )
    for key, hotel, name, sleeps, maximum, usual, extra, features in ROOM_TYPES:
        conn.execute(
            sa.text(
                "INSERT INTO room_types (id, hotel_id, name, sleeps, max_occupancy, usual_price_per_night, extra_bed_price, features)"
                " SELECT :id, :hotel, :name, :sleeps, :max, :usual, :extra, :features"
                " WHERE EXISTS (SELECT 1 FROM hotels WHERE id = :hotel) ON CONFLICT DO NOTHING"
            ),
            {"id": room_type_id(key), "hotel": hotel_id(hotel), "name": name, "sleeps": sleeps, "max": maximum, "usual": usual, "extra": extra, "features": features},
        )
    for room, first, last, held, release in BLOCKS:
        conn.execute(
            sa.text(
                "INSERT INTO room_block_nights (room_type_id, night, rooms_held, release_date)"
                " SELECT :r, CAST(n AS date), :held, CAST(:release AS date)"
                " FROM generate_series(CAST(:first AS date), CAST(:last AS date), interval '1 day') AS n"
                " WHERE EXISTS (SELECT 1 FROM room_types WHERE id = :r) ON CONFLICT DO NOTHING"
            ),
            {"r": room_type_id(room), "held": held, "release": release, "first": first, "last": last},
        )
