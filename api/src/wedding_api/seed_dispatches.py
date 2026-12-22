"""Seed step: Personal Invitation Dispatches for the seed wedding (Spec 4.4, #214).

One in every Personal status: the Known Seed Guest's Household (`inviter-1`) and a Household of
`inviter-2` were sent by Email, a Household of `inviter-1` by WhatsApp, and one of `inviter-2`'s
was opened and then marked **Not sent** ("I didn't send it"). Every other Household has never been
sent. Ids and times are fixed (UUIDv5, a past instant), so a second run adds nothing and a change
made in the app survives a re-seed. Writes the tables directly, like every seed step. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa

from .invitation_message import invited_ceremony_ids, message_version
from .seed_data import SEED_NAMESPACE, build_cast, household_proposers, staff_id

SENT_AT = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
# (index in the cast, Channel, marked Not sent afterwards)
PLAN = ((0, "email", False), (2, "email", False), (3, "whatsapp", False), (9, "email", True))


def dispatch_id(household_key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"dispatch:{household_key}")


def dispatches_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    proposers = household_proposers(cast)
    for index, channel, undone in PLAN:
        if index >= len(cast.households):
            continue
        household = cast.households[index]
        sender = staff_id(proposers[household.key])
        kind, app = ("email", None) if channel == "email" else ("phone", channel)
        contact = conn.execute(
            sa.text(
                "SELECT c.id FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                " WHERE hc.household_id = :h AND hc.removed_at IS NULL AND c.kind = :kind"
                " AND (CAST(:app AS text) IS NULL OR CAST(:app AS text) = ANY(c.apps)) ORDER BY c.value LIMIT 1"
            ),
            {"h": household.id, "kind": kind, "app": app},
        ).scalar()
        if contact is None:  # no Contact of that kind (e.g. removed in the app): seed nothing
            continue
        if conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id"), {"id": sender}).first() is None:
            continue
        made_at = SENT_AT + timedelta(minutes=index)
        ident = dispatch_id(household.key)
        status = "not_sent" if undone else "opened"
        written = conn.execute(
            sa.text(
                "INSERT INTO invitation_dispatches (id, household_id, channel, mode, sender_id, contact_id, language,"
                " message_version, client_id, status, status_at, created_at)"
                " VALUES (:id, :h, :channel, 'personal', :sender, :contact, :language, :version, :client, :status, :at, :at)"
                " ON CONFLICT DO NOTHING RETURNING id"
            ),
            {
                "id": ident, "h": household.id, "channel": channel, "sender": sender, "contact": contact,
                "language": household.guests[0].preferred_language, "version": message_version(),
                "client": uuid.uuid5(SEED_NAMESPACE, f"dispatch-client:{household.key}"), "status": status, "at": made_at,
            },
        ).first()
        if written is None:
            continue
        for position, ceremony_id in enumerate(invited_ceremony_ids(conn, household.id)):
            conn.execute(
                sa.text("INSERT INTO dispatch_ceremonies (dispatch_id, ceremony_id, position) VALUES (:d, :c, :p)"),
                {"d": ident, "c": ceremony_id, "p": position},
            )
        events = [("opened", "tap", made_at)] + ([("not_sent", "sender", made_at + timedelta(seconds=30))] if undone else [])
        for event_status, source, at in events:
            conn.execute(
                sa.text(
                    "INSERT INTO dispatch_status_events (id, dispatch_id, status, at, source)"
                    " VALUES (:id, :d, :s, :at, :source)"
                ),
                {"id": uuid.uuid5(SEED_NAMESPACE, f"dispatch-event:{household.key}:{event_status}"), "d": ident,
                 "s": event_status, "at": at, "source": source},
            )
