"""The Triage module (Spec 5.3, #287): the only writer of Replies.

    triage = Triage(engine, clock, storage, auto_replies)
    triage.file(received)                      -> {"reply_id", "filed"}  (idempotent on provider message id)
    triage.list(state=, match=)                -> {"replies": [...], "counts": {...}}
    triage.read(reply_id, viewer_reaches)      -> Reply (marks an Unread one Read) or None
    triage.resolve(reply_id, actor_id, ...)    -> Reply or None
    triage.unresolve(reply_id, ...)            -> Reply (Unread again) or None
    triage.summary()                           -> {"unread", "unmatched", "oldest_unmatched_at"}

`file` parses the raw MIME (From, Subject, Date, Message-ID, In-Reply-To, the text part or the HTML
part as text), drops a virus-positive message (counted in the log only), matches the normalised From
address through Spec 2.1's contact lookup (exactly one accepted Household: `matched`; several:
`unmatched_several`; none, or no usable address: `unmatched_none`) and stores the Reply as Unread.
A later Contact change never re-files an old Reply. Text longer than `TEXT_MAX_BYTES` is cut and
flagged `truncated`. Each newly filed Reply then goes to the Auto-Reply (`auto_reply.py`, #290),
whose failure never un-files it and is raised, so a retried delivery answers it. Attachments (#293): images and PDFs up to `ATTACHMENT_MAX_BYTES`, at most
`ATTACHMENTS_KEPT` per Reply, are put in the private bucket under `reply-attachments/<reply>/<id>`
(the key never holds the file name); others are listed by name and type only. A Reply's view gives
each stored one a `LINK_SECONDS` (5-minute) signed link, opened as its own page (never an inline
image: the app's Content Security Policy allows images from itself only).

Who may see what is the route layer's job (Handle Replies; the Household's id only for a caller who
reaches it for Manage Households). `read` takes `viewer_reaches(household_id) -> bool` so the
Household id is left out for anyone else. Nothing here logs a sender, subject or text: log lines
carry the Reply id, match kind and state only (ADR-021).
"""

from __future__ import annotations

import email
import email.policy
import email.utils
import re
import uuid
from collections.abc import Callable
from datetime import datetime
from html.parser import HTMLParser

import sqlalchemy as sa

from . import logs
from .contact_normalise import InvalidContact, normalise_email
from .households import Households

TEXT_MAX_BYTES = 100 * 1024
ATTACHMENT_MAX_BYTES = 10 * 1024 * 1024
ATTACHMENTS_KEPT = 10
ATTACHMENT_PREFIX = "reply-attachments/"
LINK_SECONDS = 300
FILE_NAME_MAX = 255
STATES = ("unread", "read", "resolved", "not_a_reply")
MATCHES = ("matched", "unmatched_none", "unmatched_several")
MATCH_FILTERS = ("matched", "unmatched")
SUBJECT_MAX = 998  # RFC 5322's line limit; longer is cut
VERDICT_VALUES = ("pass", "fail", "gray")


class _TextOfHtml(HTMLParser):
    """HTML to plain text: tags dropped, script and style skipped, blocks on their own lines."""

    BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "table"}
    SKIP = {"script", "style", "head", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skipping += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skipping = max(0, self._skipping - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)

    def text(self) -> str:
        joined = "".join(self.parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in joined.splitlines()]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def html_to_text(html: str) -> str:
    parser = _TextOfHtml()
    parser.feed(html)
    parser.close()
    return parser.text()


def _cut(text: str) -> tuple[str, bool]:
    encoded = text.encode("utf-8")
    if len(encoded) <= TEXT_MAX_BYTES:
        return text, False
    return encoded[:TEXT_MAX_BYTES].decode("utf-8", errors="ignore"), True


def _body_text(message) -> str:
    try:
        part = message.get_body(preferencelist=("plain", "html"))
    except Exception:
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except Exception:  # an unknown charset or a broken encoding: keep what decodes
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace")
    if not isinstance(content, str):
        return ""
    return html_to_text(content) if part.get_content_type() == "text/html" else content


def _header(message, name: str) -> str:
    try:
        value = message.get(name)
    except Exception:
        return ""
    return str(value).strip() if value is not None else ""


def _sender(message) -> str:
    _, address = email.utils.parseaddr(_header(message, "From"))
    try:
        return normalise_email(address)
    except InvalidContact:
        return ""


def _sent_at(message) -> datetime | None:
    try:
        value = email.utils.parsedate_to_datetime(_header(message, "Date"))
    except (TypeError, ValueError, IndexError):
        return None
    return value if value is not None and value.tzinfo is not None else None


def _keepable(content_type: str, size: int) -> bool:
    return (content_type.startswith("image/") or content_type == "application/pdf") and size <= ATTACHMENT_MAX_BYTES


def _attachments(message) -> list[tuple[str, str, bytes]]:
    """(file name, content type, bytes) of each attachment, in order."""
    found = []
    try:
        parts = list(message.iter_attachments())
    except Exception:
        return found
    for part in parts:
        try:
            data = part.get_payload(decode=True) or b""
            name = part.get_filename() or ""
        except Exception:
            continue
        found.append((str(name)[:FILE_NAME_MAX], part.get_content_type(), data))
    return found


def _verdict(verdicts: dict, name: str) -> str:
    value = str(verdicts.get(name, "gray")).lower()
    return value if value in VERDICT_VALUES else "gray"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


class Triage:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime], storage=None, auto_replies=None):
        """`auto_replies` (`auto_reply.AutoReplies`) answers each newly filed Reply; whoever files
        mail passes it."""
        self._auto_replies = auto_replies
        self._engine = engine
        self._clock = clock
        self._storage = storage
        self._households = Households(engine, clock)  # every accepted Household: the matching reach

    # --- filing ---------------------------------------------------------------------------------

    def file(self, received) -> dict:
        """File one received message (`providers.ReceivedEmail`). `{"reply_id", "filed"}`; `filed`
        is False for a message already filed (same provider message id) or dropped (virus).

        The Reply is committed first, so its words are never lost; then its attachments are stored
        and it is answered. A delivery of a message already filed does whatever of that is still
        missing (the run that filed it failed or was stopped), and nothing twice. Raises when any
        step fails, answering included, so the delivery is tried again."""
        with self._engine.connect() as conn:
            existing = conn.execute(
                sa.text("SELECT id FROM replies WHERE provider_message_id = :pid"), {"pid": received.provider_message_id}
            ).scalar()
        if existing is not None:
            message = email.message_from_bytes(received.raw, policy=email.policy.default)
            stored, listed = self._keep_attachments(existing, _attachments(message))
            self._auto_reply(existing, message)
            logs.event("reply refiled", reply=existing, stored=stored, listed=listed)
            return {"reply_id": str(existing), "filed": False}
        if _verdict(received.verdicts, "virus") == "fail":
            logs.event("reply dropped", outcome="virus", count=1)
            return {"reply_id": None, "filed": False}

        message = email.message_from_bytes(received.raw, policy=email.policy.default)
        sender = _sender(message)
        text, truncated = _cut(_body_text(message))
        households = self._households.lookup("email", sender) if sender else []
        match = "matched" if len(households) == 1 else "unmatched_several" if households else "unmatched_none"
        household_id = households[0]["id"] if match == "matched" else None
        reply_id = uuid.uuid4()
        with self._engine.begin() as conn:
            inserted = conn.execute(
                sa.text(
                    "INSERT INTO replies (id, provider_message_id, received_at, sent_at, from_address, subject, text,"
                    " text_truncated, message_id, in_reply_to, spam_verdict, spf_verdict, dkim_verdict, dmarc_verdict,"
                    " match, household_id, state)"
                    " VALUES (:id, :pid, :now, :sent_at, :sender, :subject, :text, :truncated, :message_id, :in_reply_to,"
                    " :spam, :spf, :dkim, :dmarc, :match, :household, 'unread')"
                    " ON CONFLICT (provider_message_id) DO NOTHING RETURNING id"
                ),
                {
                    "id": reply_id, "pid": received.provider_message_id, "now": self._clock(), "sent_at": _sent_at(message),
                    "sender": sender, "subject": _header(message, "Subject")[:SUBJECT_MAX], "text": text, "truncated": truncated,
                    "message_id": _header(message, "Message-ID")[:SUBJECT_MAX] or None,
                    "in_reply_to": _header(message, "In-Reply-To")[:SUBJECT_MAX] or None,
                    "spam": _verdict(received.verdicts, "spam"), "spf": _verdict(received.verdicts, "spf"),
                    "dkim": _verdict(received.verdicts, "dkim"), "dmarc": _verdict(received.verdicts, "dmarc"),
                    "match": match, "household": household_id,
                },
            ).scalar()
        if inserted is None:  # filed by a concurrent delivery of the same message
            return self.file(received)
        stored, listed = self._keep_attachments(reply_id, _attachments(message))
        logs.event(
            "reply filed", reply=reply_id, match=match, household=household_id, count=len(households), stored=stored, listed=listed,
        )
        self._auto_reply(reply_id, message)
        return {"reply_id": str(reply_id), "filed": True}

    def _auto_reply(self, reply_id: uuid.UUID, message) -> None:
        if self._auto_replies is None:
            return
        headers = {
            name: _header(message, name)
            for name in ("auto-submitted", "precedence", "list-id", "return-path")
            if name in message
        }
        try:
            self._auto_replies.answer(reply_id, headers)
        except Exception as failure:  # the Reply is filed; failing the delivery has it answered on the retry
            logs.event("auto reply failed", level="warning", exc=failure, reply=reply_id)
            raise

    # --- reading --------------------------------------------------------------------------------

    _ROW = (
        "SELECT r.*, h.name AS household_name, h.default_side AS household_side, iu.name AS inviter_name,"
        " ru.name AS resolver_name"
        " FROM replies r LEFT JOIN households h ON h.id = r.household_id"
        " LEFT JOIN users iu ON iu.id = h.proposer_id LEFT JOIN users ru ON ru.id = r.resolved_by"
    )

    def list(self, state: str | None = None, match: str | None = None) -> dict:
        """The Inbox: Unread first, then newest. Not a reply is left out unless asked for by state."""
        where, params = ["TRUE"], {}
        if state is not None:
            where.append("r.state = :state")
            params["state"] = state
        else:
            where.append("r.state <> 'not_a_reply'")
        if match == "matched":
            where.append("r.match = 'matched'")
        elif match == "unmatched":
            where.append("r.match <> 'matched'")
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(f"{self._ROW} WHERE {' AND '.join(where)} ORDER BY (r.state = 'unread') DESC, r.received_at DESC, r.id"),
                params,
            ).all()
            counts = conn.execute(
                sa.text(
                    "SELECT count(*) AS all, count(*) FILTER (WHERE state = 'unread') AS unread,"
                    " count(*) FILTER (WHERE state = 'resolved') AS resolved,"
                    " count(*) FILTER (WHERE match = 'matched') AS matched,"
                    " count(*) FILTER (WHERE match <> 'matched') AS unmatched"
                    " FROM replies WHERE state <> 'not_a_reply'"
                )
            ).one()
            # With a Gmail Sending Account new replies land in that inbox and get no Auto-Reply.
            gmail_inbox = conn.execute(
                sa.text("SELECT gmail_address FROM sending_account_settings WHERE id = 1 AND chosen_account = 'gmail'")
            ).scalar()
        return {"replies": [self._row(r) for r in rows], "counts": dict(counts._mapping), "gmail_inbox": gmail_inbox}

    def read(self, reply_id: uuid.UUID, viewer_reaches: Callable[[uuid.UUID], bool], mark_read: bool = True) -> dict | None:
        """One Reply, whole. Opening an Unread one marks it Read."""
        if mark_read:
            with self._engine.begin() as conn:
                changed = conn.execute(
                    sa.text("UPDATE replies SET state = 'read' WHERE id = :id AND state = 'unread' RETURNING id"), {"id": reply_id}
                ).scalar()
            if changed is not None:
                logs.event("reply opened", reply=reply_id, state="read")
        return self._view(reply_id, viewer_reaches)

    def resolve(self, reply_id: uuid.UUID, actor_id: uuid.UUID, viewer_reaches: Callable[[uuid.UUID], bool]) -> dict | None:
        return self._set_state(
            reply_id, viewer_reaches,
            "UPDATE replies SET state = 'resolved', resolved_by = :actor, resolved_at = :now WHERE id = :id RETURNING id",
            {"actor": actor_id, "now": self._clock()}, "resolved", actor_id,
        )

    def unresolve(self, reply_id: uuid.UUID, actor_id: uuid.UUID, viewer_reaches: Callable[[uuid.UUID], bool]) -> dict | None:
        return self._set_state(
            reply_id, viewer_reaches,
            "UPDATE replies SET state = 'unread', resolved_by = NULL, resolved_at = NULL WHERE id = :id RETURNING id",
            {}, "unread", actor_id,
        )

    def summary(self) -> dict:
        """For the Inbox badge and the Planning Digest (Spec 6b.1): counts and a date, no personal data."""
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT count(*) FILTER (WHERE state = 'unread') AS unread,"
                    " count(*) FILTER (WHERE match <> 'matched' AND household_id IS NULL AND state IN ('unread', 'read')) AS unmatched,"
                    " min(received_at) FILTER (WHERE match <> 'matched' AND household_id IS NULL AND state IN ('unread', 'read'))"
                    " AS oldest_unmatched_at FROM replies"
                )
            ).one()
        return {"unread": row.unread, "unmatched": row.unmatched, "oldest_unmatched_at": _iso(row.oldest_unmatched_at)}

    # --- internals ------------------------------------------------------------------------------

    def _keep_attachments(self, reply_id: uuid.UUID, found: list[tuple[str, str, bytes]]) -> tuple[int, int]:
        """Store what may be kept, list the rest. (stored, listed only) by this call: nothing when
        the Reply's attachments are recorded already. Each has the same id and key every time, so
        a retry writes over what a failed run stored."""
        if not found:
            return 0, 0
        with self._engine.connect() as conn:
            done = conn.execute(sa.text("SELECT 1 FROM reply_attachments WHERE reply_id = :id LIMIT 1"), {"id": reply_id}).scalar()
        if done:
            return 0, 0
        stored = 0
        rows = []
        for position, (name, content_type, data) in enumerate(found):
            attachment_id = uuid.uuid5(reply_id, str(position))
            key = None
            if self._storage is not None and stored < ATTACHMENTS_KEPT and _keepable(content_type, len(data)):
                key = f"{ATTACHMENT_PREFIX}{reply_id}/{attachment_id}"
                self._storage.put("private", key, data, content_type)
                stored += 1
            rows.append({
                "id": attachment_id, "reply": reply_id, "position": position, "key": key, "name": name,
                "type": content_type, "size": len(data),
            })
        if rows:  # all or none, after every `put`
            with self._engine.begin() as conn:
                conn.execute(
                    sa.text(
                        "INSERT INTO reply_attachments (id, reply_id, position, object_key, file_name, content_type, size)"
                        " VALUES (:id, :reply, :position, :key, :name, :type, :size) ON CONFLICT DO NOTHING"
                    ),
                    rows,
                )
        return stored, len(rows) - stored

    def _attachment_views(self, conn, reply_id: uuid.UUID) -> list[dict]:
        rows = conn.execute(
            sa.text("SELECT * FROM reply_attachments WHERE reply_id = :id ORDER BY position"), {"id": reply_id}
        ).all()
        return [
            {
                "id": str(r.id), "file_name": r.file_name, "content_type": r.content_type, "size": r.size,
                "stored": r.object_key is not None,
                "url": self._storage.link("private", r.object_key, expires_in=LINK_SECONDS)
                if r.object_key is not None and self._storage is not None else None,
            }
            for r in rows
        ]

    def _set_state(self, reply_id, viewer_reaches, sql: str, params: dict, state: str, actor_id) -> dict | None:
        with self._engine.begin() as conn:
            changed = conn.execute(sa.text(sql), {"id": reply_id, **params}).scalar()
        if changed is None:
            return None
        logs.event("reply state changed", reply=reply_id, state=state, by=actor_id)
        return self._view(reply_id, viewer_reaches)

    def _view(self, reply_id: uuid.UUID, viewer_reaches: Callable[[uuid.UUID], bool]) -> dict | None:
        with self._engine.connect() as conn:
            row = conn.execute(sa.text(f"{self._ROW} WHERE r.id = :id"), {"id": reply_id}).one_or_none()
            attachments = self._attachment_views(conn, reply_id) if row is not None else []
        if row is None:
            return None
        view = self._row(row)
        if view["household"] is not None and viewer_reaches(row.household_id):
            view["household"] = {"id": str(row.household_id), **view["household"]}
        view.update(
            text=row.text, truncated=row.text_truncated, sent_at=_iso(row.sent_at),
            message_id=row.message_id, in_reply_to=row.in_reply_to,
            verdicts={"spam": row.spam_verdict, "spf": row.spf_verdict, "dkim": row.dkim_verdict, "dmarc": row.dmarc_verdict},
            resolved_by={"id": str(row.resolved_by), "name": row.resolver_name} if row.resolved_by else None,
            resolved_at=_iso(row.resolved_at), attachments=attachments,
        )
        return view

    @staticmethod
    def _row(row) -> dict:
        """A list row: never the Household's id (the view adds it for a caller who reaches it)."""
        household = (
            {"name": row.household_name, "side": row.household_side, "inviter": row.inviter_name}
            if row.household_id is not None else None
        )
        return {
            "id": str(row.id), "received_at": _iso(row.received_at), "from": row.from_address, "subject": row.subject,
            "match": row.match, "state": row.state, "household": household,
        }
