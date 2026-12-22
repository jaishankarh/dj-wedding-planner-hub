"""The one Magic Link check (ADR-024, ADR-030; Spec 0.2, #155).

    links = MagicLinks(engine, settings.link_hash_key, clock)
    token = links.issue(household=hid)                 # a Household Link; raises LookupError if one is live
    token = links.issue(household=hid, guest=gid)      # a Guest Link
    token = links.reissue(household=hid, guest=None)   # revokes the live one (if any), issues a new one
    scope = links.resolve(token)                       # LinkScope, or None (unknown, revoked, malformed)
    links.revoke(scope.link_id, revoked_by=user_id)

Rules:
- a token is 16 random bytes (128 bits) as 22 base64url characters, no padding;
- only an HMAC-SHA-256 of it under the link hash key is stored; the token is returned once, by
  `issue`/`reissue`, and never written anywhere else (not a log line, not the database);
- at most one live link per Household (Household Links) and per Guest (Guest Links); the
  database enforces it too;
- every call reads the database: a revocation applies on the very next request.

Endpoints never call `resolve` themselves: they take `link_scope` (below), which reads the
token from the `X-Link-Token` header only and answers the same 404 for a missing, unknown or
revoked link. Routes that use it are listed in `route_policy.MAGIC_LINK`, and each has an entry
in the cross-Household test catalogue (`api/tests/cross_household.py`).

A route that writes takes `answer_scope` instead: the same check, flagged as an **answer route**, so
one place can refuse answers until the Privacy Notice is accepted (Spec 4.1). `route_policy.answer_routes`
lists them, and a Magic Link write route without the flag fails the inventory unless it is in
`route_policy.NOT_ANSWERS`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from fastapi import Depends, Request, Response
from fastapi.responses import JSONResponse

from . import logs

HOUSEHOLD, GUEST = "household", "guest"
TOKEN_BYTES = 16  # 128 bits (ADR-024's minimum), so links stay short for WhatsApp and SMS
HEADER = "X-Link-Token"
NOT_FOUND_BODY = {"error": "link_not_found"}
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{22}$")


@dataclass(frozen=True)
class LinkScope:
    """What a Magic Link lets a request reach: one Household, or one Guest in it."""

    link_id: uuid.UUID
    kind: str  # HOUSEHOLD | GUEST
    household_id: uuid.UUID
    guest_id: uuid.UUID | None


def new_token() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(TOKEN_BYTES)).rstrip(b"=").decode()


class MagicLinks:
    def __init__(self, engine: sa.Engine | None, key: str, clock: Callable[[], datetime]):
        self._engine = engine
        self._key = key.encode()
        self._clock = clock

    def hash(self, token: str) -> str:
        """The stored form of a token: HMAC-SHA-256 under the link hash key, hex."""
        return hmac.new(self._key, token.encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _live(household: uuid.UUID, guest: uuid.UUID | None) -> tuple[str, dict]:
        if guest is None:
            return "kind = 'household' AND household_id = :h AND revoked_at IS NULL", {"h": household}
        return "kind = 'guest' AND guest_id = :g AND revoked_at IS NULL", {"g": guest}

    def _insert(self, conn, household, guest, issued_by) -> str:
        token = new_token()
        conn.execute(
            sa.text(
                "INSERT INTO magic_links (id, kind, household_id, guest_id, token_hash, issued_at, issued_by)"
                " VALUES (:id, :kind, :h, :g, :hash, :now, :by)"
            ),
            {
                "id": uuid.uuid4(),
                "kind": HOUSEHOLD if guest is None else GUEST,
                "h": household,
                "g": guest,
                "hash": self.hash(token),
                "now": self._clock(),
                "by": issued_by,
            },
        )
        return token

    def issue(self, household: uuid.UUID, guest: uuid.UUID | None = None, issued_by: uuid.UUID | None = None) -> str:
        """A new link; `LookupError` if the Household (or Guest) already has a live one: use `reissue`."""
        where, params = self._live(household, guest)
        with self._engine.begin() as conn:
            if conn.execute(sa.text(f"SELECT 1 FROM magic_links WHERE {where}"), params).first():
                raise LookupError("a live link exists; reissue it instead")
            return self._insert(conn, household, guest, issued_by)

    def reissue(self, household: uuid.UUID, guest: uuid.UUID | None = None, issued_by: uuid.UUID | None = None) -> str:
        """Revokes the live link of this Household (or Guest), if any, and issues a new one, in one transaction."""
        where, params = self._live(household, guest)
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(f"UPDATE magic_links SET revoked_at = :now, revoked_by = :by WHERE {where}"),
                {**params, "now": self._clock(), "by": issued_by},
            )
            return self._insert(conn, household, guest, issued_by)

    def resolve(self, token: str | None) -> LinkScope | None:
        """The live link's scope, or None for a malformed, unknown or revoked token."""
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            return None
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT id, kind, household_id, guest_id FROM magic_links"
                    " WHERE token_hash = :hash AND revoked_at IS NULL"
                ),
                {"hash": self.hash(token)},
            ).one_or_none()
        if row is None:
            return None
        return LinkScope(link_id=row.id, kind=row.kind, household_id=row.household_id, guest_id=row.guest_id)

    def revoke(self, link_id: uuid.UUID, revoked_by: uuid.UUID | None = None) -> bool:
        """Revokes a live link; False if it was already revoked or doesn't exist."""
        with self._engine.begin() as conn:
            changed = conn.execute(
                sa.text("UPDATE magic_links SET revoked_at = :now, revoked_by = :by WHERE id = :id AND revoked_at IS NULL"),
                {"id": link_id, "now": self._clock(), "by": revoked_by},
            ).rowcount
        return changed == 1


# --- The dependency every Magic Link route takes ------------------------------------------


class LinkNotFound(Exception):
    pass


def link_scope(request: Request, response: Response) -> LinkScope:
    """The request's Link Scope, from the `X-Link-Token` header only (never the path or query);
    a missing, malformed, unknown or revoked token is the same 404. Link answers are never cached."""
    scope = request.app.state.links.resolve(request.headers.get(HEADER))
    if scope is None:
        route = request.scope.get("route")
        logs.event("link refused", route=getattr(route, "path", "unmatched"))
        raise LinkNotFound
    response.headers["Cache-Control"] = "no-store"
    return scope


link_scope.is_link_scope = True  # what the route inventory looks for


def answer_scope(scope: LinkScope = Depends(link_scope)) -> LinkScope:
    """`link_scope` for an answer route: every Magic Link route that writes what a Household tells us.
    Spec 4.1's Privacy Notice gate goes here, so no answer route can be added without it."""
    return scope


answer_scope.is_answer_route = True  # what the route inventory looks for


def link_not_found_response(request: Request, exc: LinkNotFound) -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404, headers={"Cache-Control": "no-store"})


# --- Magic Link routes ----------------------------------------------------------------------


def link_router():
    """`GET /api/link`: only the link's kind. The link pages read `GET /api/link/home` (link_home.py)."""
    from fastapi import APIRouter

    router = APIRouter()

    @router.get("/api/link")
    def link(scope: LinkScope = Depends(link_scope)):
        """Only the link's kind: nothing about the Household or Guest."""
        return {"kind": scope.kind}

    return router
