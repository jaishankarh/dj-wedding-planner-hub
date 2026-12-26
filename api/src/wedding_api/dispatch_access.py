"""Who sees Invitation status on the lists (Spec 4.4, #214): holders of Send to Circle, for the
Households within their reach. Its own small module so the Circle and Households routes share one rule."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

from .access import Reach
from .route_policy import FORBIDDEN_BODY, refuse

NEEDS = "send_to_circle"
STATUSES = ("not_sent", "some_sent", "queued", "sent", "delivered", "bounced")
# The lists also take `to_send`: not sent, or someone left to reach (My Circle's "still to send").
LIST_FILTERS = (*STATUSES, "to_send")


def status_access(request: Request, actor, wanted: str | None) -> tuple[Reach | None, JSONResponse | None]:
    """(the reach to show Invitation status for, or None without the Permission; a refusal, if any).
    `wanted` is the list's status filter: an unknown one is 422, and filtering needs the Permission."""
    if wanted is not None and wanted not in LIST_FILTERS:
        return None, JSONResponse(
            {"error": "invalid_request", "fields": {"invitation_status": "invalid_invitation_status"}}, status_code=422
        )
    access = request.app.state.access
    if access.may(actor, NEEDS):
        return access.reach(actor, NEEDS), None
    if wanted is not None:
        refuse(request, actor, NEEDS)
        return None, JSONResponse(FORBIDDEN_BODY, status_code=403)
    return None, None
