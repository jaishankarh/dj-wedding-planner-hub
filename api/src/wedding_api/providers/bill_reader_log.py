"""One log line per Bill Reading (Spec 7.2, #256; ADR-021): outcome, error kind, counts, timing.

The registry wraps every Bill Reader in `LoggedBillReader`, so the fake and Bedrock log alike. The
line carries only the provider, the outcome (`read`, `unavailable`, `unreadable`), the error's kind,
the number of files and pages, the time taken and the token counts: never anything read from the
bill, the prompt, the answer, a file name or a file's hash.
"""

from __future__ import annotations

import time

from .. import logs
from . import BillReaderUnavailable, BillReading, BillUnreadable

class LoggedBillReader:
    def __init__(self, inner):
        self.inner = inner
        self.provider = inner.provider

    def read(self, files: list[tuple[str, bytes]]) -> BillReading:
        started = time.monotonic()
        common = {"provider": self.provider, "files": len(files)}
        try:
            reading = self.inner.read(files)
        except BillReaderUnavailable as error:
            logs.event("bill reading", level="warning", outcome="unavailable", error_kind=error.kind, **common,
                       duration_ms=(time.monotonic() - started) * 1000)
            raise
        except BillUnreadable as error:
            logs.event("bill reading", level="warning", outcome="unreadable", error_kind=error.kind, **common,
                       duration_ms=(time.monotonic() - started) * 1000)
            raise
        logs.event(
            "bill reading", outcome="read", **common, pages=reading.pages,
            input_tokens=reading.input_tokens, output_tokens=reading.output_tokens,
            duration_ms=(time.monotonic() - started) * 1000,
        )
        return reading
