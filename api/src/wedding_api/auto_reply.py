"""The Auto-Reply (Spec 5.3, #290): the one answer to a free-text Reply.

    decide(...)                                   the pure decider: none | help_only | link_and_help
    AutoReplies(sending, own_domain).answer(id, headers, verdicts)
                                                  called by `Triage.file` once a Reply is stored

`answer` decides, records the decision on the Reply and queues the email (`rsvp` Stream, a message
reference: kind `auto_reply`, id of the Reply) in one transaction, under a lock on the sender's
address, so two messages filed at once get one Auto-Reply. The recipient is the matched Contact's
stored address, or the normalised From address; no other header is ever read for it.

`render` (registered for the Email Queue) builds the text when the email is handed over, so neither a
body nor a link token is ever stored. It checks again: Gmail chosen since (cancelled), and the address
still a Contact of exactly that one Household (else no link). Logs carry ids and enums only (ADR-021).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

import sqlalchemy as sa

from . import logs, translations
from .contact_rules import bounced
from .help_number import help_number
from .households import Households, NotFound
from .link_management import LinkManagement
from .providers import TRANSLATION_TARGETS
from .sending_account import (
    MessageRef, PlainMessage, RenderContext, RenderNotReady, SendingAccount, Withdrawn, register_renderer,
)

KIND = "auto_reply"
STREAM = "rsvp"
EVERY = timedelta(hours=24)  # at most one Auto-Reply to an address in this long
# The whole wedding's limit in any `EVERY`, so a flood of forged From addresses can't hand the Help
# Number to thousands or spend the domain's sending reputation. Senders who matched no Household stop
# at the smaller one, so they can't use up the room the families on the list need.
DAILY_CAP = 100
UNMATCHED_DAILY_CAP = 30
AUTOMATIC_PRECEDENCE = ("bulk", "list", "junk")
ROBOT_MAILBOXES = ("mailer-daemon", "postmaster", "no-reply", "noreply", "do-not-reply", "donotreply")

logs.register_field("auto_reply", "enum")


def _automatic(sender: str, headers: Mapping[str, str], own_domain: str | None) -> bool:
    """Written by a program (or by us): answering could start two machines writing to each other."""
    submitted = headers.get("auto-submitted", "").split(";")[0].strip().lower()
    local, _, domain = sender.partition("@")
    return (
        (bool(submitted) and submitted != "no")
        or headers.get("precedence", "").strip().lower() in AUTOMATIC_PRECEDENCE
        or "list-id" in headers
        or headers.get("return-path", "").strip() == "<>"
        or not sender
        or local.lower() in ROBOT_MAILBOXES
        or (own_domain is not None and domain.lower() == own_domain.lower())
    )


def decide(
    *, match: str, sender: str, headers: Mapping[str, str], spam: str, dmarc: str, account: str,
    last_sent_at: datetime | None, now: datetime, own_domain: str | None = None,
    sent_today: int = 0, unmatched_today: int = 0,
) -> str:
    """What goes back: `none`, `help_only` or `link_and_help`. `headers` has lower-case names;
    `sent_today` and `unmatched_today` count the Auto-Replies of the last `EVERY`, wedding-wide."""
    if (
        account != "wedding_domain"
        or spam == "fail"
        or dmarc == "fail"  # we can't trust who wrote it
        or _automatic(sender, headers, own_domain)
        or (last_sent_at is not None and now - last_sent_at < EVERY)
        or sent_today >= DAILY_CAP
        or (match != "matched" and unmatched_today >= UNMATCHED_DAILY_CAP)
    ):
        return "none"
    return "link_and_help" if match == "matched" else "help_only"


class AutoReplies:
    def __init__(self, sending: SendingAccount, own_domain: str | None, nudge: bool = True):
        """`own_domain` is the wedding's mail domain; `nudge` hands the email over at once
        instead of waiting for the queue's next run."""
        self._sending = sending
        self._own_domain = own_domain
        self._nudge = nudge

    def answer(self, reply_id, headers: Mapping[str, str]) -> str:
        """Decide for one stored Reply and queue what it says; the decision. A Reply decided before
        keeps its decision: nothing more is queued."""
        sending = self._sending
        account = sending.chosen_account()
        with sending.engine.begin() as conn:
            # Decided one at a time, so Replies filed together can't both answer one sender or pass the limit.
            conn.execute(sa.text("SELECT pg_advisory_xact_lock(hashtext('auto-reply'))"))
            reply = conn.execute(
                sa.text(
                    "SELECT from_address, match, household_id, spam_verdict, dmarc_verdict, auto_reply FROM replies WHERE id = :id"
                ),
                {"id": reply_id},
            ).one()
            if reply.auto_reply is not None:
                return reply.auto_reply
            sender = reply.from_address
            last = conn.execute(
                sa.text("SELECT max(received_at) FROM replies WHERE from_address = :s AND auto_reply IN ('help_only', 'link_and_help')"),
                {"s": sender},
            ).scalar()
            now = sending.now()
            today = conn.execute(
                sa.text(
                    "SELECT count(*) AS sent, count(*) FILTER (WHERE match <> 'matched') AS unmatched FROM replies"
                    " WHERE auto_reply IN ('help_only', 'link_and_help') AND received_at > :since"
                ),
                {"since": now - EVERY},
            ).one()
            decision = decide(
                match=reply.match, sender=sender, headers=headers, spam=reply.spam_verdict, dmarc=reply.dmarc_verdict,
                account=account, last_sent_at=last, now=now, own_domain=self._own_domain,
                sent_today=today.sent, unmatched_today=today.unmatched,
            )
            contact = None
            if decision == "link_and_help":
                contact = conn.execute(
                    sa.text(
                        "SELECT c.id, c.value FROM contacts c JOIN household_contacts hc ON hc.contact_id = c.id"
                        " AND hc.removed_at IS NULL WHERE hc.household_id = :h AND c.kind = 'email' AND c.value = :s"
                    ),
                    {"h": reply.household_id, "s": sender},
                ).one_or_none()
                if contact is None:  # removed since the match a moment ago
                    decision = "help_only"
            if decision == "help_only" and help_number(conn) is None:
                decision = "none"  # there would be nothing to say
            email_id = None
            if decision != "none":
                record = sending.queue_on(
                    conn, STREAM, contact.value if contact else sender, MessageRef(KIND, reply_id), KIND,
                    contact.id if contact else None,
                )
                email_id = record.id
            conn.execute(
                sa.text("UPDATE replies SET auto_reply = :d, auto_reply_email_id = :e WHERE id = :id"),
                {"d": decision, "e": str(email_id) if email_id else None, "id": reply_id},
            )
        logs.event("auto reply", reply=reply_id, auto_reply=decision, **({"email": email_id} if email_id else {}))
        if email_id is not None and self._nudge:
            try:
                sending.nudge()
            except Exception as failure:  # noqa: BLE001 - it is queued: the worker's next run sends it
                logs.event("auto reply hand-over left to the queue", level="warning", exc=failure, reply=reply_id)
        return decision


# --- At hand-over ----------------------------------------------------------------------------


def _say(conn: sa.Connection, key: str, language: str, **values) -> str:
    return translations.render(conn, f"message.auto_reply.{key}", language, values)


def _message(conn: sa.Connection, language: str, number: dict | None, link: str | None) -> PlainMessage:
    parts = [_say(conn, "thanks", language)]
    if link:
        parts.append(_say(conn, "link", language, link=link))
    if number:
        lines = [_say(conn, "help", language, **number)]
        if not link:
            lines += [_say(conn, "help", other, **number) for other in TRANSLATION_TARGETS]  # their language isn't known
        parts.append("\n".join(dict.fromkeys(lines)))  # an untranslated line isn't repeated in English
    return PlainMessage(_say(conn, "subject", language), "\n\n".join(parts))


def render(conn: sa.Connection, ref_id: str, context: RenderContext) -> PlainMessage | None:
    reply = conn.execute(
        sa.text(
            "SELECT r.from_address, r.auto_reply, r.household_id, h.preferred_language FROM replies r"
            " LEFT JOIN households h ON h.id = r.household_id WHERE r.id = CAST(:id AS uuid)"
        ),
        {"id": ref_id},
    ).one_or_none()
    if reply is None:
        return None  # erased since
    if conn.execute(sa.text("SELECT chosen_account FROM sending_account_settings WHERE id = 1")).scalar_one() != "wedding_domain":
        raise Withdrawn("gmail_account")
    bounce = conn.execute(
        sa.text("SELECT bounce_state FROM contacts WHERE kind = 'email' AND value = :v"), {"v": reply.from_address}
    ).scalar()
    if bounced(bounce):
        raise Withdrawn(bounce)
    number = help_number(conn)
    if reply.auto_reply == "link_and_help" and reply.household_id is not None:
        if context.links is None:
            raise RenderNotReady
        matches = Households(context.engine, context.now).lookup("email", reply.from_address)
        if [m["id"] for m in matches] == [str(reply.household_id)]:
            links = LinkManagement(context.engine, context.links, context.now, context.app_origin)
            try:
                link = links.sendable_link(reply.household_id, actor_id=None, keep_live=True)
            except NotFound:
                pass
            else:
                return _message(conn, reply.preferred_language, number, link.address)
    return _message(conn, "en", number, None) if number else None


register_renderer(KIND, render)
