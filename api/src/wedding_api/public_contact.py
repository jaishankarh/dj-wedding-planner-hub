"""The contact address on the public pages (#378): the family mailbox (ADR-017, ADR-024).

    GET /api/public-contact    public (route policy): {email} or {}

It comes from the `FAMILY_MAILBOX` setting (SSM `/wedding/<env>/family-mailbox`), never from the
repository or the database. Dev answers an invented address, since it has no SSM.
"""

from __future__ import annotations

import re

from fastapi import APIRouter

from .settings import Settings

DEV_CONTACT = "family@seed.invalid"
_ADDRESS = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def contact_address(settings: Settings) -> str | None:
    """The family mailbox as shown to the public and in the Privacy Notice, or None."""
    value = settings.family_mailbox or (DEV_CONTACT if settings.app_env == "dev" else None)
    return value if value and _ADDRESS.match(value) else None


def public_contact_router(settings: Settings) -> APIRouter:
    router = APIRouter()
    value = contact_address(settings)
    answer = {"email": value} if value else {}

    @router.get("/api/public-contact")
    def public_contact():
        return answer

    return router
