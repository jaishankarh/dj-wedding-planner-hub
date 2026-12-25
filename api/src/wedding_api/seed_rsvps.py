"""Seed step: attendance and stay answers for the seed wedding (Spec 4.3, #196, #200).

A mix for the screens and tests: a Household that has answered everything, one partly answered, one
with a mix of Attending and Not attending, and a single Guest; every other Household (the Known Seed
Guest's among them) has not answered. All as heard by the seeded Admin `admin-1` by phone or in
person, so no Magic Link is needed. In the mixed Household one Guest asks for a stay (with its
Requested Assistance Request) and one arranges their own. Each answer has its Household history entry. Ids and times are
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
from .seed_data import SEED_NAMESPACE, build_cast, staff_id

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
