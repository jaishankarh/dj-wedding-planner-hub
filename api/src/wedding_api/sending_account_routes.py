"""Settings → Email: the Sending Account routes (Spec 4.5, #183). The rules live in `sending_account.py`."""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import logs
from .route_policy import require
from .sending_account import SendingAccount, SendingAccountError
from .settings import Settings


class Connect(BaseModel):
    model_config = {"strict": True}

    address: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Choice(BaseModel):
    model_config = {"strict": True}

    account: str


def wedding_domain_configured(settings: Settings) -> bool:
    """The Wedding domain can send once a real domain is set (the stack writes `email.invalid` until then)."""
    return settings.app_env == "dev" or bool(settings.email_from_domain and not settings.email_from_domain.endswith(".invalid"))


CALLBACK = "/api/settings/sending-account/gmail/callback"


def sending_account_router(engine: sa.Engine, sending: SendingAccount, settings: Settings) -> APIRouter:
    router = APIRouter()
    ready = wedding_domain_configured(settings)

    @router.get("/api/settings/sending-account")
    def read(actor=require("manage_settings")):
        with engine.connect() as conn:
            return sending.overview(conn, ready)

    @router.put("/api/settings/sending-account")
    def choose(body: Choice, actor=require("manage_settings")):
        try:
            with engine.begin() as conn:
                sending.choose(conn, body.account, actor)
                result = sending.overview(conn, ready)
        except SendingAccountError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        logs.event("sending account chosen", account=body.account, by=actor.id)
        return result

    def callback_address(request: Request) -> str:
        return f"{(settings.app_origin or str(request.base_url).rstrip('/'))}{CALLBACK}"

    @router.post("/api/settings/sending-account/gmail/connect")
    def connect(body: Connect, request: Request, actor=require("manage_settings")):
        try:
            url = sending.begin_connect(body.address, actor, callback_address(request))
        except SendingAccountError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        return {"authorization_url": url}

    @router.get(CALLBACK)
    def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None, actor=require("manage_settings")):
        outcome = sending.finish_connect(state, code, error is not None, actor, callback_address(request))
        return RedirectResponse(f"/settings/email?gmail={outcome}", status_code=303, headers={"Cache-Control": "no-store"})

    @router.delete("/api/settings/sending-account/gmail")
    def disconnect(actor=require("manage_settings")):
        try:
            with engine.begin() as conn:
                sending.disconnect(conn, actor)
                result = sending.overview(conn, ready)
        except SendingAccountError as error:
            return JSONResponse({"error": error.code}, status_code=error.status)
        return result

    return router
