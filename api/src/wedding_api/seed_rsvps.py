"""Seed step: attendance, stay, travel and transfer answers for the seed wedding (Spec 4.3, #196, #200-#202).

A mix for the screens and tests: a Household that has answered everything, one partly answered, one
with a mix of Attending and Not attending, and a single Guest; every other Household (the Known Seed
Guest's among them) has not answered. All as heard by the seeded Admin `admin-1` by phone or in
person, so no Magic Link is needed. In the mixed Household one Guest asks for a stay (with its
Requested Assistance Request) and one arranges their own; the first also arranges the way to the
first city and asks for the journey on to the reception's (another Requested), and asks for a ride
from a made-up station at the reception (another) but not one back. Each answer has its Household history entry. Ids and times are
fixed, so a second run adds nothing (`ON CONFLICT DO NOTHING`) and an answer changed in the app
stays changed. Writes the tables directly, like every seed step; the app's writes go through
`rsvp.py`. Never commits.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime

import sqlalchemy as sa

from . import ceremonies
from .invitations import invited_in_household
from .seed_ceremonies import ceremony_id as seeded_ceremony
from .seed_data import SEED_NAMESPACE, build_cast, staff_id
from .travel_legs import Leg

ANSWERED_AT = datetime(2026, 12, 19, 5, 0, tzinfo=UTC)
BY = "admin-1"

# (index in the cast, how it was heard, the answer of a Guest at this place in the Household, or None)
PLAN = (
    (10, "phone", lambda place: "attending"),  # everyone, every Ceremony
    (9, "phone", lambda place: "attending" if place == 0 else None),  # only one of them so far
    (12, "in_person", lambda place: "not_attending" if place == 1 else "attending"),
    (4, "in_person", lambda place: "not_attending"),
)


# (place in the 13th Household, arrival, departure, Stay Need), as heard in person
STAYS = ((0, date(2027, 2, 13), date(2027, 2, 16), "host_arranged"), (2, date(2027, 2, 14), date(2027, 2, 16), "self_arranged"))


# (direction, from, to, Travel Need) of the first Guest of the 13th Household; None is their home city.
# The cities are the Ceremony Kinds' seeded ones.
LEGS = (("outbound", None, "Bengaluru", "self_arranged"), ("between", "Bengaluru", "Puducherry", "host_arranged"))


# (kind, need, place, city, time) of the first Guest of the 13th Household, for the Reception
RIDES = (
    ("arrival", "needed", "Fakepur Junction, main gate", "Puducherry", "07:30"),
    ("departure", "not_needed", None, None, None),
)


def rsvps_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    by = conn.execute(sa.text("SELECT id FROM users WHERE id = :id"), {"id": staff_id(BY)}).scalar()
    if by is None:
        return
    names = {uuid.UUID(c["id"]): c["name"] for c in ceremonies.ceremonies(conn)}
    for index, how, answer_of in PLAN:
        household = cast.households[index]
        invited = invited_in_household(conn, household.id)
        for place, guest in enumerate(household.guests):
            answer = answer_of(place)
            if answer is None:
                continue
            for ceremony_id in invited.get(guest.id, []):
                _seed_answer(conn, household.id, guest, ceremony_id, names[ceremony_id], answer, by, how)
    for place, arrival, departure, need in STAYS:
        household = cast.households[12]
        _seed_stay(conn, household.id, household.guests[place], arrival, departure, need, by)
    for direction, origin, destination, need in LEGS:
        leg = Leg(direction, origin or household.city, destination)
        _seed_leg(conn, household.id, household.guests[0], leg, need, by)
    for ride in RIDES:
        household = cast.households[12]
        reception = seeded_ceremony("reception")
        _seed_ride(conn, household.id, household.guests[0], reception, names[reception], ride, by)


def _seed_ride(conn, household_id, guest, ceremony, ceremony_name: str, ride: tuple, by) -> None:
    kind, need, place, city, at_time = ride
    who = {"g": guest.id, "by": by, "at": ANSWERED_AT}
    written = conn.execute(
        sa.text(
            "INSERT INTO transfer_needs (guest_id, ceremony_id, kind, need, place, city, pickup_time, actor_kind, user_id,"
            " how, on_behalf, at) VALUES (:g, :c, :kind, :need, :place, :city, :time, 'staff', :by, 'in_person', true, :at)"
            " ON CONFLICT DO NOTHING RETURNING guest_id"
        ),
        {**who, "c": ceremony, "kind": kind, "need": need, "place": place, "city": city, "time": at_time},
    ).first()
    if written is None:
        return
    source = f"{ceremony}:{kind}"
    if need == "needed":
        conn.execute(
            sa.text(
                "INSERT INTO assistance_requests (id, kind, guest_id, source, state, actor_kind, user_id, how, requested_at, updated_at)"
                " VALUES (:id, 'transfer', :g, :source, 'requested', 'staff', :by, 'in_person', :at, :at) ON CONFLICT DO NOTHING"
            ),
            {**who, "source": source, "id": uuid.uuid5(SEED_NAMESPACE, f"assistance:transfer:{guest.id}:{source}")},
        )
    changes = {
        "guest": {"old": None, "new": guest.name}, "ceremony": {"old": None, "new": ceremony_name},
        "transfer": {"old": None, "new": kind}, "transfer_need": {"old": None, "new": need},
    }
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :h, :g, :by, 'in_person', 'transfer_answered', CAST(:changes AS jsonb), :at) ON CONFLICT DO NOTHING"
        ),
        {**who, "id": uuid.uuid5(SEED_NAMESPACE, f"history:transfer:{guest.id}:{source}"), "h": household_id, "changes": json.dumps(changes)},
    )


def _seed_leg(conn, household_id, guest, leg: Leg, need: str, by) -> None:
    who = {"g": guest.id, "by": by, "at": ANSWERED_AT}
    direction, from_key, to_key = leg.key
    written = conn.execute(
        sa.text(
            "INSERT INTO travel_needs (guest_id, direction, from_key, to_key, from_place, to_place, need, actor_kind,"
            " user_id, how, on_behalf, at) VALUES (:g, :direction, :from_key, :to_key, :origin, :destination, :need,"
            " 'staff', :by, 'in_person', true, :at) ON CONFLICT DO NOTHING RETURNING guest_id"
        ),
        {**who, "direction": direction, "from_key": from_key, "to_key": to_key, "origin": leg.origin,
         "destination": leg.destination, "need": need},
    ).first()
    if written is None:
        return
    source = json.dumps(leg.key, ensure_ascii=False)
    if need == "host_arranged":
        conn.execute(
            sa.text(
                "INSERT INTO assistance_requests (id, kind, guest_id, source, state, actor_kind, user_id, how, requested_at, updated_at)"
                " VALUES (:id, 'leg', :g, :source, 'requested', 'staff', :by, 'in_person', :at, :at) ON CONFLICT DO NOTHING"
            ),
            {**who, "source": source, "id": uuid.uuid5(SEED_NAMESPACE, f"assistance:leg:{guest.id}:{source}")},
        )
    changes = {
        "guest": {"old": None, "new": guest.name}, "travel_leg": {"old": None, "new": f"{leg.origin} to {leg.destination}"},
        "travel_need": {"old": None, "new": need},
    }
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :h, :g, :by, 'in_person', 'travel_answered', CAST(:changes AS jsonb), :at) ON CONFLICT DO NOTHING"
        ),
        {**who, "id": uuid.uuid5(SEED_NAMESPACE, f"history:travel:{guest.id}:{source}"), "h": household_id, "changes": json.dumps(changes)},
    )


def _seed_stay(conn, household_id, guest, arrival: date, departure: date, need: str, by) -> None:
    who = {"g": guest.id, "by": by, "at": ANSWERED_AT}
    written = conn.execute(
        sa.text(
            "INSERT INTO stay_windows (guest_id, arrival_date, departure_date, actor_kind, user_id, how, on_behalf, at)"
            " VALUES (:g, :arrival, :departure, 'staff', :by, 'in_person', true, :at) ON CONFLICT DO NOTHING RETURNING guest_id"
        ),
        {**who, "arrival": arrival, "departure": departure},
    ).first()
    if written is None:
        return
    conn.execute(
        sa.text(
            "INSERT INTO stay_needs (guest_id, need, actor_kind, user_id, how, on_behalf, at)"
            " VALUES (:g, :need, 'staff', :by, 'in_person', true, :at) ON CONFLICT DO NOTHING"
        ),
        {**who, "need": need},
    )
    if need == "host_arranged":
        conn.execute(
            sa.text(
                "INSERT INTO assistance_requests (id, kind, guest_id, source, state, actor_kind, user_id, how, requested_at, updated_at)"
                " VALUES (:id, 'stay', :g, '', 'requested', 'staff', :by, 'in_person', :at, :at) ON CONFLICT DO NOTHING"
            ),
            {**who, "id": uuid.uuid5(SEED_NAMESPACE, f"assistance:stay:{guest.id}")},
        )
    changes = {
        "guest": {"old": None, "new": guest.name}, "arrival": {"old": None, "new": arrival.isoformat()},
        "departure": {"old": None, "new": departure.isoformat()}, "stay_need": {"old": None, "new": need},
    }
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :h, :g, :by, 'in_person', 'stay_answered', CAST(:changes AS jsonb), :at) ON CONFLICT DO NOTHING"
        ),
        {**who, "id": uuid.uuid5(SEED_NAMESPACE, f"history:stay:{guest.id}"), "h": household_id, "changes": json.dumps(changes)},
    )


def _seed_answer(conn, household_id, guest, ceremony_id, ceremony: str, answer: str, by, how: str) -> None:
    written = conn.execute(
        sa.text(
            "INSERT INTO attendance (guest_id, ceremony_id, answer, actor_kind, user_id, how, on_behalf, at)"
            " VALUES (:g, :c, :answer, 'staff', :by, :how, true, :at) ON CONFLICT DO NOTHING RETURNING guest_id"
        ),
        {"g": guest.id, "c": ceremony_id, "answer": answer, "by": by, "how": how, "at": ANSWERED_AT},
    ).first()
    if written is None:
        return
    changes = {
        "guest": {"old": None, "new": guest.name}, "ceremony_id": {"old": None, "new": str(ceremony_id)},
        "ceremony": {"old": None, "new": ceremony}, "attendance": {"old": None, "new": answer},
    }
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " VALUES (:id, :h, :g, :by, :how, 'attendance_answered', CAST(:changes AS jsonb), :at) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid5(SEED_NAMESPACE, f"history:attendance:{guest.id}:{ceremony_id}"), "h": household_id, "g": guest.id,
         "by": by, "how": how, "changes": json.dumps(changes), "at": ANSWERED_AT},
    )
