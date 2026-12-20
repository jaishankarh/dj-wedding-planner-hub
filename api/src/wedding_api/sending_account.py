"""The Sending Account (Spec 4.5, #183; ADR-029): the only way the app sends email.

    sending.submit(stream, recipient, message, priority, origin) -> EmailRecord

Domain code never holds an `EmailSender`. `submit` reads the Sending Account setting on every call
(so a switch applies to the very next email), picks that account's sender from the provider
registry's senders, hands the message over and records the email: stream, priority, recipient,
the Sending Account, provider, provider message id, status (`handed_over` or `failed`), error code
and times. A send that fails is a recorded `failed` email, not an exception: the caller reads
`record.status`. Only a programming error (an unknown Stream or priority, a message of a kind this
module can't send yet) raises, before anything is sent.

`message` is a `PlainMessage` (rendered by the caller and sent at once: One-Time Codes, which count
against the daily budget but never wait) or a `MessageRef(kind, id)` (queued: the Email Queue, #189). A
queued row holds only the reference, never a rendered body or a Magic Link token; the worker
(`email_queue.py`, `wedding-ops send-queue`, every 5 minutes) renders it with its kind's renderer when it
hands the email over. Other specs add a kind with `register_renderer(kind, fn)`, where
`fn(conn, id, context) -> PlainMessage | None` (None: nothing to send any more, the email is cancelled),
and queue with `submit(stream, recipient, MessageRef(kind, id), "normal", origin)`.

Logs carry the email's id, the Stream, the Sending Account, the status and the error code, never
an address, subject or text (ADR-021). Nothing is stored of the body.

    GET /api/settings/sending-account    the choice and each account's readiness (manage_settings)
    PUT /api/settings/sending-account    choose: {"account": "wedding_domain" | "gmail"} (manage_settings)
    POST /api/dev/gmail-connection       dev only: stand-in for Connect Gmail until it exists (dev_routes.py)

Choosing is refused with a code naming the rule (`gmail_not_connected`, `unknown_sending_account`)
and every change lands in the settings history (Spec 1.2).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import sqlalchemy as sa

from . import logs
from .providers import EmailSender, ProviderError, SentEmail, check_stream
from .providers.staging_guard import RecipientRefused

ACCOUNTS = ("wedding_domain", "gmail")
ACCOUNT_LABELS = {"wedding_domain": "Wedding domain", "gmail": "Gmail account"}
GMAIL_STATES = ("not_connected", "connected", "grant_refused")
PRIORITIES = ("code", "normal")

logs.register_field("email", "id")  # the emails row the line is about
logs.register_field("account", "enum")  # the Sending Account
logs.register_field("email_status", "enum")  # an email's status
logs.register_field("error_code", "enum")  # why a send failed


class SendingAccountError(Exception):
    """A refused change: `code` names the rule broken, `status` is the HTTP status."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


@dataclass(frozen=True)
class PlainMessage:
    """A message rendered by the caller and sent at once."""

    subject: str
    text: str
    html: str | None = None


@dataclass(frozen=True)
class MessageRef:
    """A message to be rendered when it is handed over: its kind and the id of what it is about."""

    kind: str
    id: object  # a UUID or any id the kind's renderer understands; stored as text


@dataclass(frozen=True)
class RenderContext:
    app_origin: str | None = None


RENDERERS: dict[str, Callable[[sa.Connection, str, RenderContext], PlainMessage | None]] = {}


def register_renderer(kind: str, renderer: Callable) -> None:
    """The renderer of a message kind: `renderer(conn, id, context) -> PlainMessage | None` (id as text)."""
    RENDERERS[kind] = renderer


@dataclass(frozen=True)
class EmailRecord:
    """What `submit` returns: the recorded email (never the address or the text)."""

    id: uuid.UUID | None  # None only if the record itself couldn't be written
    stream: str
    sending_account: str
    status: str  # "handed_over", "failed", or "queued" (a message reference waiting for the worker)
    error_code: str | None = None
    provider: str | None = None
    provider_message_id: str | None = None

    @property
    def sent(self) -> bool:
        return self.status == "handed_over"


def error_code_for(failure: Exception) -> str:
    """A fixed code for a failed send, never the exception's text (it could hold an address)."""
    if isinstance(failure, RecipientRefused):
        return "recipient_refused"
    if isinstance(failure, ProviderError):
        return "provider_error"
    return "send_failed"


class SendingAccount:
    def __init__(self, engine: sa.Engine, senders: dict[str, EmailSender | None], clock=None, app_origin: str | None = None):
        """`senders` maps each account to its sender, or None where that account can't send here."""
        self._engine = engine
        self._senders = senders
        self.app_origin = app_origin
        self._now = clock or (lambda: datetime.now(UTC))

    # ---- The one way out --------------------------------------------------------------------

    def submit(self, stream: str, recipient: str, message: PlainMessage, priority: str, origin: str, contact_id=None) -> EmailRecord:
        check_stream(stream)
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}")
        if isinstance(message, MessageRef):
            return self._queue(stream, recipient, message, priority, origin, contact_id)
        if not isinstance(message, PlainMessage):
            raise TypeError("submit takes a PlainMessage or a MessageRef")
        account = self.chosen_account()
        sender = self._senders.get(account)
        sent: SentEmail | None = None
        error_code: str | None = None
        if sender is None:
            error_code = "account_not_ready"
        else:
            try:
                sent = sender.send(stream, recipient, message.subject, message.text, message.html)
            except Exception as failure:
                error_code = error_code_for(failure)
        status = "handed_over" if sent else "failed"
        record = EmailRecord(
            id=None, stream=stream, sending_account=account, status=status, error_code=error_code,
            provider=sent.provider if sent else (getattr(sender, "provider", None) if sender else None),
            provider_message_id=sent.provider_message_id if sent else None,
        )
        record = self._write(record, recipient, priority, origin, contact_id)
        fields = dict(email=record.id, stream=stream, account=account, email_status=status)
        if sent:
            logs.event("email handed over", **fields)
        else:
            logs.event("email not handed over", level="warning", error_code=error_code, **fields)
        return record

    def _queue(self, stream, recipient, message: MessageRef, priority, origin, contact_id) -> EmailRecord:
        if priority == "code":
            raise ValueError("a code is sent at once: submit a PlainMessage")
        account, email_id, now = self.chosen_account(), uuid.uuid4(), self._now()
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO emails (id, stream, priority, recipient, contact_id, origin, sending_account, status, status_history,"
                    " queued_at, message_kind, message_id) VALUES (:id, :stream, :priority, :recipient, :contact, :origin, :account,"
                    " 'queued', CAST(:history AS jsonb), :now, :kind, :ref)"
                ),
                {
                    "id": email_id, "stream": stream, "priority": priority, "recipient": recipient, "contact": contact_id,
                    "origin": origin, "account": account, "history": json.dumps([{"status": "queued", "at": now.isoformat()}]),
                    "now": now, "kind": message.kind, "ref": str(message.id),
                },
            )
        logs.event("email queued", email=email_id, stream=stream, account=account, email_status="queued")
        return EmailRecord(id=email_id, stream=stream, sending_account=account, status="queued")

    def sender_for(self, account: str):
        return self._senders.get(account)

    def now(self) -> datetime:
        return self._now()

    @property
    def engine(self) -> sa.Engine:
        return self._engine

    def nudge(self, limit: int = 25) -> dict:
        """Run one pass of the queue worker now (a quick one, from a request); the schedule does the rest."""
        from . import email_queue

        return email_queue.run_once(self, limit=limit)

    def status_of(self, email_id) -> str | None:
        with self._engine.connect() as conn:
            return conn.execute(sa.text("SELECT status FROM emails WHERE id = :id"), {"id": email_id}).scalar()

    def _write(self, record: EmailRecord, recipient: str, priority: str, origin: str, contact_id) -> EmailRecord:
        email_id, now = uuid.uuid4(), self._now()
        try:
            with self._engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "INSERT INTO emails (id, stream, priority, recipient, contact_id, origin, sending_account, provider,"
                        " provider_message_id, status, status_history, error_code, queued_at, handed_over_at)"
                        " VALUES (:id, :stream, :priority, :recipient, :contact, :origin, :account, :provider, :mid, :status,"
                        " CAST(:history AS jsonb), :error, :now, :handed)"
                    ),
                    {
                        "id": email_id, "stream": record.stream, "priority": priority, "recipient": recipient,
                        "contact": contact_id, "origin": origin, "account": record.sending_account, "provider": record.provider,
                        "mid": record.provider_message_id, "status": record.status,
                        "history": json.dumps([{"status": record.status, "at": now.isoformat()}]),
                        "error": record.error_code, "now": now, "handed": now if record.sent else None,
                    },
                )
        except Exception as failure:  # the email has gone (or failed) either way; never lose the caller's answer
            logs.event("email record not written", level="warning", exc=failure, stream=record.stream)
            return record
        return EmailRecord(**{**record.__dict__, "id": email_id})

    # ---- The setting ------------------------------------------------------------------------

    def chosen_account(self) -> str:
        with self._engine.connect() as conn:
            return conn.execute(sa.text("SELECT chosen_account FROM sending_account_settings WHERE id = 1")).scalar_one()

    def overview(self, conn: sa.Connection, wedding_domain_ready: bool = True) -> dict:
        """The choice and each account's readiness, for Settings → Email."""
        row = conn.execute(
            sa.text("SELECT chosen_account, daily_budget, gmail_address, gmail_state, gmail_connected_at FROM sending_account_settings WHERE id = 1")
        ).one()
        gmail_ready = row.gmail_state == "connected" and self._senders.get("gmail") is not None
        return {
            "account": row.chosen_account,
            "daily_budget": row.daily_budget,
            "accounts": [
                {
                    "id": "wedding_domain", "label": ACCOUNT_LABELS["wedding_domain"],
                    "ready": wedding_domain_ready and self._senders.get("wedding_domain") is not None,
                },
                {
                    "id": "gmail", "label": ACCOUNT_LABELS["gmail"], "ready": gmail_ready,
                    "state": row.gmail_state, "address": row.gmail_address,
                },
            ],
        }

    def choose(self, conn: sa.Connection, account, by) -> None:
        """Set the Sending Account (settings history: who, old, new, when). Raises `SendingAccountError`."""
        if account not in ACCOUNTS:
            raise SendingAccountError("unknown_sending_account")
        row = conn.execute(sa.text("SELECT chosen_account, gmail_state FROM sending_account_settings WHERE id = 1 FOR UPDATE")).one()
        if account == "gmail" and (row.gmail_state != "connected" or self._senders.get("gmail") is None):
            raise SendingAccountError("gmail_not_connected")
        if account == row.chosen_account:
            return
        conn.execute(
            sa.text("UPDATE sending_account_settings SET chosen_account = :a, updated_at = now(), updated_by = :by WHERE id = 1"),
            {"a": account, "by": by.id},
        )
        from .planning_settings import record_text_change

        record_text_change(conn, "sending_account", row.chosen_account, account, by)

    def set_gmail_connection(self, conn: sa.Connection, state: str, address: str | None, by=None) -> None:
        """Dev stand-in for the Connect Gmail flow (a later ticket replaces its caller)."""
        if state not in GMAIL_STATES:
            raise SendingAccountError("unknown_gmail_state")
        conn.execute(
            sa.text(
                "UPDATE sending_account_settings SET gmail_state = :s, gmail_address = :a,"
                " gmail_connected_at = CASE WHEN :connected THEN now() END,"
                " gmail_connected_by = CASE WHEN :connected THEN CAST(:by AS uuid) END, updated_at = now() WHERE id = 1"
            ),
            {"s": state, "a": address if state != "not_connected" else None, "by": by, "connected": state == "connected"},
        )
