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
    POST   /api/settings/sending-account/gmail/connect   start Connect Gmail: {"address"} -> {"authorization_url"}
    GET    /api/settings/sending-account/gmail/callback  Google's return (code and state): finish, then redirect
                                                         to /settings/email?gmail=<outcome>
    DELETE /api/settings/sending-account/gmail           Disconnect (back to the Wedding domain if Gmail was chosen)

Choosing is refused with a code naming the rule (`gmail_not_connected`, `unknown_sending_account`)
and every change lands in the settings history (Spec 1.2).

Connect Gmail (#188): authorization-code flow with PKCE (S256) and a one-time `state` (stored hashed, used once,
ten minutes, only by the person who started it), scope `gmail.send` only. On return the refresh token goes to
the refresh-token store (one SSM SecureString) and nowhere else; the connection is `connected`. A refused grant
(`GrantRefused` from the Gmail sender: Google's `invalid_grant`) marks it `grant_refused`, holds Gmail sends
(the queue holds; a sign-in code is sent from the Wedding domain instead, so nobody is locked out) and raises
the `email send failed` event, at most once an hour.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import sqlalchemy as sa

from . import logs
from .providers import EmailSender, GmailOAuth, GrantRefused, ProviderError, RefreshTokenStore, SentEmail, check_stream
from .providers.staging_guard import RecipientRefused

ACCOUNTS = ("wedding_domain", "gmail")
ACCOUNT_LABELS = {"wedding_domain": "Wedding domain", "gmail": "Gmail account"}
GMAIL_STATES = ("not_connected", "connected", "grant_refused")
PRIORITIES = ("code", "normal")
CONNECT_MINUTES = 10  # how long a Connect Gmail may take on Google's screen
GRANT_EVENT_EVERY = timedelta(hours=1)  # the refused-grant event goes out at most this often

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
    # Only for mail a person may stop (Bulk Invitations): see `providers.EmailSender.send`.
    unsubscribe_line: str | None = None


@dataclass(frozen=True)
class MessageRef:
    """A message to be rendered when it is handed over: its kind and the id of what it is about."""

    kind: str
    id: object  # a UUID or any id the kind's renderer understands; stored as text


@dataclass(frozen=True)
class RenderContext:
    """What a renderer may need beside `conn`: `links` (Magic Links; None where this process can't issue
    them), `public_address` (a public file's permanent address from its key) and `now`."""

    app_origin: str | None = None
    engine: sa.Engine | None = None
    links: object | None = None
    public_address: Callable[[str], str] | None = None
    now: Callable[[], datetime] | None = None


class RenderNotReady(Exception):
    """A renderer can't render in this process (a setting is missing): the email stays queued."""


class Withdrawn(Exception):
    """A renderer's answer that the message must no longer go, and why: the email is Cancelled with
    `code` as its error code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


OUTCOMES: dict[str, Callable] = {}


def register_outcome(kind: str, outcome: Callable) -> None:
    """Told what became of a queued email of `kind`, in the transaction that records it:
    `outcome(conn, id, status, at=, account=, provider=, provider_message_id=, error_code=)`."""
    OUTCOMES[kind] = outcome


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
    if isinstance(failure, GrantRefused):
        return "grant_refused"
    if isinstance(failure, ProviderError):
        return "provider_error"
    return "send_failed"


class SendingAccount:
    def __init__(
        self, engine: sa.Engine, senders: dict[str, EmailSender | None], clock=None, app_origin: str | None = None,
        oauth: GmailOAuth | None = None, tokens: RefreshTokenStore | None = None, links=None,
        public_address: Callable[[str], str] | None = None,
    ):
        """`senders` maps each account to its sender, or None where that account can't send here.
        `oauth` and `tokens` are Connect Gmail's pieces (None where Gmail can't be connected)."""
        self._engine = engine
        self._senders = senders
        self._oauth, self._tokens = oauth, tokens
        self.app_origin = app_origin
        self._links, self._public_address = links, public_address
        self._now = clock or (lambda: datetime.now(UTC))

    # ---- The one way out --------------------------------------------------------------------

    def submit(self, stream: str, recipient: str, message: PlainMessage, priority: str, origin: str, contact_id=None, _account: str | None = None) -> EmailRecord:
        check_stream(stream)
        if priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}")
        if isinstance(message, MessageRef):
            return self._queue(stream, recipient, message, priority, origin, contact_id)
        if not isinstance(message, PlainMessage):
            raise TypeError("submit takes a PlainMessage or a MessageRef")
        account = _account or self.chosen_account()
        if _account is None and account == "gmail" and priority == "code" and self.gmail_state() != "connected" and self._senders.get("wedding_domain"):
            account = "wedding_domain"  # the grant was refused earlier: a code never waits on it
        sender = self._senders.get(account)
        sent: SentEmail | None = None
        error_code: str | None = None
        if sender is None:
            error_code = "account_not_ready"
            logs.event("email send failed", level="warning", stream=stream, account=account, error_code=error_code)
        else:
            try:
                sent = sender.send(stream, recipient, message.subject, message.text, message.html, message.unsubscribe_line)
            except GrantRefused as failure:
                error_code = error_code_for(failure)
                self.mark_grant_refused()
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
            if error_code == "grant_refused" and priority == "code" and account == "gmail" and self._senders.get("wedding_domain"):
                # Nobody is locked out by a refused grant: the code goes from the Wedding domain (recorded as such).
                return self.submit(stream, recipient, message, priority, origin, contact_id, _account="wedding_domain")
        return record

    def _queue(self, stream, recipient, message: MessageRef, priority, origin, contact_id) -> EmailRecord:
        if priority == "code":
            raise ValueError("a code is sent at once: submit a PlainMessage")
        with self._engine.begin() as conn:
            record = self.queue_on(conn, stream, recipient, message, origin, contact_id)
        logs.event("email queued", email=record.id, stream=stream, account=record.sending_account, email_status="queued")
        return record

    def queue_on(self, conn: sa.Connection, stream: str, recipient: str, message: MessageRef, origin: str, contact_id=None) -> EmailRecord:
        """Queue one `normal` email in the caller's transaction (a Bulk Run writes it with its Dispatch).
        Nothing is logged: the caller logs once its transaction commits."""
        check_stream(stream)
        account = conn.execute(sa.text("SELECT chosen_account FROM sending_account_settings WHERE id = 1")).scalar_one()
        email_id, now = uuid.uuid4(), self._now()
        conn.execute(
            sa.text(
                "INSERT INTO emails (id, stream, priority, recipient, contact_id, origin, sending_account, status, status_history,"
                " queued_at, message_kind, message_id) VALUES (:id, :stream, 'normal', :recipient, :contact, :origin, :account,"
                " 'queued', CAST(:history AS jsonb), :now, :kind, :ref)"
            ),
            {
                "id": email_id, "stream": stream, "recipient": recipient, "contact": contact_id,
                "origin": origin, "account": account, "history": json.dumps([{"status": "queued", "at": now.isoformat()}]),
                "now": now, "kind": message.kind, "ref": str(message.id),
            },
        )
        return EmailRecord(id=email_id, stream=stream, sending_account=account, status="queued")

    def render_context(self) -> RenderContext:
        return RenderContext(self.app_origin, self._engine, self._links, self._public_address, self._now)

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
                    "state": row.gmail_state, "address": row.gmail_address, "can_connect": self.can_connect_gmail,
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

    # ---- Connect Gmail ----------------------------------------------------------------------

    @property
    def can_connect_gmail(self) -> bool:
        return self._oauth is not None and self._tokens is not None

    def gmail_state(self) -> str:
        with self._engine.connect() as conn:
            return conn.execute(sa.text("SELECT gmail_state FROM sending_account_settings WHERE id = 1")).scalar_one()

    def begin_connect(self, address: str, by, redirect_uri: str) -> str:
        """Start Connect Gmail for the Super Admin: remember the one-time state and PKCE verifier, return Google's address."""
        if not self.can_connect_gmail:
            raise SendingAccountError("gmail_not_configured", 409)
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        now = self._now()
        with self._engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM gmail_connect_attempts WHERE expires_at < :now"), {"now": now})
            conn.execute(
                sa.text(
                    "INSERT INTO gmail_connect_attempts (state_hash, code_verifier, address, started_by, started_at, expires_at)"
                    " VALUES (:h, :v, :a, :by, :now, :until)"
                ),
                {"h": _hash(state), "v": verifier, "a": address, "by": by.id, "now": now, "until": now + timedelta(minutes=CONNECT_MINUTES)},
            )
        logs.event("gmail connect started", by=by.id)
        return self._oauth.authorization_url(redirect_uri, state, challenge, address)  # type: ignore[union-attr]

    def finish_connect(self, state: str | None, code: str | None, denied: bool, by, redirect_uri: str) -> str:
        """Google's return. Returns the outcome shown on Settings: `connected`, `denied` (declined on Google's
        screen), `refused` (Google refused the code) or `invalid_state` (wrong, reused, expired or someone else's)."""
        if not state or not self.can_connect_gmail:
            return "invalid_state"
        now = self._now()
        with self._engine.begin() as conn:  # one time: the attempt is gone once looked at, whatever follows
            attempt = conn.execute(
                sa.text("DELETE FROM gmail_connect_attempts WHERE state_hash = :h RETURNING code_verifier, address, started_by, expires_at"),
                {"h": _hash(state)},
            ).first()
        if attempt is None or attempt.expires_at < now or str(attempt.started_by) != str(by.id):
            logs.event("gmail connect refused", level="warning", outcome="invalid_state")
            return "invalid_state"
        if denied or not code:
            logs.event("gmail connect declined")
            return "denied"
        try:
            grant = self._oauth.exchange(code, attempt.code_verifier, redirect_uri)  # type: ignore[union-attr]
            self._tokens.put(grant.refresh_token)  # type: ignore[union-attr]
        except (GrantRefused, ProviderError) as failure:
            logs.event("gmail connect failed", level="warning", error_code=error_code_for(failure))
            return "refused"
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE sending_account_settings SET gmail_state = 'connected', gmail_address = :a, gmail_connected_at = :now,"
                    " gmail_connected_by = :by, gmail_event_at = NULL, updated_at = :now WHERE id = 1"
                ),
                {"a": attempt.address, "by": by.id, "now": now},
            )
        logs.event("gmail connected", by=by.id)
        return "connected"

    def disconnect(self, conn: sa.Connection, by) -> None:
        """Delete the refresh token; if Gmail was chosen, go back to the Wedding domain (in the settings history)."""
        if self._tokens is None:
            raise SendingAccountError("gmail_not_configured", 409)
        self._tokens.delete()
        chosen = conn.execute(sa.text("SELECT chosen_account FROM sending_account_settings WHERE id = 1 FOR UPDATE")).scalar_one()
        conn.execute(
            sa.text(
                "UPDATE sending_account_settings SET gmail_state = 'not_connected', gmail_address = NULL, gmail_connected_at = NULL,"
                " gmail_connected_by = NULL, gmail_event_at = NULL, updated_at = now() WHERE id = 1"
            )
        )
        if chosen == "gmail":
            self.choose(conn, "wedding_domain", by)
        logs.event("gmail disconnected", by=by.id)

    def mark_grant_refused(self) -> None:
        """Google answered `invalid_grant`: mark the connection (Gmail sends hold) and raise the failed-send
        event the Error Alarm watches, at most once an hour."""
        now = self._now()
        with self._engine.begin() as conn:
            row = conn.execute(
                sa.text(
                    "UPDATE sending_account_settings SET gmail_state = 'grant_refused', updated_at = :now WHERE id = 1"
                    " AND gmail_state = 'connected' RETURNING gmail_event_at"
                ),
                {"now": now},
            ).first()
            last = row.gmail_event_at if row else conn.execute(sa.text("SELECT gmail_event_at FROM sending_account_settings WHERE id = 1")).scalar_one()
            raise_event = last is None or now - last >= GRANT_EVENT_EVERY
            if raise_event:
                conn.execute(sa.text("UPDATE sending_account_settings SET gmail_event_at = :now WHERE id = 1"), {"now": now})
        if raise_event:
            logs.event("email send failed", level="warning", account="gmail", error_code="grant_refused")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()
