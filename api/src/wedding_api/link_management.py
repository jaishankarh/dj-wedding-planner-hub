"""Staff management of a Household's Magic Links (Spec 4.3, #205), over `magic_links.py`.

    GET  /api/households/{household_id}/links           whether each link is live, issued when and by whom
    POST /api/households/{household_id}/links           {guest_id?} -> 201 {link}; 409 link_exists
    POST /api/households/{household_id}/links/reissue   {guest_id?} -> {link}; the old one stops at once
    POST /api/households/{household_id}/links/revoke    {guest_id?}; 409 no_live_link

Rules:
- every route needs `manage_households` and reaches only the caller's Households (`require_household`);
- without `guest_id` it is the Household Link, with it that Guest's Guest Link;
- a link is **shown once**: only its hash is stored, so the address is in the answer that issues it
  and nowhere else. Getting it again means reissuing (ADR-030);
- a minor never gets a Guest Link (`409 minor_no_guest_link`); `Households` revokes a Guest's link
  when a change makes them a minor or removes them. One left live by a moved first Ceremony or
  changed Age Group settings opens nothing, and is listed as live and can be revoked here;
- an unknown, removed or not accepted Household, or a Guest not live in it, is `404 not_found`;
- each change writes a Household history entry and one log line, ids and enums only, never the token.

**`sendable_link`** is the only way a message gets a link (Specs 4.4, 4.5): see its docstring.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from .households import Households, NotFound
from .magic_links import GUEST, HOUSEHOLD, MagicLinks, link_address, log_change, revoke_on
from .route_policy import parse_uuid, require_household

NEEDS = "manage_households"


class MinorNoGuestLink(Exception):
    pass


class LinkExists(Exception):
    pass


class NoLiveLink(Exception):
    pass


class LinkWithdrawn(Exception):
    """The link this message was to carry has since been revoked or replaced; `code` says which."""

    def __init__(self, code: str):
        self.code = code  # link_revoked | link_replaced
        super().__init__(code)


@dataclass(frozen=True)
class SendableLink:
    address: str
    replaced: bool  # a link sent earlier has just stopped working


def _kind(guest_id: uuid.UUID | None) -> str:
    return HOUSEHOLD if guest_id is None else GUEST


def _record(conn, household_id, guest_id, actor_id, action: str, now: datetime) -> None:
    Households.record_link(conn, household_id, guest_id, actor_id, "app", action, now)


class LinkManagement:
    def __init__(self, engine: sa.Engine, links: MagicLinks, clock: Callable[[], datetime], app_origin: str | None):
        self._engine = engine
        self._links = links
        self._clock = clock
        self._origin = app_origin
        self._households = Households(engine, clock)

    def _household(self, conn, household_id: uuid.UUID) -> dict:
        """The locked Household and its Guests' Age Groups; NotFound unless live and accepted."""
        self._households.lock(conn, household_id)
        return self._households.for_link(conn, household_id)

    def _target(self, conn, household_id, guest_id) -> dict | None:
        """The Guest a request names (None for the Household Link), after locking the Household."""
        household = self._household(conn, household_id)
        if guest_id is None:
            return None
        guest = next((g for g in household["guests"] if g["id"] == guest_id), None)
        if guest is None:
            raise NotFound
        return guest

    def overview(self, household_id: uuid.UUID) -> dict:
        with self._engine.begin() as conn:
            household = self._household(conn, household_id)
            live = {row.guest_id: row for row in self._links.live_on(conn, household_id)}

        def shown(row) -> dict:
            if row is None:
                return {"live": False, "issued_at": None, "issued_by": None}
            by = {"id": str(row.issued_by), "name": row.issued_by_name} if row.issued_by else None
            return {"live": True, "issued_at": row.issued_at.isoformat(), "issued_by": by}

        return {
            "household": shown(live.get(None)),
            "guests": [
                {"guest_id": str(g["id"]), "name": g["name"], "minor": g["age_group"] != "adult", **shown(live.get(g["id"]))}
                for g in household["guests"]
            ],
        }

    def issue(self, household_id: uuid.UUID, guest_id: uuid.UUID | None, actor_id: uuid.UUID) -> str:
        """The address of a new link where none is live; `LinkExists` otherwise."""
        try:
            with self._engine.begin() as conn:
                self._require_adult(self._target(conn, household_id, guest_id))
                token = self._links.issue_on(conn, household_id, guest_id, actor_id)
                _record(conn, household_id, guest_id, actor_id, "link_issued", self._clock())
        except (LookupError, IntegrityError) as exc:  # a live one, or one issued at the same moment
            raise LinkExists from exc
        log_change("issued", household_id, guest_id, actor_id)
        return link_address(self._origin, _kind(guest_id), token)

    def reissue(self, household_id: uuid.UUID, guest_id: uuid.UUID | None, actor_id: uuid.UUID) -> SendableLink:
        """A new link; the live one, if any, stops working at once."""
        try:
            with self._engine.begin() as conn:
                self._require_adult(self._target(conn, household_id, guest_id))
                token, replaced = self._links.reissue_on(conn, household_id, guest_id, actor_id)
                action = "reissued" if replaced else "issued"
                _record(conn, household_id, guest_id, actor_id, f"link_{action}", self._clock())
        except IntegrityError as exc:
            raise LinkExists from exc
        log_change(action, household_id, guest_id, actor_id)
        return SendableLink(link_address(self._origin, _kind(guest_id), token), replaced)

    def sendable_link(
        self, household_id: uuid.UUID, guest_id: uuid.UUID | None = None, *, actor_id: uuid.UUID | None,
        once: str | None = None, since: datetime | None = None, keep_live: bool = False,
    ) -> SendableLink:
        """A link to put in a message now: the Household Link, or `guest_id`'s Guest Link.

        Contract (Specs 4.4, 4.5): under "shown once" no live link's address can be read back, so this
        **issues** one where none is live and otherwise **reissues**, saying so in `replaced`: the
        sender must then warn that the link in earlier messages no longer works. Call it only when
        the message is being made to send, once per message, never for a preview. It writes the
        history entry and log line itself. The caller has already checked `actor_id` may reach this
        Household. Raises `households.NotFound`, `MinorNoGuestLink`, or `LinkExists` (another link
        was issued at the same moment: try again). Never store or log the address.

        With `once` (a label, e.g. a Bulk Run), one link serves every message of that label to this
        Household or Guest, however often each is rendered: the first call replaces the live link and
        each later call answers another address of that same link (a new random token; nothing
        replaced), so a retried or second email never kills one already delivered. `LinkWithdrawn` if
        that link has since been revoked or replaced, or, before the first call, if another link was
        issued or revoked after `since` (when the send was confirmed).

        With `keep_live` (the Auto-Reply, which nobody confirmed and anyone can provoke by writing in),
        nothing is ever replaced: a live link gets another address (a new random token), and only where
        none is live is one issued. `actor_id` is then None."""
        if keep_live:
            with self._engine.begin() as conn:
                self._require_adult(self._target(conn, household_id, guest_id))
                token = self._links.add_token_to_live_on(conn, household_id, guest_id)
                if token is not None:
                    return SendableLink(link_address(self._origin, _kind(guest_id), token), False)
                token = self._links.issue_on(conn, household_id, guest_id, actor_id)
                _record(conn, household_id, guest_id, actor_id, "link_issued", self._clock())
            log_change("issued", household_id, guest_id, actor_id)
            return SendableLink(link_address(self._origin, _kind(guest_id), token), False)
        if once is None:
            return self.reissue(household_id, guest_id, actor_id)
        label = f"{once}:{household_id}:{guest_id or ''}"
        with self._engine.begin() as conn:
            self._require_adult(self._target(conn, household_id, guest_id))
            made = self._links.issued_for_on(conn, household_id, guest_id, label)
            if made and made[0].revoked_at is None:
                token = self._links.add_token_on(conn, made[0].id)
                return SendableLink(link_address(self._origin, _kind(guest_id), token), False)
            if made or (since is not None and self._links.changed_since_on(conn, household_id, guest_id, since)):
                live = any(row.guest_id == guest_id for row in self._links.live_on(conn, household_id))
                raise LinkWithdrawn("link_replaced" if live else "link_revoked")
            token, replaced = self._links.reissue_on(conn, household_id, guest_id, actor_id, label)
            action = "reissued" if replaced else "issued"
            _record(conn, household_id, guest_id, actor_id, f"link_{action}", self._clock())
        log_change(action, household_id, guest_id, actor_id)
        return SendableLink(link_address(self._origin, _kind(guest_id), token), replaced)

    def revoke(self, household_id: uuid.UUID, guest_id: uuid.UUID | None, actor_id: uuid.UUID) -> None:
        """Stops the live link at once. A minor's left-over live link can be revoked too."""
        with self._engine.begin() as conn:
            guest = self._target(conn, household_id, guest_id)
            if not revoke_on(conn, household_id, guest_id, by=actor_id, now=self._clock()):
                self._require_adult(guest)
                raise NoLiveLink
            _record(conn, household_id, guest_id, actor_id, "link_revoked", self._clock())
        log_change("revoked", household_id, guest_id, actor_id)

    @staticmethod
    def _require_adult(guest: dict | None) -> None:
        if guest is not None and guest["age_group"] != "adult":
            raise MinorNoGuestLink


# --- Routes ---------------------------------------------------------------------------------

_ERRORS = {
    NotFound: (404, "not_found"),
    LinkExists: (409, "link_exists"),
    NoLiveLink: (409, "no_live_link"),
    MinorNoGuestLink: (409, "minor_no_guest_link"),
}


class _Invalid(Exception):
    def __init__(self, field: str, code: str):
        self.fields = {field: code}


def _guest_id(raw) -> uuid.UUID | None:
    """The body's `guest_id`. Unknown fields are refused: a mistyped one must not act on the Household Link."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise _Invalid("body", "invalid_body")
    if set(raw) - {"guest_id"}:
        raise _Invalid("body", "unknown_field")
    if raw.get("guest_id") is None:
        return None
    guest_id = parse_uuid(raw["guest_id"])
    if guest_id is None:
        raise _Invalid("guest_id", "invalid_guest")
    return guest_id


def link_management_router(
    engine: sa.Engine, links: MagicLinks, clock: Callable[[], datetime], app_origin: str | None,
) -> APIRouter:
    router = APIRouter()
    managing = LinkManagement(engine, links, clock, app_origin)
    base = "/api/households/{household_id}/links"

    def run(household_id: str, action, *args):
        try:
            hid = parse_uuid(household_id)
            if hid is None:
                raise NotFound
            return action(hid, *args)
        except _Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except tuple(_ERRORS) as exc:
            status, code = _ERRORS[type(exc)]
            return JSONResponse({"error": code}, status_code=status)

    @router.get(base)
    def overview(household_id: str, actor=require_household(NEEDS)):
        return run(household_id, managing.overview)

    @router.post(base, status_code=201)
    def issue(household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        return run(household_id, lambda hid: {"link": managing.issue(hid, _guest_id(raw), actor.id)})

    @router.post(f"{base}/reissue")
    def reissue(household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        return run(household_id, lambda hid: {"link": managing.reissue(hid, _guest_id(raw), actor.id).address})

    @router.post(f"{base}/revoke")
    def revoke(household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        def stop(hid):
            managing.revoke(hid, _guest_id(raw), actor.id)
            return {}

        return run(household_id, stop)

    return router
