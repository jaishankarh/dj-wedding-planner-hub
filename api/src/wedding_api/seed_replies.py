"""Seed step: a few Replies in the Triage Inbox (Spec 5.3, #287), so dev, staging and the
screenshots show the Inbox with something in it.

Three invented Replies with fixed ids, written after the Households: an Unread one from the Known
Seed Guest's email (matched to their Household), an Unread one from an address no Household has
(Unmatched), and a Resolved one from another seeded Household's email. Their text is invented and
holds no real person's details. `ON CONFLICT DO NOTHING`, so a second run adds nothing. Writes the
table directly with fixed ids, like every seed step; the app files Replies through `triage.py`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .seed_data import DEV_EMAIL_DOMAIN, SEED_NAMESPACE, build_cast, household_contacts, staff_id

RECEIVED = datetime(2026, 12, 18, 6, 30, tzinfo=UTC)
UNKNOWN_SENDER = f"son.in.law@work.{DEV_EMAIL_DOMAIN}"


def reply_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"reply:{key}")


def _email_of(contacts) -> str | None:
    return next((c.value for c in contacts if c.kind == "email"), None)


def replies_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    contacts = household_contacts(cast)
    known = cast.households[0]
    other = next((h for h in cast.households[1:] if _email_of(contacts[h.key])), None)
    boss = conn.execute(sa.text("SELECT id FROM users WHERE id = :id"), {"id": staff_id("admin-1")}).scalar()
    rows = [
        ("known-unread", _email_of(contacts[known.key]), known.id, "Re: You're invited",
         "We are 4, coming on 13th by Shatabdi. Amma needs a wheelchair at the station.", 0, None),
        ("unknown-unread", UNKNOWN_SENDER, None, "Please send address",
         "Namaste, please send the address of the hall. We will come for the reception.", 1, None),
    ]
    if other is not None:
        rows.append(("other-resolved", _email_of(contacts[other.key]), other.id, "Re: You're invited",
                     "Thank you. Two of us will attend the wedding.", 2, boss))
    for key, sender, household, subject, text, hours, resolver in rows:
        if sender is None:
            continue
        at = RECEIVED.replace(hour=RECEIVED.hour + hours)
        conn.execute(
            sa.text(
                "INSERT INTO replies (id, provider_message_id, received_at, sent_at, from_address, subject, text, match,"
                " household_id, state, resolved_by, resolved_at, spam_verdict, spf_verdict, dkim_verdict, dmarc_verdict)"
                " VALUES (:id, :pid, :at, :at, :sender, :subject, :text, :match, :household, :state, :resolver, :resolved_at,"
                " 'pass', 'pass', 'pass', 'pass') ON CONFLICT DO NOTHING"
            ),
            {
                "id": reply_id(key), "pid": f"seed-{key}", "at": at, "sender": sender, "subject": subject, "text": text,
                "match": "matched" if household else "unmatched_none", "household": household,
                "state": "resolved" if resolver else "unread", "resolver": resolver, "resolved_at": at if resolver else None,
            },
        )
