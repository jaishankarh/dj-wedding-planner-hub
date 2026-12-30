"""One log line per Headcount suggestion asked for (Spec 6c.1, #310; ADR-021).

The provider, the outcome (`ok`, `unavailable`), why, whether it came from the cache and the time
taken: never the prompt, the aggregates, the number or the explanation.
"""

from __future__ import annotations

import time

from .. import logs
from . import HeadcountUnavailable

logs.register_field("cache_hit", "boolean")


class LoggedHeadcountEstimator:
    def __init__(self, inner):
        self.inner = inner
        self.provider = inner.provider

    def suggest(self, aggregates: dict):
        started = time.monotonic()
        found = self.inner.suggest(aggregates)
        took = (time.monotonic() - started) * 1000
        if isinstance(found, HeadcountUnavailable):
            level = "info" if found.reason == "not_set_up" else "warning"
            logs.event(
                "headcount estimate", level=level, provider=self.provider, outcome="unavailable",
                error_kind=found.reason, cache_hit=False, duration_ms=took,
            )
        else:
            logs.event(
                "headcount estimate", provider=self.provider, outcome="ok", cache_hit=found.cached, duration_ms=took,
            )
        return found
