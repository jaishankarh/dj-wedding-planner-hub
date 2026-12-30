"""The renderers of queued message kinds (Spec 4.5, #189): each turns a message reference into the
subject and text, when the worker hands the email over. Importing this module registers them.

    welcome          id = the new person's User id   the welcome email of a person added by `manage_people`
    invitation_bulk  id = the Invitation Dispatch    a Bulk Run's Invitation (in `bulk_runs.py`)
    deletion_request id = the Deletion Request       the names-free email to the Super Admin (in `deletion_requests.py`)
    invitation_bulk_guest  id = the Invitation Dispatch    the same to one Guest, with their Guest Link
    auto_reply       id = the Reply                  the Auto-Reply (in `auto_reply.py`)
"""

from __future__ import annotations

import sqlalchemy as sa

from . import auto_reply, bulk_runs  # noqa: F401  register their kinds' renderers (and outcomes)
from . import deletion_requests  # noqa: F401  registers the Deletion Request email's renderer
from .people import welcome_text
from .sending_account import PlainMessage, register_renderer


def render_welcome(conn: sa.Connection, ref_id: str, context) -> PlainMessage | None:
    row = conn.execute(sa.text("SELECT name FROM users WHERE id = CAST(:id AS uuid) AND active"), {"id": ref_id}).one_or_none()
    if row is None:
        return None  # the person has gone since: nothing to send
    return PlainMessage("You've been added to the wedding planner", welcome_text(row.name, context.app_origin))


register_renderer("welcome", render_welcome)
