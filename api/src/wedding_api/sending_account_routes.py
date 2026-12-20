"""Settings → Email: the Sending Account routes (Spec 4.5, #183). The rules live in `sending_account.py`."""

from __future__ import annotations

import sqlalchemy as sa
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import logs
from .route_policy import require
from .sending_account import SendingAccount, SendingAccountError
from .settings import Settings


class Choice(BaseModel):
    model_config = {"strict": True}

    account: str


def wedding_domain_configured(settings: Settings) -> bool:
    """The Wedding domain can send once a real domain is set (the stack writes `email.invalid` until then)."""
    return settings.app_env == "dev" or bool(settings.email_from_domain and not settings.email_from_domain.endswith(".invalid"))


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

    return router
