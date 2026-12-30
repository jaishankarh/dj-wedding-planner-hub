"""Client error reports (Spec 0.2, ticket #149, as changed by the builder on 2026-12-20): `POST /api/client-errors`.

The web app reports uncaught errors, unhandled promise rejections and CSP violations here, so a
screen that breaks on a relative's phone leaves a trace detailed enough to fix it. Public (in the
route policy's `PUBLIC` list): Guests and signed-out screens report too. It never reads anything back.

The body is allow-listed: `kind`, `app`, `screen` (a name from the web app's route table,
`web/src/screens.json`), `path` (the address's path), `release`, `request_id` (the last API call's),
`error_type`, `message`, `browser`, `os` and at most 50 `frames` (`file`, `line`, `column`,
`function`; the app's own and third-party). Unknown fields are dropped, so form values and page
text have nowhere to go. The logging module scrubs what is kept (ADR-021, amended 2026-12-20): the
message through the pattern net (emails, phones, digit runs, tokens) then cut to 1,000 characters;
the path and frame files with their query string and `#` fragment cut (Magic Link tokens and
search text live there) before the net.

Answers: `204` with no body; `429` over the limit (per client address, default 30 a minute,
counted in `client_error_hits` like code request hits, only an HMAC of the address stored);
`413` over 16 KB; `422` when malformed, never echoing the input. Each accepted report is one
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
MAX_BODY_BYTES = 16 * 1024
MAX_FRAMES = logs.REPORTED_MAX_FRAMES
RATE_WINDOW = timedelta(minutes=1)
REPORTS_PER_MINUTE = 30

# The web app's route table (web/src/screens.json); a test keeps the two the same.
SCREENS = frozenset({"home", "sign-in", "privacy", "status", "people", "my-access", "rsvp-access", "rsvp-summary", "id-proofs", "settings", "settings-email", "settings-headcounts", "overrides", "link-household", "link-guest", "setup", "ceremony-kinds", "ceremonies", "schedule-changes", "households", "proposals", "acceptance-queue", "quota-usage", "deletion-requests", "circle", "imports", "triage", "this-phone", "bulk-send", "send-run", "sending-progress", "sending-progress-households", "translations", "guest-text", "hot-periods", "invitation-message", "places", "hotels", "vendors", "vehicle-types", "unknown", "help-number", "card-qr", "health-notes", "health-note-views"})
_RELEASE = re.compile(r"^([0-9a-f]{7,40}|[a-z][a-z0-9._-]{0,39})$")

logs.register_field("kind", "enum")
logs.register_field("app", "enum")
logs.register_field("screen", "enum")
logs.register_field("path", "reported_path")
logs.register_field("message", "reported_message")
logs.register_field("browser", "reported_label")
logs.register_field("os", "reported_label")


class Frame(BaseModel):
    model_config = ConfigDict(extra="ignore")
    file: str = Field(max_length=2048)
    line: StrictInt = Field(ge=0, le=10**8)
    column: StrictInt = Field(ge=0, le=10**8)
    function: str | None = Field(default=None, max_length=200)


class Report(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["error", "unhandled_rejection", "csp_violation"]  # `sync_failure` arrives with Spec 8.2
    app: Literal["web"]  # `coordinator` arrives with the Coordinator app
    screen: str = Field(max_length=64)
    path: str = Field(default="", max_length=2048)
    release: str = Field(max_length=40)
    request_id: str | None = None
    error_type: str = Field(max_length=64)
    message: str = Field(default="", max_length=MAX_BODY_BYTES)
    browser: str = Field(default="", max_length=100)
    os: str = Field(default="", max_length=100)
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
    """Counts requests per client address a minute in `client_error_hits`; only an HMAC of the purpose
    and address is kept. Also counts reads of the public Help Number (#273), under its own purpose."""

    def __init__(
        self, engine: sa.Engine, key: str, clock: Callable[[], datetime], per_minute: int = REPORTS_PER_MINUTE,
        purpose: str = "client-errors",
    ):
        self._engine = engine
        self._purpose = purpose  # each purpose counts separately (its own HMAC), e.g. "help-number" (#273)
        self._key = key.encode()
        self._clock = clock
        self._limit = per_minute

    def allow(self, address: str) -> bool:
        now = self._clock()
        key_hash = hmac.new(self._key, f"{self._purpose}\n{address}".encode(), hashlib.sha256).hexdigest()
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

        error = logs.ReportedError(type=report.error_type, frames=[f.model_dump(exclude_none=True) for f in report.frames])
        request_id = report.request_id or logs.current_request_id()
        with logs.request_context(request_id), logs.reported_context(component=report.app, release=report.release):
            logs.event(
                "client error",
                level="error",
                exc=error,
                kind=report.kind,
                app=report.app,
                screen=report.screen if report.screen in SCREENS else "unknown",
                path=report.path,
                message=report.message,
                browser=report.browser,
                os=report.os,
            )
        return Response(status_code=204)

    return router
