"""Personal sends and the Dispatch log over HTTP (Spec 4.4, #214), over `dispatch.py` and
`invitation_message.py`. Every route is for Send to Circle (Household-scoped: Inviter and Admin
default), except that Manage Invitations may also mark a Dispatch Not sent.

    GET  /api/households/{household_id}/invitation/compose?language=&guest_id=   a preview: no link is made
    POST /api/households/{household_id}/invitation/compose  {language?, guest_id?}  the message, with a link
    POST /api/households/{household_id}/dispatches                     record a Personal send (on tap)
    GET  /api/households/{household_id}/dispatches                     history and Invitation status
    POST /api/dispatches/{dispatch_id}/not-sent                        "I didn't send it"

**The link.** Only the hash of a link is stored, so the message needs a new one (`sendable_link`):
it replaces the Household Link in any earlier message (`link_replaced`). The GET never makes one;
its text holds `{household_link}`, and the screen calls the POST only when the message is being
made to send.

**One member** (spec #383). With `guest_id` the message is that adult's own: their Ceremonies, their
Guest Link, and only the Contacts they own (email, and phones with a messaging app). `404` for a
Guest not of this Household, `409 minor_no_guest_link` for a minor.

**Outside production** an email address is given to open in a mail app only if the email
allow-list allows it (`mailto_address`), so a test send never reaches a stranger; a phone number is
never given for a deep link (`link_number`).

Refusals: 401; the fixed 403; `404 not_found` outside reach (also for a Dispatch of a Household
outside it) and for a Household that isn't accepted; `409 no_invitations`, `409 not_reachable`,
`409 client_id_used`, `409 link_exists`; `422` with a code per field, never the submitted value.
Log lines carry ids and codes only (ADR-021).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

from . import logs
from .dispatch import LANGUAGES, NOT_COUNTED, PERSONAL_CHANNELS, Dispatches, NotAllowed, Refused
from .households import Households, NotFound
from .invitation_message import LINK_PLACEHOLDER, compose_message, invited_ceremony_ids
from .invitations import invited_in_household
from .link_management import LinkExists, LinkManagement
from .magic_links import MagicLinks
from .providers.staging_guard import allowed_mailboxes, mailbox_of
from .route_policy import FORBIDDEN_BODY, NOT_FOUND_BODY, parse_uuid, refuse, require_any, require_household
from .settings import Settings

NEEDS = "send_to_circle"
MANAGES = "manage_invitations"
_VERSION = re.compile(r"^[0-9a-f]{12}$")
_FIELDS = {"client_id", "channel", "contact_id", "language", "message_version", "ceremony_ids", "guest_id"}
_REFUSED_FIELD = {
    "invalid_channel": "channel", "invalid_contact": "contact_id", "invalid_language": "language",
    "invalid_message_version": "message_version", "invalid_ceremonies": "ceremony_ids",
}

logs.register_field("channel", "enum")
logs.register_field("mode", "enum")
logs.register_field("dispatch_status", "enum")


class _Invalid(Exception):
    def __init__(self, **fields):
        self.fields = fields


class _Conflict(Exception):
    def __init__(self, code: str):
        self.code = code


def _not_found() -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404)


def dispatch_router(
    engine: sa.Engine, links: MagicLinks, clock: Callable[[], datetime], settings: Settings,
) -> APIRouter:
    router = APIRouter()
    log = Dispatches(engine, clock)
    households = Households(engine, clock)
    managing = LinkManagement(engine, links, clock, settings.app_origin)
    production = settings.app_env == "production"
    allowed = allowed_mailboxes(settings.email_allow_list)

    def run(action):
        try:
            return action()
        except NotFound:
            return _not_found()
        except _Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except _Conflict as exc:
            return JSONResponse({"error": exc.code}, status_code=409)
        except LinkExists:
            return JSONResponse({"error": "link_exists"}, status_code=409)
        except Refused as exc:
            if exc.code == "invalid_guest":  # not a Guest of this Household
                return _not_found()
            if exc.code in _REFUSED_FIELD:
                return JSONResponse({"error": "invalid_request", "fields": {_REFUSED_FIELD[exc.code]: exc.code}}, status_code=422)
            return JSONResponse({"error": exc.code}, status_code=409)

    def reachable(household_id: str, request: Request, actor) -> tuple[uuid.UUID, dict]:
        """The accepted, live Household within the caller's reach; NotFound otherwise."""
        hid = parse_uuid(household_id)
        found = households.within(request.app.state.access.reach(actor, NEEDS)).get(hid) if hid else None
        if found is None or found["removed"]:
            raise NotFound
        return hid, found

    def mailto_address(value: str) -> str | None:
        return value if production or mailbox_of(value) in allowed else None

    def member_of(household: dict, guest_id) -> uuid.UUID | None:
        """The adult member a request names (None for the Household's message); NotFound otherwise."""
        if guest_id is None:
            return None
        gid = parse_uuid(guest_id)
        guest = next((g for g in household["guests"] if gid and g["id"] == str(gid)), None)
        if guest is None:
            raise NotFound
        if guest["age_group"] != "adult":
            raise _Conflict("minor_no_guest_link")
        return gid

    def offered(household: dict, gid: uuid.UUID | None) -> list[dict]:
        """The Household's email addresses; or, for a member, the email addresses and messaging phones they own."""
        if gid is None:
            return [
                {"id": c["id"], "kind": "email", "value": c["value"], "mailto_address": mailto_address(c["value"])}
                for c in household["contacts"] if c["kind"] == "email"
            ]
        return [
            {"id": c["id"], "kind": "email", "value": c["value"], "mailto_address": mailto_address(c["value"])}
            if c["kind"] == "email"
            else {
                "id": c["id"], "kind": "phone", "value": c["value"], "apps": c["apps"],
                "link_number": c["value"] if production else None,
            }
            for c in household["contacts"]
            if c["owner_guest_id"] == str(gid) and (c["kind"] == "email" or (c["kind"] == "phone" and c["apps"]))
        ]

    def sendable_members(household: dict, hid: uuid.UUID) -> list[dict]:
        """The adults who can be sent their own Guest Link: invited, with a Contact of their own."""
        with engine.connect() as conn:
            invited = invited_in_household(conn, hid)
        return [
            {"id": g["id"], "name": g["name"]}
            for g in household["guests"]
            if g["age_group"] == "adult" and invited.get(uuid.UUID(g["id"])) and offered(household, uuid.UUID(g["id"]))
        ]

    def composed(request: Request, actor, household_id: str, language, guest_id, issue: bool) -> dict:
        hid, household = reachable(household_id, request, actor)
        gid = member_of(household, guest_id)
        if language is None:
            language = household["preferred_language"]
        if language not in LANGUAGES:
            raise _Invalid(language="invalid_language")
        with engine.connect() as conn:
            invited = invited_ceremony_ids(conn, hid) if gid is None else invited_in_household(conn, hid).get(gid)
            if not invited:
                raise _Conflict("no_invitations")
        contacts = offered(household, gid)
        if not contacts:
            raise _Conflict("not_reachable")
        overview = managing.overview(hid)
        live = overview["household"]["live"] if gid is None else any(
            g["guest_id"] == str(gid) and g["live"] for g in overview["guests"]
        )
        sent = next(
            (
                d for d in log.history(hid)
                if d["status"] not in NOT_COUNTED and (gid is None or (d["member"] or {}).get("id") == str(gid))
            ),
            None,
        )
        link = managing.sendable_link(hid, gid, actor_id=actor.id) if issue else None
        with engine.connect() as conn:
            message = compose_message(
                conn, hid, language, actor.name, link.address if link else LINK_PLACEHOLDER, guest_id=gid
            )
        return {
            "language": message.language,
            "preferred_language": household["preferred_language"],
            "subject": message.subject,
            "text": message.text,
            "message_version": message.message_version,
            "ceremonies": list(message.ceremonies),
            "assets": [],
            "household_link": link.address if link else None,
            "link_replaced": link.replaced if link else False,
            "link_live": live,
            "contacts": contacts,
            "test_mode": not production,
            "last_dispatch": {k: sent[k] for k in ("at", "channel", "mode", "sender")} if sent else None,
        }

    @router.get("/api/households/{household_id}/invitation/compose")
    def preview(
        request: Request, household_id: str, language: str | None = None, guest_id: str | None = None,
        actor=require_household(NEEDS),
    ):
        return run(lambda: composed(request, actor, household_id, language, guest_id, issue=False))

    @router.post("/api/households/{household_id}/invitation/compose")
    def compose(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        body = raw if isinstance(raw, dict) else {}
        return run(lambda: composed(request, actor, household_id, body.get("language"), body.get("guest_id"), issue=True))

    def parsed(raw) -> dict:
        if not isinstance(raw, dict):
            raise _Invalid(body="invalid_body")
        if set(raw) - _FIELDS:
            raise _Invalid(body="unknown_field")
        errors: dict = {}
        client_id = parse_uuid(raw.get("client_id"))
        if client_id is None:
            errors["client_id"] = "invalid_client_id"
        channel = raw.get("channel")
        if channel not in PERSONAL_CHANNELS:
            errors["channel"] = "invalid_channel"
        contact = raw.get("contact_id")
        contact_id = parse_uuid(contact) if contact is not None else None
        if contact is not None and contact_id is None:
            errors["contact_id"] = "invalid_contact"
        guest = raw.get("guest_id")
        guest_id = parse_uuid(guest) if guest is not None else None
        if guest is not None and guest_id is None:
            raise NotFound
        if raw.get("language") not in LANGUAGES:
            errors["language"] = "invalid_language"
        version = raw.get("message_version")
        if not (isinstance(version, str) and _VERSION.match(version)):
            errors["message_version"] = "invalid_message_version"
        listed = raw.get("ceremony_ids")
        ceremony_ids = [parse_uuid(c) for c in listed] if isinstance(listed, list) else []
        if not ceremony_ids or None in ceremony_ids:
            errors["ceremony_ids"] = "invalid_ceremonies"
        if errors:
            raise _Invalid(**errors)
        return {
            "client_id": client_id, "channel": channel, "contact_id": contact_id, "guest_id": guest_id,
            "language": raw["language"],
            "message_version": version, "ceremonies": ceremony_ids,
        }

    @router.post("/api/households/{household_id}/dispatches", status_code=201)
    def record(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        def tap():
            hid, _ = reachable(household_id, request, actor)
            values = parsed(raw)
            made = log.record(household_id=hid, mode="personal", sender_id=actor.id, **values)
            status = log.invitation_status(hid)
            if made.created:
                logs.event(
                    "invitation dispatched", id=made.id, household=hid, channel=values["channel"], mode="personal",
                    dispatch_status="opened", by=actor.id,
                )
            return JSONResponse({"id": str(made.id), "invitation_status": status}, status_code=201 if made.created else 200)

        return run(tap)

    @router.get("/api/households/{household_id}/dispatches")
    def history(request: Request, household_id: str, actor=require_household(NEEDS)):
        def read():
            hid, household = reachable(household_id, request, actor)
            manages = request.app.state.access.may(actor, MANAGES)
            return {
                "invitation_status": log.invitation_status(hid),
                "members": sendable_members(household, hid),
                "dispatches": [
                    {
                        **d,
                        "can_mark_not_sent": d["mode"] == "personal" and d["status"] == "opened"
                        and (manages or d["sender"]["id"] == str(actor.id)),
                    }
                    for d in log.history(hid)
                ],
            }

        return run(read)

    @router.post("/api/dispatches/{dispatch_id}/not-sent")
    def not_sent(request: Request, dispatch_id: str, actor=require_any(NEEDS, MANAGES)):
        def mark():
            access = request.app.state.access
            did = parse_uuid(dispatch_id)
            hid = log.household_of(did) if did else None
            if hid is None:
                return _not_found()
            if not any(access.may(actor, name, household=hid) for name in (NEEDS, MANAGES)):
                logs.event(
                    "household refused", level="warning", user=actor.id, permission=NEEDS,
                    route="/api/dispatches/{dispatch_id}/not-sent", household=hid,
                )
                return _not_found()
            try:
                log.mark_not_sent(did, by=actor.id, manages=access.may(actor, MANAGES))
            except NotAllowed:
                refuse(request, actor, MANAGES)
                return JSONResponse(FORBIDDEN_BODY, status_code=403)
            logs.event(
                "dispatch not sent", id=did, household=hid, mode="personal", dispatch_status="not_sent", by=actor.id
            )
            return {"invitation_status": log.invitation_status(hid)}

        return run(mark)

    return router
