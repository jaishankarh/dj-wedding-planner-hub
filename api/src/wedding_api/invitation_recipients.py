"""Who an Invitation email goes to (spec #383): the one rule behind Bulk send's preview, Confirm and
hand-over.

A Contact's recorded owner decides. An email owned by an adult Guest who is invited to a Ceremony gets
that Guest's own Guest Link. Every other email of the Household gets the Household Link, so a minor, a
removed or an uninvited Guest gets nothing of their own.

    members_written_to(conn, households, household_id) -> {contact_id: Member}

A Contact not in the answer gets the Household Link. Read-only; nothing logs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa

from .households import Households
from .invitations import invited_in_household


@dataclass(frozen=True)
class Member:
    guest_id: uuid.UUID
    name: str
    ceremony_ids: tuple[uuid.UUID, ...]  # their own, in programme order


def members_written_to(conn: sa.Connection, households: Households, household_id: uuid.UUID) -> dict[uuid.UUID, Member]:
    owners = conn.execute(
        sa.text(
            "SELECT contact_id, owner_guest_id FROM household_contacts"
            " WHERE household_id = :h AND removed_at IS NULL AND owner_guest_id IS NOT NULL"
        ),
        {"h": household_id},
    ).all()
    if not owners:
        return {}
    household = households.for_link(conn, household_id)
    invited = invited_in_household(conn, household_id)
    members = {
        g["id"]: Member(g["id"], g["name"], tuple(invited[g["id"]]))
        for g in (household["guests"] if household else [])
        if g["age_group"] == "adult" and g["id"] in invited
    }
    return {r.contact_id: members[r.owner_guest_id] for r in owners if r.owner_guest_id in members}
