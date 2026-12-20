"""Client error reports (Spec 0.2, ticket #149): `POST /api/client-errors`.

The web app reports uncaught errors, unhandled promise rejections and CSP violations here, so a
screen that breaks on a relative's phone leaves a trace. Public (in the route policy's `PUBLIC`
list): Guests and signed-out screens report too. It never reads anything back.

The body is allow-listed: `kind`, `app`, `screen` (a name from the web app's route table,
`web/src/screens.json`), `release`, `request_id` (the last API call's), `error_type` and at most
20 `frames` of `file`, `line` and `column` in the app's own bundle. Messages, addresses, queries
and anything typed are never accepted: unknown fields are dropped, a screen or error type outside
the allow-lists becomes `unknown` / `Other`, frames outside the bundle are dropped.

Answers: `204` with no body; `429` over the limit (per client address, default 30 a minute,
counted in `client_error_hits` like code request hits, only an HMAC of the address stored);
`413` over 8 KB; `422` when malformed, never echoing the input. Each accepted report is one
`client error` line at error level, written as the `web` component under the report's Release and
request ID, so Logs Insights finds it beside the API lines of the call that failed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError, field_validator

from . import logs
from .auth import client_address

PATH = "/api/client-errors"
MAX_BODY_BYTES = 8 * 1024
MAX_FRAMES = 20
RATE_WINDOW = timedelta(minutes=1)
REPORTS_PER_MINUTE = 30

# The web app's route table (web/src/screens.json); a test keeps the two the same.
SCREENS = frozenset({"home", "sign-in", "status", "people", "my-access", "rsvp-access", "id-proofs", "unknown"})

# JavaScript's own error types and the DOMException names a browser throws, plus the effective
# directives a CSP violation names. Anything else is logged as `Other` (an app's own class name
# could be anything, so it isn't trusted).
ERROR_TYPES = frozenset(
    {
        "Error", "TypeError", "RangeError", "ReferenceError", "SyntaxError", "URIError", "EvalError",
        "AggregateError", "DOMException", "AbortError", "NotAllowedError", "NotFoundError", "NotSupportedError",
        "NetworkError", "SecurityError", "QuotaExceededError", "InvalidStateError", "DataCloneError",
        "TimeoutError", "NonError", "ApiError",
        # CSP effective directives (kind csp_violation):
        "default-src", "script-src", "script-src-elem", "script-src-attr", "style-src", "style-src-elem",
        "style-src-attr", "img-src", "font-src", "connect-src", "media-src", "object-src", "frame-src",
        "child-src", "worker-src", "manifest-src", "base-uri", "form-action", "frame-ancestors",
        "trusted-types", "require-trusted-types-for",
    }
)
OTHER_ERROR_TYPE = "Other"

# A file in the app's own bundle: `assets/index-B3kZ9aQx.js` when built, `src/App.tsx` in dev.
_OWN_FILE = re.compile(r"^(?!.*\.\.)(assets|src)/[A-Za-z0-9_][A-Za-z0-9_./-]{0,190}\.(js|mjs|jsx|ts|tsx)$")
_RELEASE = re.compile(r"^([0-9a-f]{7,40}|[a-z][a-z0-9._-]{0,39})$")

logs.register_field("kind", "enum")
logs.register_field("app", "enum")
logs.register_field("screen", "enum")


class Frame(BaseModel):
    model_config = ConfigDict(extra="ignore")
    file: str = Field(max_length=256)
    line: StrictInt = Field(ge=0, le=10**8)
    column: StrictInt = Field(ge=0, le=10**8)


class Report(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["error", "unhandled_rejection", "csp_violation"]  # `sync_failure` arrives with Spec 8.2
    app: Literal["web"]  # `coordinator` arrives with the Coordinator app
    screen: str = Field(max_length=64)
    release: str = Field(max_length=40)
    request_id: str | None = None
    error_type: str = Field(max_length=64)
    frames: list[Frame] = Field(default_factory=list, max_length=MAX_FRAMES)

    @field_validator("release")
    @classmethod
    def _release_shape(cls, value: str) -> str:
        if not _RELEASE.fullmatch(value):
            raise ValueError("not a Release")
        return value

    @field_validator("request_id")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        return None if value is None else str(uuid.UUID(value))


class ReportLimiter:
    """Counts reports per client address in `client_error_hits`; only an HMAC of the address is kept."""

    def __init__(self, engine: sa.Engine, key: str, clock: Callable[[], datetime], per_minute: int = REPORTS_PER_MINUTE):
        self._engine = engine
        self._key = key.encode()
        self._clock = clock
        self._limit = per_minute

    def allow(self, address: str) -> bool:
        now = self._clock()
        key_hash = hmac.new(self._key, f"client-errors\n{address}".encode(), hashlib.sha256).hexdigest()
        with self._engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM client_error_hits WHERE hit_at <= :old"), {"old": now - RATE_WINDOW})
            conn.execute(sa.text("INSERT INTO client_error_hits (key_hash, hit_at) VALUES (:k, :t)"), {"k": key_hash, "t": now})
            count = conn.execute(
                sa.text("SELECT count(*) FROM client_error_hits WHERE key_hash = :k"), {"k": key_hash}
            ).scalar_one()
        return count <= self._limit


def _refuse(status: int, error: str) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status)


def client_errors_router(limiter: ReportLimiter) -> APIRouter:
    router = APIRouter()

    @router.post(PATH, status_code=204)
    async def client_error(request: Request):
        if not await run_in_threadpool(limiter.allow, client_address(request)):
            return _refuse(429, "rate_limited")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
            return _refuse(413, "too_large")
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY_BYTES:
                return _refuse(413, "too_large")
        try:
            report = Report.model_validate(json.loads(raw))
        except (ValueError, ValidationError):  # json errors are ValueErrors; neither is echoed
            return _refuse(422, "invalid_request")

        frames = [f.model_dump() for f in report.frames if _OWN_FILE.fullmatch(f.file)]
        error = logs.ReportedError(
            type=report.error_type if report.error_type in ERROR_TYPES else OTHER_ERROR_TYPE, frames=frames
        )
        request_id = report.request_id or logs.current_request_id()
        with logs.request_context(request_id), logs.reported_context(component=report.app, release=report.release):
            logs.event(
                "client error",
                level="error",
                exc=error,
                kind=report.kind,
                app=report.app,
                screen=report.screen if report.screen in SCREENS else "unknown",
            )
        return Response(status_code=204)

    return router
