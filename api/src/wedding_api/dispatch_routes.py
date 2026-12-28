"""Personal sends and the Dispatch log over HTTP (Spec 4.4, #214), over `dispatch.py` and
`invitation_message.py`. Every route is for Send to Circle (Household-scoped: Inviter and Admin
default), except that Manage Invitations may also mark a Dispatch Not sent.

    GET  /api/households/{household_id}/invitation/compose?language=&guest_id=&target=&again=&after=
                                                                      a preview: no link is made
    POST /api/households/{household_id}/invitation/compose  {language?, guest_id?, target?, again?, after?}
                                                                      the message, with a link
    POST /api/households/{household_id}/dispatches                     record a Personal send (on tap)
    PUT  /api/households/{household_id}/invitation/cards {send_each_ceremony_asset}
    GET  /api/households/{household_id}/dispatches                     history and Invitation status
    POST /api/dispatches/{dispatch_id}/not-sent                        "I didn't send it"

**The link.** Only the hash of a link is stored, so the message needs a new one (`sendable_link`):
it replaces the Household Link in any earlier message (`link_replaced`). The GET never makes one;
its text holds `{household_link}`, and the screen calls the POST only when the message is being
made to send.

**One Guest** (spec #383). With `guest_id` the message is that adult's own: their Ceremonies, their
Guest Link, and only the Contacts they own (email, and phones with a messaging app). `404` for a
Guest not of this Household, `409 minor_no_guest_link` for a minor.

**Left to reach.** A Household sent Guest Links alone (`dispatch.left_to_reach`) is answered, without
`guest_id` or `again`, with one of those left: `guest` (null: the Household Link, to the family's own
unsent Contacts), only the Contacts not yet written to, and `remaining` naming them all. `target`
picks one (`household` or a Guest's id; `409 already_reached` if no longer left); `after` is the sheet's own taps (their `client_id`s,
comma-separated), set aside so it can read its message again. `again` is the deliberate send to the whole Household.

**Channels.** `contacts` are the emails and the phones marked with WhatsApp, Signal or Telegram (#215),
the Household's or the one Guest's; `preferred` is the Channel and Contact to suggest. None at all is
`not_reachable`.

**Cards** (#216). `assets` are the Ceremony Assets going (`invitation_message.invitation_cards`, for a
Guest only their Ceremonies'); `text` carries their addresses, `text_without_cards` goes with the
files. The tap lists each in `assets` as `attached` or `linked`. The switch is kept on the Household
(and in its history).

**Outside production** an email address is given to open in a mail app only if the email
allow-list allows it (`mailto_address`), and no phone number is given to put into a link
(`link_number`), so a test send never reaches a stranger.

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
from .dispatch import LANGUAGES, NOT_COUNTED, PERSONAL_CHANNELS, Dispatches, NotAllowed, Refused, Target, left_to_reach
from .households import Households, NotFound
from .invitation_message import LINK_PLACEHOLDER, compose_message, invitation_cards, invited_ceremony_ids
from .invitation_recipients import invited_adults, own_contacts, takes_guest_link
from .invitations import invited_in_household
from .link_management import LinkExists, LinkManagement
from .magic_links import MagicLinks
from .providers.staging_guard import allowed_mailboxes, mailbox_of
from .send_runs import InvitationItems, SendRuns
from .route_policy import FORBIDDEN_BODY, NOT_FOUND_BODY, parse_uuid, refuse, require_any, require_household
from .settings import Settings

NEEDS = "send_to_circle"
MANAGES = "manage_invitations"
_VERSION = re.compile(r"^[0-9a-f]{12}$")
_FIELDS = {
    "client_id", "channel", "contact_id", "guest_id", "language", "message_version", "ceremony_ids", "assets", "send_run_id",
}
_REFUSED_FIELD = {
    "invalid_channel": "channel", "invalid_contact": "contact_id", "invalid_language": "language",
    "invalid_message_version": "message_version", "invalid_ceremonies": "ceremony_ids", "invalid_assets": "assets",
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
    engine: sa.Engine, links: MagicLinks, clock: Callable[[], datetime], settings: Settings, storage,
) -> APIRouter:
    router = APIRouter()
    log = Dispatches(engine, clock)
    households = Households(engine, clock)
    runs = SendRuns(engine, clock, InvitationItems(engine, clock))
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

    def offered(contact: dict) -> dict:
        """A Contact as the send sheet needs it: what may go into the link it opens."""
        email = contact["kind"] == "email"
        return {
            "id": contact["id"], "kind": contact["kind"], "value": contact["value"],
            "apps": [] if email else contact["apps"],
            "mailto_address": mailto_address(contact["value"]) if email else None,
            "link_number": contact["value"] if not email and production else None,
        }

    def suggested(contacts: list[dict], preferred: str | None) -> dict:
        """The Preferred Channel and its first Contact, else the first Channel that can be used."""
        reaching = {
            channel: next(
                (c for c in contacts if (c["kind"] == "email" if channel == "email" else channel in c["apps"])), None
            )
            for channel in PERSONAL_CHANNELS
        }
        channel = preferred if reaching.get(preferred) else next(c for c in PERSONAL_CHANNELS if reaching[c])
        return {"channel": channel, "contact_id": reaching[channel]["id"]}

    def guest_of(household: dict, guest_id) -> uuid.UUID | None:
        """The adult Guest a request names (None for the Household's message); NotFound otherwise."""
        if guest_id is None:
            return None
        gid = parse_uuid(guest_id)
        guest = next((g for g in household["guests"] if gid and g["id"] == str(gid)), None)
        if guest is None:
            raise NotFound
        if not takes_guest_link(guest):
            raise _Conflict("minor_no_guest_link")
        return gid

    def sendable_guests(household: dict, hid: uuid.UUID) -> list[dict]:
        """The Guests who can be sent their own Guest Link: invited adults with a Contact of their own."""
        with engine.connect() as conn:
            adults = invited_adults(household["guests"], invited_in_household(conn, hid))
        return [
            {"id": str(a.guest_id), "name": a.name}
            for a in adults.values()
            if own_contacts(household["contacts"], a.guest_id)
        ]

    def chosen(targets: list[Target], wanted) -> Target:
        """The one of those left to reach that the sheet asked for, else the first."""
        if wanted is None:
            return targets[0]
        found = next((t for t in targets if t.name == wanted), None)
        if found is None:
            raise _Conflict("already_reached")
        return found

    def composed(request: Request, actor, household_id: str, asked: dict, issue: bool) -> dict:
        hid, household = reachable(household_id, request, actor)
        language, guest_id, wanted = asked.get("language"), asked.get("guest_id"), asked.get("target")
        gid = guest_of(household, guest_id)
        # A Household sent Guest Links alone is offered only those left, unless someone chooses to send again.
        left: list[Target] = []
        target = None
        if gid is None and asked.get("again") not in (True, "true"):
            with engine.connect() as conn:
                after = asked.get("after")
                own = [parse_uuid(tap) for tap in after.split(",")] if isinstance(after, str) else []
                left = left_to_reach(conn, households, hid, but=[tap for tap in own if tap])
            if left or wanted is not None:
                target = chosen(left, wanted)
                gid = target.guest.guest_id if target.guest else None
        if language is None:
            language = household["preferred_language"]
        if language not in LANGUAGES:
            raise _Invalid(language="invalid_language")
        with engine.connect() as conn:
            invited = invited_ceremony_ids(conn, hid) if gid is None else invited_in_household(conn, hid).get(gid)
            if not invited:
                raise _Conflict("no_invitations")
        if target is not None:
            usable = [c for c in household["contacts"] if uuid.UUID(c["id"]) in target.contact_ids]
        elif gid is None:
            usable = [c for c in household["contacts"] if c["kind"] == "email" or (c["kind"] == "phone" and c["apps"])]
        else:
            usable = own_contacts(household["contacts"], gid)
        contacts = [offered(c) for c in sorted(usable, key=lambda c: c["kind"] != "email")]  # emails first
        if not contacts:
            raise _Conflict("not_reachable")
        overview = managing.overview(hid)
        live = overview["household"]["live"] if gid is None else any(
            g["guest_id"] == str(gid) and g["live"] for g in overview["guests"]
        )
        # For one Guest: their own link, or the Household Link, which reached them too (#25 story 20).
        sent = None if target is not None else next(
            (
                d for d in log.history(hid)
                if d["status"] not in NOT_COUNTED and (gid is None or (d["guest"] or {}).get("id") in (str(gid), None))
            ),
            None,
        )
        link = managing.sendable_link(hid, gid, actor_id=actor.id) if issue else None
        with engine.connect() as conn:
            found = invitation_cards(
                conn, hid, language, lambda key: storage.public_address("public", key), None if gid is None else invited
            )
            message = compose_message(
                conn, hid, language, actor.name, link.address if link else LINK_PLACEHOLDER, cards=found.cards, guest_id=gid
            )
        names = {g["id"]: g["name"] for g in household["guests"]}
        return {
            "guest": {"id": str(gid), "name": names[str(gid)]} if gid else None,
            "remaining": [
                {"guest": {"id": str(t.guest.guest_id), "name": t.guest.name} if t.guest else None} for t in left
            ],
            "language": message.language,
            "preferred_language": household["preferred_language"],
            "subject": message.subject,
            "text": message.text,
            "message_version": message.message_version,
            "ceremonies": list(message.ceremonies),
            "text_without_cards": message.text_without_cards,
            "send_each_ceremony_asset": found.each,
            "assets": [
                {
                    "id": str(c.id), "ceremony_id": str(c.ceremony_id), "ceremony": c.ceremony,
                    "content_type": c.content_type, "address": c.address, "file_name": c.file_name,
                }
                for c in found.cards
            ],
            "missing_cards": list(found.missing),
            "household_link": link.address if link else None,
            "link_replaced": link.replaced if link else False,
            "link_live": live,
            "contacts": contacts,
            "preferred": suggested(contacts, household["preferred_channel"]),
            "test_mode": not production,
            "last_dispatch": {k: sent[k] for k in ("at", "channel", "mode", "sender")} if sent else None,
        }

    @router.get("/api/households/{household_id}/invitation/compose")
    def preview(
        request: Request, household_id: str, language: str | None = None, guest_id: str | None = None,
        target: str | None = None, again: str | None = None, after: str | None = None,
        actor=require_household(NEEDS),
    ):
        asked = {"language": language, "guest_id": guest_id, "target": target, "again": again, "after": after}
        return run(lambda: composed(request, actor, household_id, asked, issue=False))

    @router.post("/api/households/{household_id}/invitation/compose")
    def compose(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        body = raw if isinstance(raw, dict) else {}
        return run(lambda: composed(request, actor, household_id, body, issue=True))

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
        sent = raw.get("assets", [])
        assets = [
            (parse_uuid(a.get("id")), a.get("how")) if isinstance(a, dict) else (None, None)
            for a in (sent if isinstance(sent, list) else [None])
        ]
        if any(i is None or how not in ("attached", "linked") for i, how in assets):
            errors["assets"] = "invalid_assets"
        run = raw.get("send_run_id")
        run_id = parse_uuid(run) if run is not None else None
        if run is not None and run_id is None:
            errors["send_run_id"] = "invalid_send_run"
        if errors:
            raise _Invalid(**errors)
        return {
            "client_id": client_id, "channel": channel, "contact_id": contact_id, "guest_id": guest_id,
            "language": raw["language"], "message_version": version, "ceremonies": ceremony_ids, "assets": assets,
            "send_run_id": run_id,
        }

    @router.post("/api/households/{household_id}/dispatches", status_code=201)
    def record(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        def tap():
            hid, _ = reachable(household_id, request, actor)
            values = parsed(raw)
            run_id = values["send_run_id"]
            # Only the sender's own run that lists this Household; it may be finished by now (a tap queued offline).
            if run_id is not None and not runs.holds(run_id, actor.id, hid):
                raise _Invalid(send_run_id="invalid_send_run")
            made = log.record(household_id=hid, mode="personal", sender_id=actor.id, **values)
            status = log.invitation_status(hid)
            if made.created:
                logs.event(
                    "invitation dispatched", id=made.id, household=hid, channel=values["channel"], mode="personal",
                    dispatch_status="opened", by=actor.id,
                    **({"run": values["send_run_id"]} if values["send_run_id"] else {}),
                )
            return JSONResponse({"id": str(made.id), "invitation_status": status}, status_code=201 if made.created else 200)

        return run(tap)

    @router.put("/api/households/{household_id}/invitation/cards")
    def cards(request: Request, household_id: str, raw=Body(None), actor=require_household(NEEDS)):
        def switch():
            hid, _ = reachable(household_id, request, actor)
            on = raw.get("send_each_ceremony_asset") if isinstance(raw, dict) and len(raw) == 1 else None
            if not isinstance(on, bool):
                raise _Invalid(send_each_ceremony_asset="invalid_send_each_ceremony_asset")
            households.set_send_each_ceremony_asset(actor.id, hid, on)
            logs.event("invitation cards chosen", household=hid, by=actor.id)
            return {"send_each_ceremony_asset": on}

        return run(switch)

    @router.get("/api/households/{household_id}/dispatches")
    def history(request: Request, household_id: str, actor=require_household(NEEDS)):
        def read():
            hid, household = reachable(household_id, request, actor)
            manages = request.app.state.access.may(actor, MANAGES)
            return {
                "send_each_ceremony_asset": household["send_each_ceremony_asset"],
                "invitation_status": log.invitation_status(hid),
                "guests": sendable_guests(household, hid),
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
