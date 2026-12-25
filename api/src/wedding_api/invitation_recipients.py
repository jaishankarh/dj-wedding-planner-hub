"""Who gets a Guest Link (spec #383): the one rule behind sending one Guest theirs by hand, and behind
Bulk send's preview, Confirm and hand-over.

A live adult Guest may be sent one. It goes to them when they are invited to a Ceremony and the Contact
is recorded as their own: every other Contact of the Household gets the Household Link, so a minor, a
removed or an uninvited Guest gets nothing of their own.

    takes_guest_link(guest)                          -> an adult
    invited_adults(guests, invited)                  -> {guest_id: InvitedAdult}
    own_contacts(contacts, guest_id)                 -> theirs that a message can go to
    guests_written_to(conn, households, household_id) -> {contact_id: InvitedAdult}

A Contact not in the last answer gets the Household Link. Read-only; nothing logs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa

from .households import Households
from .invitations import invited_in_household


@dataclass(frozen=True)
class InvitedAdult:
    guest_id: uuid.UUID
    name: str
    ceremony_ids: tuple[uuid.UUID, ...]  # their own, in programme order


def takes_guest_link(guest: dict) -> bool:
    return guest["age_group"] == "adult"


def invited_adults(guests: list[dict], invited: dict) -> dict[uuid.UUID, InvitedAdult]:
    """`guests` as a Household answers them (ids as text or UUID), `invited` from `invited_in_household`."""
    ids = {g["id"]: uuid.UUID(str(g["id"])) for g in guests}
    return {
        ids[g["id"]]: InvitedAdult(ids[g["id"]], g["name"], tuple(invited[ids[g["id"]]]))
        for g in guests
        if takes_guest_link(g) and invited.get(ids[g["id"]])
    }


def own_contacts(contacts: list[dict], guest_id: uuid.UUID) -> list[dict]:
    """Their own email addresses, and their own phones that have a messaging app."""
    return [
        c for c in contacts
        if c["owner_guest_id"] == str(guest_id) and (c["kind"] == "email" or (c["kind"] == "phone" and c["apps"]))
    ]


def guests_written_to(conn: sa.Connection, households: Households, household_id: uuid.UUID) -> dict[uuid.UUID, InvitedAdult]:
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
    adults = invited_adults(household["guests"] if household else [], invited_in_household(conn, household_id))
    return {r.contact_id: adults[r.owner_guest_id] for r in owners if r.owner_guest_id in adults}
