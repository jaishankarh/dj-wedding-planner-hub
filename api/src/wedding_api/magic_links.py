"""The one Magic Link check (ADR-024, ADR-030; Spec 0.2, #155).

    links = MagicLinks(engine, settings.link_hash_key, clock)
    token = links.issue(household=hid)                 # a Household Link; raises LookupError if one is live
    token = links.issue(household=hid, guest=gid)      # a Guest Link
    token = links.reissue(household=hid, guest=None)   # revokes the live one (if any), issues a new one
    scope = links.resolve(token)                       # LinkScope, or None (unknown, revoked, malformed)
    links.revoke(scope.link_id, revoked_by=user_id)
    links.live_on(conn, household_id)                  # its live links: guest_id, issued_at, issued_by
    links.issue_on(conn, hid, guest, user_id)          # `issue` and `reissue` in the caller's transaction
    revoke_on(conn, hid, guest, by=user_id, now=now)   # no key needed: Households revokes with this
    link_address(app_origin, kind, token)              # the address a link is sent or shown as

Staff manage a Household's links through `link_management.py` (Spec 4.3, #205).

Rules:
- a token is 16 random bytes (128 bits) as 22 base64url characters, no padding;
- only an HMAC-SHA-256 of it under the link hash key is stored; the token is returned once, by
  `issue`/`reissue`, and never written anywhere else (not a log line, not the database);
- at most one live link per Household (Household Links) and per Guest (Guest Links); the
  database enforces it too. A link sent in several emails has one random token in each
  (`add_token_on`): all open the same link and all stop when it is revoked;
- every call reads the database: a revocation applies on the very next request.

Endpoints never call `resolve` themselves: they take `link_scope` (below), which reads the
token from the `X-Link-Token` header only and answers the same 404 for a missing, unknown or
revoked link. Routes that use it are listed in `route_policy.MAGIC_LINK`, and each has an entry
in the cross-Household test catalogue (`api/tests/cross_household.py`).

**The privacy gate** (Spec 4.1, #207): a route takes `gated_scope` (reads) or `answer_scope` (writes
what a Household tells us), both of which refuse with `409 privacy_notice_required` until the link's
Privacy Notice Consent is current. Only the routes in `route_policy.PRE_ACCEPTANCE` take plain
`link_scope`. `route_policy.answer_routes` lists the answer routes, and a Magic Link write route
without the flag fails the inventory unless it is in `route_policy.NOT_ANSWERS`.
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
DEV_APP_ORIGIN = "http://127.0.0.1:5173"  # scripts/dev/run.sh


@dataclass(frozen=True)
class LinkScope:
    """What a Magic Link lets a request reach: one Household, or one Guest in it."""

    link_id: uuid.UUID
    kind: str  # HOUSEHOLD | GUEST
    household_id: uuid.UUID
    guest_id: uuid.UUID | None


def new_token() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(TOKEN_BYTES)).rstrip(b"=").decode()


def link_address(app_origin: str | None, kind: str, token: str) -> str:
    """`<origin>/h#<token>` or `/g#<token>` (ADR-030); without `APP_ORIGIN`, the dev web app."""
    return f"{(app_origin or DEV_APP_ORIGIN).rstrip('/')}/{kind[0]}#{token}"


def revoke_on(
    conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None, *, by: uuid.UUID | None, now: datetime,
) -> bool:
    """Revokes the live Household Link (`guest` None) or that Guest's Guest Link, in the caller's
    transaction; False if there was none."""
    which = "kind = 'household'" if guest is None else "kind = 'guest' AND guest_id = :g"
    return bool(conn.execute(
        sa.text(f"UPDATE magic_links SET revoked_at = :now, revoked_by = :by WHERE household_id = :h AND {which} AND revoked_at IS NULL"),
        {"h": household, "g": guest, "now": now, "by": by},
    ).rowcount)


def is_live_on(conn: sa.Connection, link_id: uuid.UUID) -> bool:
    """Whether this link is still live, asked in the caller's transaction: a write that has locked the
    Household's row asks again, as the link may have been revoked since `link_scope` resolved it."""
    return conn.execute(
        sa.text("SELECT 1 FROM magic_links WHERE id = :id AND revoked_at IS NULL"), {"id": link_id}
    ).first() is not None


def log_change(what: str, household: uuid.UUID, guest: uuid.UUID | None, by: uuid.UUID | None) -> None:
    """The one log line of a link `issued`, `reissued` or `revoked`: ids and the kind, never the token."""
    named = {} if guest is None else {"guest": guest}
    if by is not None:  # no User acted: the Auto-Reply issued it
        named["by"] = by
    logs.event(f"link {what}", household=household, kind=HOUSEHOLD if guest is None else GUEST, **named)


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

    def add_token_on(self, conn: sa.Connection, link_id: uuid.UUID) -> str:
        """Another random token for a link, in the caller's transaction, for another message that
        carries it. Only its hash is stored, so no token ever has to be made a second time."""
        token = new_token()
        conn.execute(
            sa.text("INSERT INTO magic_link_tokens (token_hash, link_id, created_at) VALUES (:hash, :link, :now)"),
            {"hash": self.hash(token), "link": link_id, "now": self._clock()},
        )
        return token

    def add_token_to_live_on(self, conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None) -> str | None:
        """Another address for the live link of this Household (or Guest); None where none is live."""
        where, params = self._live(household, guest)
        link_id = conn.execute(sa.text(f"SELECT id FROM magic_links WHERE {where} FOR UPDATE"), params).scalar()
        return None if link_id is None else self.add_token_on(conn, link_id)

    @staticmethod
    def issued_for_on(conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None, label: str) -> list[sa.Row]:
        """The links (`id`, `revoked_at`) made for this send to the Household or that Guest, live ones first."""
        which = "kind = 'household'" if guest is None else "kind = 'guest' AND guest_id = :g"
        return conn.execute(
            sa.text(
                f"SELECT id, revoked_at FROM magic_links WHERE household_id = :h AND {which} AND issued_for = :label"
                " ORDER BY revoked_at IS NOT NULL"
            ),
            {"h": household, "g": guest, "label": label},
        ).all()

    @staticmethod
    def changed_since_on(conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None, since: datetime) -> bool:
        """Whether a link of the Household or that Guest has been issued or revoked after `since`."""
        which = "kind = 'household'" if guest is None else "kind = 'guest' AND guest_id = :g"
        return conn.execute(
            sa.text(f"SELECT 1 FROM magic_links WHERE household_id = :h AND {which} AND (issued_at > :since OR revoked_at > :since)"),
            {"h": household, "g": guest, "since": since},
        ).first() is not None

    def _insert(self, conn, household, guest, issued_by, issued_for: str | None = None) -> str:
        token = new_token()
        conn.execute(
            sa.text(
                "INSERT INTO magic_links (id, kind, household_id, guest_id, token_hash, issued_at, issued_by, issued_for)"
                " VALUES (:id, :kind, :h, :g, :hash, :now, :by, :for)"
            ),
            {
                "id": uuid.uuid4(),
                "kind": HOUSEHOLD if guest is None else GUEST,
                "h": household,
                "g": guest,
                "hash": self.hash(token),
                "now": self._clock(),
                "by": issued_by,
                "for": issued_for,
            },
        )
        return token

    def issue(self, household: uuid.UUID, guest: uuid.UUID | None = None, issued_by: uuid.UUID | None = None) -> str:
        """A new link; `LookupError` if the Household (or Guest) already has a live one: use `reissue`."""
        with self._engine.begin() as conn:
            return self.issue_on(conn, household, guest, issued_by)

    def issue_on(self, conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None, issued_by: uuid.UUID | None) -> str:
        """`issue` in the caller's transaction. A link issued at the same moment elsewhere is an
        `IntegrityError` from the one-live-link index."""
        where, params = self._live(household, guest)
        if conn.execute(sa.text(f"SELECT 1 FROM magic_links WHERE {where}"), params).first():
            raise LookupError("a live link exists; reissue it instead")
        return self._insert(conn, household, guest, issued_by)

    def reissue(self, household: uuid.UUID, guest: uuid.UUID | None = None, issued_by: uuid.UUID | None = None) -> str:
        """Revokes the live link of this Household (or Guest), if any, and issues a new one, in one transaction."""
        with self._engine.begin() as conn:
            return self.reissue_on(conn, household, guest, issued_by)[0]

    def reissue_on(
        self, conn: sa.Connection, household: uuid.UUID, guest: uuid.UUID | None, issued_by: uuid.UUID | None,
        issued_for: str | None = None,
    ) -> tuple[str, bool]:
        """`reissue` in the caller's transaction: the new token, and whether a live link stopped working."""
        replaced = revoke_on(conn, household, guest, by=issued_by, now=self._clock())
        return self._insert(conn, household, guest, issued_by, issued_for), replaced

    @staticmethod
    def live_on(conn: sa.Connection, household: uuid.UUID) -> list[sa.Row]:
        """The Household's live links (`guest_id` None for the Household Link), with who issued each; never a token."""
        return conn.execute(
            sa.text(
                "SELECT l.guest_id, l.issued_at, l.issued_by, u.name AS issued_by_name"
                " FROM magic_links l LEFT JOIN users u ON u.id = l.issued_by"
                " WHERE l.household_id = :h AND l.revoked_at IS NULL"
            ),
            {"h": household},
        ).all()

    def resolve(self, token: str | None) -> LinkScope | None:
        """The live link's scope, or None for a malformed, unknown or revoked token."""
        if not isinstance(token, str) or not _TOKEN.fullmatch(token):
            return None
        with self._engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT id, kind, household_id, guest_id FROM magic_links WHERE revoked_at IS NULL AND id IN ("
                    " SELECT id FROM magic_links WHERE token_hash = :hash"
                    " UNION ALL SELECT link_id FROM magic_link_tokens WHERE token_hash = :hash)"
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


class PrivacyNoticeRequired(Exception):
    def __init__(self, version: int):
        super().__init__(version)
        self.version = version


def gated_scope(request: Request, scope: LinkScope = Depends(link_scope)) -> LinkScope:
    """`link_scope` behind the privacy gate (Spec 4.1, #207): `409 privacy_notice_required` until this
    link's Household (or Guest) has accepted the current Privacy Notice. Every Magic Link route takes
    this (or `answer_scope`) unless it is in `route_policy.PRE_ACCEPTANCE`."""
    needed = request.app.state.privacy_gate(scope)
    if needed is not None:
        route = request.scope.get("route")
        logs.event(
            "privacy notice required", route=getattr(route, "path", "unmatched"),
            household=scope.household_id, version=needed,
        )
        raise PrivacyNoticeRequired(needed)
    return scope


gated_scope.is_privacy_gate = True  # what the route inventory looks for


def answer_scope(scope: LinkScope = Depends(gated_scope)) -> LinkScope:
    """`gated_scope` for an answer route: every Magic Link route that writes what a Household tells us."""
    return scope


answer_scope.is_answer_route = True  # what the route inventory looks for


def link_not_found_response(request: Request, exc: LinkNotFound) -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404, headers={"Cache-Control": "no-store"})


def privacy_notice_required_response(request: Request, exc: PrivacyNoticeRequired) -> JSONResponse:
    return JSONResponse(
        {"error": "privacy_notice_required", "version": exc.version}, status_code=409, headers={"Cache-Control": "no-store"}
    )


# --- Magic Link routes ----------------------------------------------------------------------


def link_router(engine: sa.Engine):
    """`GET /api/link`: only the link's kind, and on a Household Link when its open Deletion Request was
    made (Spec 4.1, #212). The link pages read `GET /api/link/home` (link_home.py)."""
    from fastapi import APIRouter

    router = APIRouter()

    @router.get("/api/link")
    def link(scope: LinkScope = Depends(link_scope)):
        """The link's kind: nothing about the Household or Guest beyond its own request to be deleted."""
        from .deletion_requests import open_requested_at  # here: deletion_requests imports this module

        if scope.kind != HOUSEHOLD:
            return {"kind": scope.kind}
        with engine.connect() as conn:
            asked = open_requested_at(conn, scope.household_id)
        return {"kind": scope.kind} if asked is None else {"kind": scope.kind, "deletion_requested_at": asked.isoformat()}

    return router
