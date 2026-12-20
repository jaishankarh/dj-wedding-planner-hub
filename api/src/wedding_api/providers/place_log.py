"""Logging around any place search provider (ADR-021). One line per call: the call, its outcome, and for
a search the number of suggestions. Never the search text, a place ref or ID, an address, a pin, the key
or the provider's words: those are personal data (Spec 6.1)."""

from __future__ import annotations

from .. import logs
from . import PlaceNotFound, PlaceSearch, PlaceSearchUnavailable


class LoggingPlaceSearch:
    def __init__(self, inner: PlaceSearch):
        self._inner = inner

    @property
    def provider(self) -> str:
        return self._inner.provider  # type: ignore[attr-defined]

    def __getattr__(self, name):  # the fake's test hooks (fail_refresh, restore_refresh)
        return getattr(self._inner, name)

    def suggest(self, text, session, near_city=None):
        return self._logged("suggest", lambda: self._inner.suggest(text, session, near_city), count=len)

    def details(self, place_ref, session):
        return self._logged("details", lambda: self._inner.details(place_ref, session))

    def refresh(self, google_place_id):
        return self._logged("refresh", lambda: self._inner.refresh(google_place_id))

    def _logged(self, kind, call, count=None):
        try:
            result = call()
        except PlaceNotFound:
            logs.event("place search", kind=kind, outcome="not_found")
            raise
        except PlaceSearchUnavailable as failure:
            logs.event("place search", level="warning", kind=kind, outcome="unavailable", result=failure.code, **({"status": failure.status} if failure.status else {}))
            raise
        logs.event("place search", kind=kind, outcome="ok", **({"count": count(result)} if count else {}))
        return result
