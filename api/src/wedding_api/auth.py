"""Staff sign-in API (Spec 0.4, #87).

    POST /api/auth/code      ask for a code; the same answer for every address
    POST /api/auth/verify    exchange email + code for a session cookie
    GET  /api/auth/me        who am I (401 with no body when not signed in)
    POST /api/auth/sign-out  end this device's session
    GET  /api/auth/sessions  my signed-in devices (label, signed in, last used)
    POST /api/auth/sign-out-others  end every other device of mine

Nothing here logs or returns an email address, a code or a token; logs carry
event names and ids only (ADR-021). Auth responses are never cached.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import one_time_codes as codes
from .one_time_codes import OneTimeCodes
from .providers import EmailSender
from .staff_sessions import SESSION_LIFE, Sessions, SignedInUser, device_label

log = logging.getLogger("wedding_api.auth")

COOKIE = "__Host-session"
PURPOSE = "staff-sign-in"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class CodeRequest(BaseModel):
    email: str = Field(max_length=320)


class VerifyRequest(BaseModel):
    email: str = Field(max_length=320)
    code: str = Field(max_length=32)


def normalise_email(email: str) -> str:
    return email.strip().lower()


def client_address(request: Request) -> str:
    """The viewer's address as CloudFront reports it; never a spoofable X-Forwarded-For."""
    viewer = request.headers.get("cloudfront-viewer-address")
    if viewer:
        return viewer.rsplit(":", 1)[0]
    return request.client.host if request.client else "unknown"


def origin_allowed(request: Request, app_origin: str | None) -> bool:
    """State-changing requests may carry no Origin, or exactly the app's own."""
    if request.method in SAFE_METHODS:
        return True
    origin = request.headers.get("origin")
    if origin is None:
        return True
    if app_origin:
        return origin.rstrip("/") == app_origin
    return origin != "null" and urlsplit(origin).netloc == request.headers.get("host")


def auth_router(engine: sa.Engine, one_time_codes: OneTimeCodes, sessions: Sessions, email: EmailSender) -> APIRouter:
    router = APIRouter(prefix="/api/auth")

    def find_active_user(address: str):
        with engine.connect() as conn:
            return conn.execute(
                sa.text("SELECT id, name, email, role FROM users WHERE lower(email) = :e AND active"),
                {"e": address},
            ).one_or_none()

    def current_user(request: Request) -> SignedInUser | None:
        return sessions.resolve(request.cookies.get(COOKIE))

    @router.post("/code")
    def request_code(body: CodeRequest, request: Request):
        address = normalise_email(body.email)
        if not one_time_codes.allow_request(address, client_address(request)):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        user = find_active_user(address)
        if user is not None:
            code = one_time_codes.issue(PURPOSE, str(user.id))
            try:
                email.send(
                    "codes",
                    user.email,
                    "Your sign-in code",
                    f"Your sign-in code is {code}\n\n"
                    "It works once and expires in 10 minutes.\n"
                    "If you didn't ask for it, ignore this email.\n",
                )
                log.info("sign-in code sent user=%s", user.id)
            except Exception:
                # The caller must not learn whether this address has an account.
                log.warning("sign-in code not sent user=%s", user.id)
        return {"ok": True}

    @router.post("/verify")
    def verify(body: VerifyRequest, request: Request):
        user = find_active_user(normalise_email(body.email))
        verdict = codes.WRONG
        if user is not None:
            verdict = one_time_codes.verify(PURPOSE, str(user.id), body.code.strip())
        if verdict != codes.OK:
            return JSONResponse({"error": verdict}, status_code=400)
        token, _ = sessions.start(user.id, device_label(request.headers.get("user-agent")))
        response = JSONResponse({"id": str(user.id), "name": user.name, "email": user.email, "role": user.role})
        response.set_cookie(
            COOKIE, token, max_age=int(SESSION_LIFE.total_seconds()), path="/", secure=True, httponly=True, samesite="lax"
        )
        log.info("signed in user=%s", user.id)
        return response

    @router.get("/me")
    def me(user: SignedInUser | None = Depends(current_user)):
        if user is None:
            return Response(status_code=401)
        return {"id": str(user.id), "name": user.name, "email": user.email, "role": user.role}

    @router.post("/sign-out")
    def sign_out(user: SignedInUser | None = Depends(current_user)):
        if user is None:
            return Response(status_code=401)
        sessions.end(user.session_id)
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        log.info("signed out user=%s", user.id)
        return response

    @router.get("/sessions")
    def my_sessions(user: SignedInUser | None = Depends(current_user)):
        if user is None:
            return Response(status_code=401)
        return {"sessions": sessions.list_for_user(user.id, current=user.session_id)}

    @router.post("/sign-out-others")
    def sign_out_others(user: SignedInUser | None = Depends(current_user)):
        if user is None:
            return Response(status_code=401)
        ended = sessions.end_all(user.id, keep=user.session_id, reason="signed-out-others")
        log.info("signed out other devices user=%s count=%d", user.id, ended)
        return {"ended": ended}

    return router


def utcnow() -> datetime:
    return datetime.now(UTC)
