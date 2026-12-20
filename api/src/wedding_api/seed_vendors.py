"""Seed step: invented Vendors and Vehicle Types for the seed wedding (Spec 6.1, #306).

Vendors: a caterer, a cab agency, a decorator and an event organizer (business contacts are invented and use
the reserved `example.com` domain). Vehicle Types: Sedan (4), SUV (6) and Tempo Traveller (12, step-free and
wheelchair-ready), each with a usual price per trip that only holders of View Costs ever see. Dev and staging
only. Ids are fixed (UUIDv5): a second run adds nothing and a change made in the app survives a re-seed.
Added by the seeded Admin who holds Manage Setup. Never commits.
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa

from .seed_data import SEED_NAMESPACE, staff_id

# (key, name, kind, cities, all_cities, phone, email, note)
VENDORS = [
    ("tiffin-caterers", "Seed Kitchen Caterers", "caterer", ["Puducherry"], False, "+91 90000 00001", "orders@seed-kitchen.example.com", "Invented: South Indian and North Indian menus."),
    ("south-coast-cabs", "South Coast Cabs", "cab_agency", ["Chennai", "Puducherry"], False, "+91 90000 00002", "bookings@south-coast-cabs.example.com", "Invented: airport and station pickups."),
    ("garden-decor", "Garden Decor Studio", "decorator", ["Bengaluru"], False, None, "hello@garden-decor.example.com", "Invented."),
    ("anywhere-events", "Anywhere Event Organizers", "event_organizer", [], True, "+91 90000 00004", None, "Invented: works in every city."),
]
# (key, name, seats, usual price per trip, step_free, wheelchair_ready, cities, all_cities)
VEHICLE_TYPES = [
    ("sedan", "Sedan", 4, 2500, False, False, [], True),
    ("suv", "SUV", 6, 4000, False, False, [], True),
    ("tempo-traveller", "Tempo Traveller", 12, 7500, True, True, ["Chennai", "Puducherry", "Bengaluru"], False),
]


def vendor_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"vendor:{key}")


def vehicle_type_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"vehicle-type:{key}")


def vendors_step(conn: sa.Connection, ctx) -> None:
    by = staff_id("admin-2")
    for key, name, kind, cities, all_cities, phone, email, note in VENDORS:
        conn.execute(
            sa.text(
                "INSERT INTO vendors (id, name, kind, cities, all_cities, contact_phone, contact_email, note, created_by)"
                " SELECT :id, :name, :kind, :cities, :all_cities, :phone, :email, :note, :by"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by) ON CONFLICT DO NOTHING"
            ),
            {"id": vendor_id(key), "name": name, "kind": kind, "cities": cities, "all_cities": all_cities, "phone": phone, "email": email, "note": note, "by": by},
        )
    for key, name, seats, price, step_free, wheelchair, cities, all_cities in VEHICLE_TYPES:
        conn.execute(
            sa.text(
                "INSERT INTO vehicle_types (id, name, seats, usual_price_per_trip, step_free, wheelchair_ready, cities, all_cities, created_by)"
                " SELECT :id, :name, :seats, :price, :step_free, :wheelchair, :cities, :all_cities, :by"
                " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by) ON CONFLICT DO NOTHING"
            ),
            {"id": vehicle_type_id(key), "name": name, "seats": seats, "price": price, "step_free": step_free, "wheelchair": wheelchair, "cities": cities, "all_cities": all_cities, "by": by},
        )
