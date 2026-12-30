"""The ops function's `triage-inbound` job (Spec 5.3, #289): SES received a message at a wedding
address, stored it and invoked us; hand each one to the Triage module.

The inbound provider drops what must not be filed here (staging's allow-list), the Triage module
drops virus-positive messages and files each provider message id once, so a retried invocation is
safe. A failure is reported without the exception's text (it could quote the sender or the reply:
ADR-021); the invocation then fails, Lambda retries it and the ops Error Alarm sees it.
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa

from . import logs
from .auto_reply import AutoReplies
from .providers import registry
from .seed import Refused
from .settings import Settings
from .triage import Triage


def run(engine: sa.Engine, settings: Settings, event: dict, auto_replies: AutoReplies | None) -> dict:
    records = [r for r in event.get("Records") or [] if isinstance(r, dict) and r.get("eventSource") == "aws:ses"]
    try:
        inbound = registry.build_inbound(settings)
        triage = Triage(engine, lambda: datetime.now(UTC), registry.build_attachment_storage(settings), auto_replies)
        filed = sum(triage.file(received)["filed"] for received in inbound.from_event(event))
    except Exception as failure:
        logs.event("inbound mail failed", level="warning", exc=failure, count=len(records))
        raise Refused("the received mail could not be filed") from None
    return {"command": "triage-inbound", "result": "filed", "filed": filed, "skipped": len(records) - filed}
