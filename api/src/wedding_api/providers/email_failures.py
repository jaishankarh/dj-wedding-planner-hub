"""A failed email send is one `email send failed` line (Spec 0.2, #151).

`FailureLoggingEmailSender` wraps the real sender (the registry applies it to SES, and to
any later real adapter such as Gmail, ADR-029) and, when the send raises, writes the line
the Error Alarm "failed email sends" counts, then raises the same error again so callers
behave as before. The line carries the Email Stream and the exception's type and code
locations, never the address, subject or text. It is a warning, not an error, so the same
failure isn't also counted by the API errors alarm. Staging's allow-list guard wraps this
sender from outside, so a refused recipient (its own `staging email refused` line) is not a
failed send.
"""

from __future__ import annotations

from .. import logs
from . import EmailSender, GrantRefused, SentEmail


class FailureLoggingEmailSender:
    def __init__(self, inner: EmailSender):
        self._inner = inner

    @property
    def provider(self) -> str:
        return self._inner.provider  # type: ignore[attr-defined]

    def send(
        self, stream: str, to: str, subject: str, text: str, html: str | None = None, unsubscribe_line: str | None = None
    ) -> SentEmail:
        try:
            return self._inner.send(stream, to, subject, text, html, unsubscribe_line)
        except GrantRefused:
            raise  # the Sending Account raises this event itself, at most once an hour (sending_account.py)
        except Exception as failure:
            logs.event("email send failed", level="warning", exc=failure, stream=stream)
            raise
