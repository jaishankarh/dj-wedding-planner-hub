"""One log line per Headcount suggestion asked for (Spec 6c.1, #310; ADR-021).

The provider, the outcome (`ok`, `unavailable`), why, whether it came from the cache or from outside
India, and the time taken: never the prompt, the aggregates, the number or the explanation.
"""

from __future__ import annotations

import time

from .. import logs
from . import HeadcountUnavailable

logs.register_field("cache_hit", "boolean")
logs.register_field("outside_india", "boolean")


class LoggedHeadcountEstimator:
    def __init__(self, inner):
        self.inner = inner
        self.provider = inner.provider

    def suggest(self, aggregates: dict, allow_fallback: bool = False):
        started = time.monotonic()
        found = self.inner.suggest(aggregates, allow_fallback)
        took = (time.monotonic() - started) * 1000
        if isinstance(found, HeadcountUnavailable):
            level = "info" if found.reason == "not_set_up" else "warning"
            logs.event(
                "headcount estimate", level=level, provider=self.provider, outcome="unavailable",
                error_kind=found.reason, cache_hit=False, outside_india=False, duration_ms=took,
            )
        else:
            why = {"error_kind": found.fell_back_from} if found.fell_back_from else {}
            logs.event(
                "headcount estimate", provider=self.provider, outcome="ok", cache_hit=found.cached,
                outside_india=found.outside_india, duration_ms=took, **why,
            )
        return found
