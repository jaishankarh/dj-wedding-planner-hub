"""Seed step: attendance answers for the seed wedding (Spec 4.3, #196).

A mix for the screens and tests: a Household that has answered everything, one partly answered, one
with a mix of Attending and Not attending, and a single Guest; every other Household (the Known Seed
Guest's among them) has not answered. All as heard by the seeded Admin `admin-1` by phone or in
person, so no Magic Link is needed. Each answer has its Household history entry. Ids and times are
fixed, so a second run adds nothing (`ON CONFLICT DO NOTHING`) and an answer changed in the app
stays changed. Writes the tables directly, like every seed step; the app's writes go through
`rsvp.py`. Never commits.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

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
