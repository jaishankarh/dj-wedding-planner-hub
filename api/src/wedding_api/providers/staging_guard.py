"""Staging's email guard (Spec 0.4, #94; ADR-020): staging can't email a real person.

`AllowListEmailSender` wraps the real sender when APP_ENV is staging (the registry is
the only place that does). It refuses any recipient whose mailbox (case-insensitive,
`+tag` removed) isn't on the allow-list and starts every subject with "[TEST]".
Production and dev never build it. A refusal raises `RecipientRefused` and logs that
it happened, never to whom.

`AllowListInbound` is the same guard the other way (Spec 5.3, #289): staging hands the
Triage module only mail whose From mailbox is on the list; anything else is deleted
where it was stored and counted.
"""

from __future__ import annotations

import email
import email.policy
import email.utils
from collections.abc import Iterable

from .. import logs
from . import EmailSender, InboundMail, ProviderError, ReceivedEmail, SentEmail


SUBJECT_PREFIX = "[TEST] "


class RecipientRefused(ProviderError):
    """The recipient isn't on staging's allow-list. The message never names the address."""


def mailbox_of(address: str) -> str | None:
    """`Family+Tag@Example.org` -> `family@example.org`; None for anything that isn't one plain address."""
    address = address.strip().lower()
    local, sep, domain = address.partition("@")
    if not sep or not local or not domain or "@" in domain:
        return None
    return f"{local.split('+', 1)[0]}@{domain}"


def allowed_mailboxes(entries: Iterable[str]) -> frozenset[str]:
    return frozenset(m for m in (mailbox_of(e) for e in entries) if m)


class AllowListEmailSender:
    def __init__(self, inner: EmailSender, allow_list: Iterable[str]):
        self._inner = inner
        self.allow_list = allowed_mailboxes(allow_list)

    @property
    def provider(self) -> str:
        return self._inner.provider  # type: ignore[attr-defined]

    def send(
        self, stream: str, to: str, subject: str, text: str, html: str | None = None, unsubscribe_line: str | None = None
    ) -> SentEmail:
        mailbox = mailbox_of(to)
        if mailbox is None or mailbox not in self.allow_list:
            logs.event("staging email refused", level="warning", stream=stream)
            raise RecipientRefused("recipient is not on staging's email allow-list")
        return self._inner.send(stream, to, SUBJECT_PREFIX + subject, text, html, unsubscribe_line)


def _from_mailbox(raw: bytes) -> str | None:
    try:
        header = str(email.message_from_bytes(raw, policy=email.policy.default).get("From") or "")
        return mailbox_of(email.utils.parseaddr(header)[1])
    except Exception:  # an unreadable From is not on any list
        return None


class AllowListInbound:
    def __init__(self, inner: InboundMail, allow_list: Iterable[str]):
        self._inner = inner
        self.allow_list = allowed_mailboxes(allow_list)

    def from_event(self, event: dict) -> list[ReceivedEmail]:
        kept, refused = [], 0
        for received in self._inner.from_event(event):
            if _from_mailbox(received.raw) in self.allow_list:
                kept.append(received)
            else:
                self._inner.discard(received.provider_message_id)
                refused += 1
        if refused:
            logs.event("staging inbound mail refused", level="warning", outcome="off_allow_list", count=refused)
        return kept

    def discard(self, provider_message_id: str) -> None:
        self._inner.discard(provider_message_id)

