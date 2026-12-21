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

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote, urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import logs
from . import docs_pass
from . import one_time_codes as codes
from .one_time_codes import OneTimeCodes
from .sending_account import PlainMessage, SendingAccount
from .settings import Settings
from .staff_sessions import SESSION_LIFE, Sessions, SignedInUser, device_label


COOKIE = "__Host-session"
PURPOSE = "staff-sign-in"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class CodeRequest(BaseModel):
    email: str = Field(max_length=320)


class VerifyRequest(BaseModel):
    email: str = Field(max_length=320)
    code: str = Field(max_length=32)


# Attributes the session cookie is set and cleared with; one place so they can't drift.
COOKIE_ATTRIBUTES = {"path": "/", "secure": True, "httponly": True, "samesite": "lax"}


class NotSignedIn(Exception):
    """Raised by the `signed_in_user` dependency; the app answers it with a bare 401."""


def not_signed_in_response(request: Request, exc: NotSignedIn) -> Response:
    return Response(status_code=401)


def public_user(user) -> dict[str, str]:
    """The only user fields the API shows (verify and who-am-I)."""
    return {"id": str(user.id), "name": user.name, "email": user.email, "role": user.role}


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


def auth_router(
    engine: sa.Engine,
    one_time_codes: OneTimeCodes,
    sessions: Sessions,
    sending: SendingAccount,
    settings: Settings | None = None,
    clock: Callable[[], datetime] | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/auth")

    def find_active_user(address: str):
        with engine.connect() as conn:
            return conn.execute(
                sa.text("SELECT id, name, email, role FROM users WHERE lower(email) = :e AND active"),
                {"e": address},
            ).one_or_none()

    def current_user(request: Request) -> SignedInUser | None:
        return sessions.resolve(request.cookies.get(COOKIE))

    def signed_in_user(request: Request) -> SignedInUser:
        user = current_user(request)
        if user is None:
            raise NotSignedIn
        return user

    @router.post("/code")
    def request_code(body: CodeRequest, request: Request):
        address = normalise_email(body.email)
        if not one_time_codes.allow_request(address, client_address(request)):
            return JSONResponse({"error": "rate_limited"}, status_code=429)
        user = find_active_user(address)
        if user is not None:
            code = one_time_codes.issue(PURPOSE, str(user.id))
            record = sending.submit(
                "codes",
                user.email,
                PlainMessage(
                    "Your sign-in code",
                    f"Your sign-in code is {code}\n\n"
                    "It works once and expires in 10 minutes.\n"
                    "If you didn't ask for it, ignore this email.\n",
                ),
                "code",
                "sign_in_code",
            )
            if record.sent:
                logs.event("sign-in code sent", user=user.id)
            else:
                # The caller must not learn whether this address has an account.
                logs.event("sign-in code not sent", level="warning", user=user.id)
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
        response = JSONResponse(public_user(user))
        response.set_cookie(COOKIE, token, max_age=int(SESSION_LIFE.total_seconds()), **COOKIE_ATTRIBUTES)
        logs.event("signed in", user=user.id)
        return response

    @router.get("/me")
    def me(user: SignedInUser = Depends(signed_in_user)):
        return public_user(user)

    @router.post("/sign-out")
    def sign_out(user: SignedInUser = Depends(signed_in_user)):
        sessions.end(user.session_id)
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, **COOKIE_ATTRIBUTES)
        logs.event("signed out", user=user.id)
        return response

    @router.get("/sessions")
    def my_sessions(user: SignedInUser = Depends(signed_in_user)):
        return {"sessions": sessions.list_for_user(user.id, current=user.session_id)}

    @router.post("/sign-out-others")
    def sign_out_others(user: SignedInUser = Depends(signed_in_user)):
        ended = sessions.end_all(user.id, keep=user.session_id, reason="signed-out-others")
        logs.event("signed out other devices", user=user.id, count=ended)
        return {"ended": ended}

    if settings is not None and settings.docs_pass_key and settings.docs_origin:
        now = clock or utcnow

        @router.get("/docs-pass")
        def docs_pass_endpoint(request: Request, next: str | None = None):
            """Issue a 15-minute Docs Pass from the live session and send the reader to the page they wanted."""
            wanted = docs_pass.wanted_page(next, settings.docs_origin)
            user = current_user(request)
            if user is None:
                # Sign in, then come straight back here. Only a path on this app is ever put in `next`.
                here = "/api/auth/docs-pass?next=" + quote(wanted.removeprefix(settings.docs_origin) or "/", safe="")
                return RedirectResponse("/sign-in?next=" + quote(here, safe=""), status_code=302)
            expires = int(now().timestamp()) + docs_pass.PASS_LIFE_SECONDS
            token = docs_pass.sign(
                str(user.id),
                docs_pass.docs_area(request.app.state.access.effective_permissions(user)),
                expires,
                settings.docs_pass_key,
                settings.app_env,
            )
            response = RedirectResponse(wanted, status_code=302)
            response.set_cookie(
                docs_pass.cookie_name(settings.app_env),
                token,
                max_age=docs_pass.PASS_LIFE_SECONDS,
                path="/",
                domain=settings.docs_cookie_domain,
                secure=True,
                httponly=True,
                samesite="lax",
            )
            logs.event("docs pass issued", user=user.id)
            return response

    return router


def utcnow() -> datetime:
    return datetime.now(UTC)
