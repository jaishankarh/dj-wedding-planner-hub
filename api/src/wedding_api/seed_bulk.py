"""Seed step: two past Bulk Runs (Spec 4.5, #191), so Bulk send, a run's detail and a Circle show Bulk
statuses. The Super Admin's run has one Household each handed over, delivered, bounced (its address marked
bouncing) and failed;
`inviter-3` (who holds Bulk Send) has a cancelled one over their own Circle. Nothing is left `queued`,
so the queue worker never sends a seed row. The Households are the last of the cast with an email
Contact and no Dispatch yet. The first run also reached the Household whose Guests have their own email
(spec #383, `seed_data.member_email_household`): the family address got the Household Link and one Guest
their Guest Link; the other Guest's email, added a day later, has not been sent to. No Email Queue rows are written: the queue starts empty, as tests and the
worker expect. Ids and times are fixed, so a second run adds nothing. Never commits.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import sqlalchemy as sa

from .invitation_message import invited_ceremony_ids, message_version
from .invitations import invited_in_household
from .seed_data import SEED_NAMESPACE, build_cast, household_contacts, household_proposers, member_email_household, staff_id
from .seed_dispatches import SENT_AT

# (run key, who started it, only their own proposals, statuses, one Household each)
PLAN = (
    ("first", "super-admin", False, ("handed_over", "delivered", "bounced", "failed")),
    ("cancelled", "inviter-3", True, ("cancelled", "cancelled")),
)


def bulk_run_id(key: str) -> uuid.UUID:
    return uuid.uuid5(SEED_NAMESPACE, f"bulk-run:{key}")


def bulk_step(conn: sa.Connection, ctx) -> None:
    cast = build_cast(ctx.size, ctx.mailbox)
    proposers = household_proposers(cast)
    members = member_email_household(cast)
    used: set = {members.key} if members else set()
    for index, (key, starter, own, statuses) in enumerate(PLAN):
        run = bulk_run_id(key)
        by = staff_id(starter)
        if conn.execute(sa.text("SELECT 1 FROM bulk_runs WHERE id = :id"), {"id": run}).first():
            continue
        if conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id"), {"id": by}).first() is None:
            continue
        chosen = []
        for household in reversed(cast.households):
            if len(chosen) == len(statuses):
                break
            if household.key in used or (own and proposers[household.key] != starter):
                continue
            contact = conn.execute(
                sa.text(
                    "SELECT c.id, c.value FROM households h JOIN household_contacts hc ON hc.household_id = h.id"
                    " JOIN contacts c ON c.id = hc.contact_id WHERE h.id = :h AND h.removed_at IS NULL"
                    " AND h.planning_status = 'accepted' AND hc.removed_at IS NULL AND c.kind = 'email'"
                    " AND NOT EXISTS (SELECT 1 FROM invitation_dispatches d WHERE d.household_id = h.id) ORDER BY c.value LIMIT 1"
                ),
                {"h": household.id},
            ).one_or_none()
            ceremony_ids = invited_ceremony_ids(conn, household.id) if contact else []
            if ceremony_ids:
                chosen.append((household, contact, ceremony_ids))
                used.add(household.key)
        if not chosen:
            continue
        family = _member_emails(conn, cast, members) if key == "first" else []
        started = SENT_AT + timedelta(days=1, hours=index)
        conn.execute(
            sa.text(
                "INSERT INTO bulk_runs (id, started_by, started_at, filters, households, emails, no_email, unusable,"
                " sending_account, cancelled_at, cancelled_by) VALUES (:id, :by, :at, '{}'::jsonb, :n, :emails, 0, 0,"
                " 'wedding_domain', :cancelled_at, :cancelled_by)"
            ),
            {"id": run, "by": by, "at": started, "n": len(chosen) + bool(family), "emails": len(chosen) + len(family),
             "cancelled_at": started + timedelta(minutes=2) if key == "cancelled" else None,
             "cancelled_by": by if key == "cancelled" else None},
        )
        for (household, contact, ceremony_ids), status in zip(chosen, statuses, strict=False):
            _email(conn, run, by, started, household, contact, ceremony_ids, status)
        for contact, guest_id, ceremony_ids in family:
            _email(conn, run, by, started, members, contact, ceremony_ids, "delivered", guest_id)
        if family:
            _added_after(conn, cast, members, started + timedelta(days=1))


def _member_emails(conn, cast, household) -> list[tuple]:
    """(Contact, Guest id or None, Ceremony ids) of the family address and the first member's own."""
    if household is None:
        return []
    family, *own = [c for c in household_contacts(cast)[household.key] if c.kind == "email"]
    invited = invited_in_household(conn, household.id)
    found = []
    for contact, ceremony_ids, guest_id in (
        (family, invited_ceremony_ids(conn, household.id), None),
        (own[0], invited.get(own[0].owner_guest_id, []), own[0].owner_guest_id),
    ):
        if ceremony_ids:
            found.append((contact, guest_id, ceremony_ids))
    return found


def _added_after(conn, cast, household, at) -> None:
    """The second member's email was added after that run: once the Household Link has gone, only such an
    address is still sent its Guest Link (#385)."""
    own = [c for c in household_contacts(cast)[household.key] if c.kind == "email" and c.owner_guest_id]
    for contact in own[1:]:
        conn.execute(
            sa.text("UPDATE household_contacts SET created_at = :at, updated_at = :at WHERE household_id = :h AND contact_id = :c"),
            {"at": at, "h": household.id, "c": contact.id},
        )


def _email(conn, run, by, started, household, contact, ceremony_ids, status, guest_id=None) -> None:
    dispatch = uuid.uuid5(run, f"{household.id}:{contact.id}")
    sent = status in ("handed_over", "delivered", "bounced")
    after = started + timedelta(minutes=2)
    conn.execute(
        sa.text(
            "INSERT INTO invitation_dispatches (id, household_id, channel, mode, sender_id, contact_id, language,"
            " message_version, client_id, sending_account, email_stream, status, status_at, created_at, bulk_run_id, guest_id)"
            " VALUES (:id, :h, 'email', 'bulk', :by, :contact, :language, :version, :id, 'wedding_domain', 'invites',"
            " :status, :after, :at, :run, :guest)"
        ),
        {"id": dispatch, "h": household.id, "by": by, "contact": contact.id, "language": household.guests[0].preferred_language,
         "version": message_version(conn, personal=guest_id is not None), "status": status, "after": after, "at": started, "run": run, "guest": guest_id},
    )
    for position, ceremony_id in enumerate(ceremony_ids):
        conn.execute(
            sa.text("INSERT INTO dispatch_ceremonies (dispatch_id, ceremony_id, position) VALUES (:d, :c, :p)"),
            {"d": dispatch, "c": ceremony_id, "p": position},
        )
    if status == "bounced":  # as SES's permanent bounce leaves the address (Spec 4.5, #192)
        conn.execute(
            sa.text("UPDATE contacts SET bounce_state = 'bouncing', bounce_state_at = :at WHERE id = :id AND bounce_state = 'none'"),
            {"id": contact.id, "at": after},
        )
    events = ["queued"] + (["handed_over"] if sent else []) + ([status] if status not in ("queued", "handed_over") else [])
    for number, event in enumerate(events):
        conn.execute(
            sa.text("INSERT INTO dispatch_status_events (id, dispatch_id, status, at, source) VALUES (:id, :d, :s, :at, :source)"),
            {"id": uuid.uuid5(dispatch, event), "d": dispatch, "s": event, "at": started + timedelta(minutes=number),
             "source": "sender" if event in ("queued", "cancelled") else "provider"},
        )
