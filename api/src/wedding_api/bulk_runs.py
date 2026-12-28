"""Bulk Runs (Spec 4.5, #191): one Invitation email per email Contact of the chosen accepted Households.

    runs = BulkRuns(engine, clock, public_address)
    runs.options(reach)                                    -> the filters' choices
    runs.preview(actor, reach, filters)                    -> who gets it, who can't, today/later, a sample
    runs.confirm(actor, reach, token, sending)             -> (run id, created): Dispatches and queued emails
    runs.list(actor, reach) / runs.detail(actor, reach, id) / runs.cancel(actor, reach, id)

`reach` is the caller's Household reach for Bulk Send (the one access check): every Household here,
and every count of Households or emails, is inside it.

**Who is included.** Accepted, live Households with at least one invited Ceremony (Spec 3.3's
resolver). One with a Bulk email still waiting is always left out. Without `send_again` a run never
makes a link that would replace one already sent: a Household with nothing left to send to is left out
whole; an email
Contact that is bouncing or complained
(`unusable_contacts`) is listed, not sent.

**Which link.** `invitation_recipients` (the one rule): an email owned by an invited adult gets that
Guest's Guest Link, every other email the Household Link. Left out unless `send_again`: an address
already sent an Invitation for the Household and a Guest already sent their link. After Guest Links only,
the addresses are exactly those `dispatch.left_to_reach` leaves. Once a Household Link has gone, by any
Channel, the Household is done: the one exception is an invited adult's own email added after the latest
one, for their Guest Link (#385).

**Writing.** Confirm writes, in one transaction, the run, one Invitation Dispatch per email Contact
(Spec 4.4's log, status `queued`) and one Email Queue entry per Dispatch (`invitation_bulk`, or
`invitation_bulk_guest` for one Guest's own, with the Dispatch's id). Nothing rendered is stored.

**At hand-over** `render` builds the message afresh: the Household's (or the Guest's) Ceremonies now,
its cards (`invitation_cards`, a Guest's cut to their Ceremonies) and its Household Link or Guest Link. An address that would now get another kind of link
is Cancelled. Every email of one run to a Household carries the same link, each with its own random
token (`sendable_link(once=)`), so a second address or a retried hand-over never kills a link already
delivered. It answers None (the email is Cancelled) when there is nothing right to send any more: the
Household removed, uninvited, the address removed or changed, or (without `send_again`) another send
since Confirm has done the Household. If the Household Link was revoked or
replaced after Confirm it raises `Withdrawn` (`link_revoked`, `link_replaced`): Cancelled, with that reason.

Logs carry ids and counts only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import NamedTuple
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from . import ceremonies, email_queue
from .access import Reach
from .contact_rules import bounced_sql
from .dispatch import NOT_COUNTED, Dispatches, left_to_reach_many
from .households import Households, NotFound
from .invitation_message import compose_message, invitation_cards, invited_ceremony_ids, message_version, unsubscribe_line
from .invitation_recipients import InvitedAdult, guests_written_to
from .invitations import ANY_INVITED_SQL, invited_households
from .link_management import LinkManagement, LinkWithdrawn
from .sending_account import (
    MessageRef, PlainMessage, RenderContext, RenderNotReady, SendingAccount, Withdrawn, register_outcome, register_renderer,
)

KIND = "invitation_bulk"
# One Guest's own email is its own kind, so no release can render it with the Household Link.
GUEST_KIND = "invitation_bulk_guest"
STREAM = "invites"
ORIGIN = "bulk_invitation"
PREVIEW_SECONDS = 30 * 60
LINK_SHOWN = "(their family's private link)"  # a preview never makes a link
GUEST_LINK_SHOWN = "(their own private link)"
STATUSES = ("queued", "handed_over", "delivered", "bounced", "complained", "failed", "cancelled")
FILTERS = ("side", "inviter_id", "ceremony_id", "has_email", "send_again")
_LOCK = 0x42554C4B  # "BULK": one Confirm at a time
_NOT_COUNTED_SQL = ", ".join(f"'{s}'" for s in NOT_COUNTED)


class Address(NamedTuple):
    """One email address to send to; `guest` is set when it gets that Guest's own Guest Link."""

    contact_id: uuid.UUID
    value: str
    guest: InvitedAdult | None


class BulkError(Exception):
    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code, self.status = code, status


class Invalid(Exception):
    def __init__(self, fields: dict[str, str]):
        super().__init__("invalid")
        self.fields = fields


def unusable_contacts(conn: sa.Connection, contact_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Which of these email Contacts must not be emailed in bulk, and why (`bouncing`, `complained`).

    The one place that decides it, for the preview, Confirm and hand-over. SES's events set the state
    (`email_events.py`)."""
    rows = conn.execute(
        sa.text(f"SELECT id, bounce_state FROM contacts c WHERE id = ANY(:ids) AND {bounced_sql()}"), {"ids": contact_ids}
    )
    return {r.id: r.bounce_state for r in rows}


def _uuid(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if isinstance(value, str) else None
    except ValueError:
        return None


def parse_filters(body) -> dict:
    """The filters as stored on a preview and a run: ids and enums only, unset ones left out."""
    if not isinstance(body, dict):
        raise Invalid({"body": "invalid_body"})
    errors = {name: "unknown_field" for name in body if name not in FILTERS}
    out: dict = {}
    if body.get("side") is not None:
        if body["side"] in ("bride", "groom"):
            out["side"] = body["side"]
        else:
            errors["side"] = "invalid_side"
    for name in ("inviter_id", "ceremony_id"):
        if body.get(name) is not None:
            if _uuid(body[name]) is None:
                errors[name] = f"invalid_{name}"
            else:
                out[name] = str(_uuid(body[name]))
    for name in ("has_email", "send_again"):
        value = body.get(name, False)
        if not isinstance(value, bool):
            errors[name] = f"invalid_{name}"
        elif value:
            out[name] = True
    if errors:
        raise Invalid(errors)
    return out


def _keys(recipients: list) -> list[str]:
    """What a preview showed, to compare at Confirm: each address and the kind of link it gets."""
    return sorted(f"{h.id}:{a.contact_id}:{a.guest.guest_id if a.guest else ''}" for h, found in recipients for a in found)


def _added_after_household_link(household, contact_id: uuid.UUID, guest: InvitedAdult | None, added: datetime) -> bool:
    """The one address a run still writes to once a Household Link has gone, by any Channel: an invited
    adult's own, linked (`added`) after it and not yet written to, for their Guest Link (#385)."""
    return (
        guest is not None and contact_id not in household.sent_to and guest.guest_id not in household.guests_sent
        and added > household.household_link_at
    )


class BulkRuns:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime], public_address: Callable[[str], str]):
        self._engine = engine
        self._clock = clock
        self._address = public_address
        self._log = Dispatches(engine, clock)
        self._households = Households(engine, clock)

    # --- choosing --------------------------------------------------------------------------------

    def _open(self, household, found: list, guests: dict, added: dict, left: list) -> list:
        """Those of the Household's email Contacts (`found`) a run without `send_again` may write to
        (`left`: its `left_to_reach` with bouncing addresses):
        all of them when nothing has been sent; after Guest Links only, the ones still left to reach
        (`dispatch.left_to_reach`, the one rule); after a Household Link, only a later addition."""
        if not household.sent:
            return found
        if household.household_link_at is None:
            wanted = {contact for target in left for contact in target.contact_ids}
            return [(c, v) for c, v in found if c in wanted]
        return [
            (c, v) for c, v in found
            if _added_after_household_link(household, c, guests.get(c), added[household.id, c])
        ]

    def options(self, reach: Reach) -> dict:
        clause, params = reach.clause("h")
        with self._engine.connect() as conn:
            inviters = conn.execute(
                sa.text(
                    "SELECT DISTINCT u.id, u.name FROM households h JOIN users u ON u.id = h.proposer_id"
                    f" WHERE h.removed_at IS NULL AND {clause} ORDER BY u.name, u.id"
                ),
                params,
            ).all()
            listed = conn.execute(sa.text(f"SELECT c.id, c.name FROM ({ceremonies.LISTED_SQL}) c{ceremonies.PROGRAMME_ORDER}")).all()
        return {
            "inviters": [{"id": str(r.id), "name": r.name} for r in inviters],
            "ceremonies": [{"id": str(r.id), "name": r.name} for r in listed],
        }

    def _chosen(self, conn: sa.Connection, reach: Reach, filters: dict, lock: bool = False) -> dict:
        """The Households the filters choose, split into recipients, no email, unusable and left out."""
        clause, params = reach.clause("h")
        where = ["h.removed_at IS NULL", clause, f"h.id IN (SELECT ai.household_id FROM ({ANY_INVITED_SQL}) ai)"]
        if "side" in filters:
            where.append("h.default_side = :b_side")
            params["b_side"] = filters["side"]
        if "inviter_id" in filters:
            where.append("h.proposer_id = :b_inviter")
            params["b_inviter"] = uuid.UUID(filters["inviter_id"])
        if "ceremony_id" in filters:
            sql, more = invited_households(uuid.UUID(filters["ceremony_id"]))
            where.append(f"h.id IN ({sql})")
            params.update(more)
        households = conn.execute(
            sa.text(
                "SELECT h.id, h.name, h.preferred_language, u.name AS inviter_name,"
                f" EXISTS (SELECT 1 FROM invitation_dispatches d WHERE d.household_id = h.id AND d.status NOT IN ({_NOT_COUNTED_SQL})) AS sent,"
                f" ARRAY(SELECT d.contact_id FROM invitation_dispatches d WHERE d.household_id = h.id AND d.contact_id IS NOT NULL"
                f" AND d.status NOT IN ({_NOT_COUNTED_SQL})) AS sent_to,"
                f" ARRAY(SELECT d.guest_id FROM invitation_dispatches d WHERE d.household_id = h.id AND d.guest_id IS NOT NULL"
                f" AND d.status NOT IN ({_NOT_COUNTED_SQL})) AS guests_sent,"
                f" (SELECT max(d.created_at) FROM invitation_dispatches d WHERE d.household_id = h.id AND d.guest_id IS NULL"
                f" AND d.status NOT IN ({_NOT_COUNTED_SQL})) AS household_link_at,"
                " EXISTS (SELECT 1 FROM invitation_dispatches d WHERE d.household_id = h.id AND d.mode = 'bulk' AND d.status = 'queued') AS waiting"
                " FROM households h LEFT JOIN users u ON u.id = h.proposer_id"
                f" WHERE {' AND '.join(where)} ORDER BY lower(h.name), h.id" + (" FOR UPDATE OF h" if lock else "")
            ),
            params,
        ).all()
        contacts: dict = {}
        added: dict = {}  # (household, contact): when it was linked
        for row in conn.execute(
            sa.text(
                "SELECT hc.household_id, hc.created_at, c.id, c.value FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                " WHERE hc.removed_at IS NULL AND c.kind = 'email' AND hc.household_id = ANY(:ids) ORDER BY c.value, c.id"
            ),
            {"ids": [h.id for h in households]},
        ):
            contacts.setdefault(row.household_id, []).append((row.id, row.value))
            added[row.household_id, row.id] = row.created_at
        unusable = unusable_contacts(conn, [c for found in contacts.values() for c, _ in found])
        sent_ids = [h.id for h in households if h.sent and not h.waiting]
        left = left_to_reach_many(conn, self._households, sent_ids, bouncing=True)
        left_to_message = left_to_reach_many(conn, self._households, sent_ids)
        out: dict = {"recipients": [], "no_email": [], "unusable": [], "already_sent": 0, "already_waiting": 0, "addresses_sent": 0}
        for h in households:
            if h.waiting:
                out["already_waiting"] += 1
                continue
            found = contacts.get(h.id, [])
            guests = guests_written_to(conn, self._households, h.id) if found else {}
            pending = found if "send_again" in filters else self._open(h, found, guests, added, left.get(h.id, []))
            # Sent to, and nothing left to email: still to be sent personally if someone is left to reach.
            personally = False
            if h.sent and "send_again" not in filters and not pending:
                personally = h.id in left_to_message
                if not personally:
                    out["already_sent"] += 1
                    continue
            if not found or personally:
                if "has_email" not in filters:
                    out["no_email"].append(h)
                continue
            out["unusable"] += [(h, value, unusable[cid]) for cid, value in pending if cid in unusable]
            usable = [(cid, value) for cid, value in pending if cid not in unusable]
            if usable:
                # Those left out because something sent already covers them (not a minor's after Guest Links, say).
                left_out = {c for c, _ in found} - {c for c, _ in pending}
                out["addresses_sent"] += sum(
                    h.household_link_at is not None or c in h.sent_to
                    or (c in guests and guests[c].guest_id in h.guests_sent)
                    for c in left_out
                )
                out["recipients"].append((h, [Address(cid, value, guests.get(cid)) for cid, value in usable]))
        return out

    def preview(self, actor, reach: Reach, body, sending: SendingAccount) -> dict:
        filters = parse_filters(body)
        now = self._clock()
        with self._engine.begin() as conn:
            chosen = self._chosen(conn, reach, filters)
            recipients = chosen["recipients"]
            emails = sum(len(found) for _, found in recipients)
            token = uuid.uuid4()
            conn.execute(
                sa.text(
                    "INSERT INTO bulk_previews (id, actor_id, filters, contact_ids, recipients, created_at)"
                    " VALUES (:id, :actor, :filters, :contacts, :recipients, :now)"
                ).bindparams(sa.bindparam("filters", type_=JSONB)),
                {"id": token, "actor": actor.id, "filters": filters,
                 "contacts": [a.contact_id for _, found in recipients for a in found], "recipients": _keys(recipients), "now": now},
            )
            queue = email_queue.summary(conn, now, extra=emails)
            waiting = queue["waiting"]
            going = max(0, min(emails, queue["going_next_24h"] - waiting))
            shared = [(h, found) for h, found in recipients if any(a.guest is None for a in found)]
            personal = [(h, a.guest) for h, found in recipients for a in found if a.guest]
            replaced = conn.execute(
                sa.text("SELECT count(*) FROM magic_links WHERE kind = 'household' AND revoked_at IS NULL AND household_id = ANY(:ids)"),
                {"ids": [h.id for h, _ in shared]},
            ).scalar_one()
            guests_replaced = conn.execute(
                sa.text("SELECT count(*) FROM magic_links WHERE kind = 'guest' AND revoked_at IS NULL AND guest_id = ANY(:ids)"),
                {"ids": [guest.guest_id for _, guest in personal]},
            ).scalar_one()
            sample = self._sample(conn, shared[0][0], actor) if shared else None
            personal_sample = self._sample(conn, personal[0][0], actor, personal[0][1]) if personal else None
        return {
            "preview_token": str(token),
            "households": len(recipients),
            "emails": emails,
            "recipients": [
                {
                    "household_id": str(h.id), "name": h.name, "addresses": [a.value for a in found],
                    "emails": [
                        {"address": a.value, "guest": {"id": str(a.guest.guest_id), "name": a.guest.name} if a.guest else None}
                        for a in found
                    ],
                }
                for h, found in recipients
            ],
            "personal_emails": len(personal),
            "household_emails": emails - len(personal),
            "no_email": [{"household_id": str(h.id), "name": h.name, "inviter_name": h.inviter_name} for h in chosen["no_email"]],
            "bouncing": [
                {"household_id": str(h.id), "name": h.name, "inviter_name": h.inviter_name, "address": value, "state": state}
                for h, value, state in chosen["unusable"]
            ],
            "already_sent": chosen["already_sent"],
            "already_waiting": chosen["already_waiting"],
            "addresses_already_sent": chosen["addresses_sent"],
            "links_replaced": replaced,
            "guest_links_replaced": guests_replaced,
            "going_today": going,
            "waiting_later": emails - going,
            "ahead_in_queue": waiting,
            "expected_empty_at": queue["expected_empty_at"],
            "sample": sample,
            "personal_sample": personal_sample,
        }

    def _sample(self, conn: sa.Connection, household, actor, guest: InvitedAdult | None = None) -> dict:
        found = invitation_cards(
            conn, household.id, household.preferred_language, self._address, guest.ceremony_ids if guest else None
        )
        message = compose_message(
            conn, household.id, household.preferred_language, actor.name, GUEST_LINK_SHOWN if guest else LINK_SHOWN,
            cards=found.cards, guest_id=guest.guest_id if guest else None,
        )
        return {
            "household_name": household.name, "guest_name": guest.name if guest else None,
            "language": message.language, "subject": message.subject, "text": message.text,
        }

    # --- confirm ---------------------------------------------------------------------------------

    def confirm(self, actor, reach: Reach, token, sending: SendingAccount, ready: Callable[[sa.Connection], bool]) -> tuple[uuid.UUID, bool]:
        """(run id, created). A preview already confirmed answers its run; one whose list has changed, or
        older than 30 minutes, is `preview_stale`."""
        token_id = _uuid(token)
        if token_id is None:
            raise NotFound
        now = self._clock()
        with self._engine.begin() as conn:
            conn.execute(sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
            seen = conn.execute(
                sa.text("SELECT filters, contact_ids, recipients, created_at, bulk_run_id FROM bulk_previews WHERE id = :id AND actor_id = :actor FOR UPDATE"),
                {"id": token_id, "actor": actor.id},
            ).one_or_none()
            if seen is None:
                raise NotFound
            if seen.bulk_run_id is not None:
                return seen.bulk_run_id, False
            if not ready(conn):
                raise BulkError("account_not_ready")
            chosen = self._chosen(conn, reach, seen.filters, lock=True)
            recipients = chosen["recipients"]
            contact_ids = [a.contact_id for _, found in recipients for a in found]
            changed = sorted(contact_ids) != sorted(seen.contact_ids) or (
                seen.recipients is not None and _keys(recipients) != sorted(seen.recipients)  # null: previewed by the last release
            )
            if (now - seen.created_at).total_seconds() > PREVIEW_SECONDS or changed:
                raise BulkError("preview_stale")
            if not contact_ids:
                raise BulkError("nothing_to_send")
            run_id = uuid.uuid4()
            account = conn.execute(sa.text("SELECT chosen_account FROM sending_account_settings WHERE id = 1")).scalar_one()
            conn.execute(
                sa.text(
                    "INSERT INTO bulk_runs (id, started_by, started_at, filters, households, emails, no_email, unusable, sending_account)"
                    " VALUES (:id, :by, :now, :filters, :households, :emails, :no_email, :unusable, :account)"
                ).bindparams(sa.bindparam("filters", type_=JSONB)),
                {"id": run_id, "by": actor.id, "now": now, "filters": seen.filters, "households": len(recipients),
                 "emails": len(contact_ids), "no_email": len(chosen["no_email"]), "unusable": len(chosen["unusable"]), "account": account},
            )
            versions = {False: message_version(conn), True: message_version(conn, personal=True)}
            for household, found in recipients:
                household_ceremonies = invited_ceremony_ids(conn, household.id)
                for contact_id, address, guest in found:
                    ceremony_ids = guest.ceremony_ids if guest else household_ceremonies
                    cards = invitation_cards(
                        conn, household.id, household.preferred_language, self._address,
                        guest.ceremony_ids if guest else None,
                    ).cards
                    dispatch_id = uuid.uuid5(run_id, f"{household.id}:{contact_id}")
                    kind = GUEST_KIND if guest else KIND
                    email = sending.queue_on(conn, STREAM, address, MessageRef(kind, dispatch_id), ORIGIN, contact_id)
                    made = self._log.record_on(
                        conn, household_id=household.id, channel="email", mode="bulk", sender_id=actor.id,
                        language=household.preferred_language, message_version=versions[guest is not None],
                        client_id=dispatch_id, contact_id=contact_id, guest_id=guest.guest_id if guest else None,
                        ceremonies=list(ceremony_ids), assets=[(c.id, "linked") for c in cards],
                        sending_account=email.sending_account, email_stream=STREAM, bulk_run_id=run_id, email_id=email.id,
                    )
                    # The queued email names the Dispatch, whose id the log chose.
                    conn.execute(sa.text("UPDATE emails SET message_id = :d WHERE id = :e"), {"d": str(made.id), "e": email.id})
            conn.execute(sa.text("UPDATE bulk_previews SET bulk_run_id = :run WHERE id = :id"), {"run": run_id, "id": token_id})
        return run_id, True

    def set_hot_period(self, run_id: uuid.UUID, hot_period_id) -> None:
        with self._engine.begin() as conn:
            conn.execute(sa.text("UPDATE bulk_runs SET hot_period_id = :p WHERE id = :id"), {"p": hot_period_id, "id": run_id})

    # --- reading and cancelling ------------------------------------------------------------------

    def _runs(self, conn: sa.Connection, actor, reach: Reach, run_id: uuid.UUID | None = None) -> list[dict]:
        """Runs the caller may see (they started it, or it reached a Household in their reach), newest
        first, each with its counts by status over the Households in reach."""
        clause, params = reach.clause("h")
        only = "" if run_id is None else " AND r.id = :run"
        rows = conn.execute(
            sa.text(
                "SELECT r.id, r.started_at, r.filters, r.sending_account, r.cancelled_at, r.started_by, u.name AS by_name"
                " FROM bulk_runs r JOIN users u ON u.id = r.started_by"
                " WHERE (r.started_by = :actor OR EXISTS (SELECT 1 FROM invitation_dispatches d JOIN households h ON h.id = d.household_id"
                f" WHERE d.bulk_run_id = r.id AND {clause})){only} ORDER BY r.started_at DESC, r.id"
            ),
            {**params, "actor": actor.id, "run": run_id},
        ).all()
        counts: dict = {r.id: dict.fromkeys(STATUSES, 0) for r in rows}
        households: dict = {}
        for c in conn.execute(
            sa.text(
                "SELECT d.bulk_run_id AS run, d.status, count(*) AS n FROM invitation_dispatches d JOIN households h ON h.id = d.household_id"
                f" WHERE d.bulk_run_id = ANY(:runs) AND {clause} GROUP BY 1, 2"
            ),
            {**params, "runs": [r.id for r in rows]},
        ):
            counts[c.run][c.status] = c.n
        for c in conn.execute(
            sa.text(
                "SELECT d.bulk_run_id AS run, count(DISTINCT d.household_id) AS n FROM invitation_dispatches d"
                f" JOIN households h ON h.id = d.household_id WHERE d.bulk_run_id = ANY(:runs) AND {clause} GROUP BY 1"
            ),
            {**params, "runs": [r.id for r in rows]},
        ):
            households[c.run] = c.n
        names = {
            "inviter_id": "SELECT name FROM users WHERE id = :id",
            "ceremony_id": f"SELECT {ceremonies.name_sql(':id')}",
        }

        def filter_names(filters: dict) -> dict:
            return {
                key.removesuffix("_id"): conn.execute(sa.text(sql), {"id": uuid.UUID(filters[key])}).scalar()
                for key, sql in names.items() if key in filters
            }

        return [
            {
                "id": str(r.id), "started_at": r.started_at.isoformat(), "started_by": {"id": str(r.started_by), "name": r.by_name},
                "filters": r.filters, "filter_names": filter_names(r.filters), "sending_account": r.sending_account,
                "cancelled_at": r.cancelled_at.isoformat() if r.cancelled_at else None,
                "households": households.get(r.id, 0), "emails": sum(counts[r.id].values()), "counts": counts[r.id],
            }
            for r in rows
        ]

    def list(self, actor, reach: Reach) -> list[dict]:
        with self._engine.connect() as conn:
            return self._runs(conn, actor, reach)

    def summary_of(self, actor, reach: Reach, run_id: uuid.UUID) -> dict:
        with self._engine.connect() as conn:
            found = self._runs(conn, actor, reach, run_id)
        if not found:
            raise NotFound
        return found[0]

    def detail(self, actor, reach: Reach, run_id: uuid.UUID) -> dict:
        run = self.summary_of(actor, reach, run_id)
        clause, params = reach.clause("h")
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT h.id, h.name, d.status, d.status_at, c.value, g.name AS guest_name,"
                    " CASE WHEN d.status = 'cancelled' THEN (SELECT se.detail_code FROM dispatch_status_events se"
                    " WHERE se.dispatch_id = d.id AND se.status = 'cancelled' ORDER BY se.seq DESC LIMIT 1) END AS reason,"
                    # The badge only while the Household still has that address.
                    " CASE WHEN EXISTS (SELECT 1 FROM household_contacts hc WHERE hc.household_id = d.household_id"
                    " AND hc.contact_id = d.contact_id AND hc.removed_at IS NULL) THEN c.bounce_state ELSE 'none' END AS bounce_state"
                    " FROM invitation_dispatches d"
                    " JOIN households h ON h.id = d.household_id LEFT JOIN contacts c ON c.id = d.contact_id"
                    " LEFT JOIN guests g ON g.id = d.guest_id AND g.household_id = d.household_id"
                    f" WHERE d.bulk_run_id = :run AND {clause} ORDER BY lower(h.name), h.id, c.value, d.id"
                ),
                {**params, "run": run_id},
            ).all()
        households: dict = {}
        for r in rows:
            entry = households.setdefault(r.id, {"household_id": str(r.id), "name": r.name, "emails": []})
            entry["emails"].append(
                {"address": r.value, "guest": r.guest_name, "status": r.status, "at": r.status_at.isoformat(), "reason": r.reason,
                 "bounce_state": r.bounce_state or "none"}
            )
        return {**run, "households": list(households.values())}

    def cancel(self, actor, reach: Reach, run_id: uuid.UUID) -> int:
        """Withdraw the run's still-queued emails to Households in reach; returns how many."""
        self.summary_of(actor, reach, run_id)
        clause, params = reach.clause("h")
        now = self._clock()
        with self._engine.begin() as conn:
            # Waits for a hand-over in progress, then skips what it sent.
            rows = conn.execute(
                sa.text(
                    "SELECT e.id AS email, d.id AS dispatch FROM emails e JOIN invitation_dispatches d ON d.email_id = e.id"
                    " JOIN households h ON h.id = d.household_id"
                    f" WHERE d.bulk_run_id = :run AND e.status = 'queued' AND {clause} ORDER BY e.seq FOR UPDATE OF e"
                ),
                {**params, "run": run_id},
            ).all()
            for row in rows:
                conn.execute(
                    sa.text(
                        "UPDATE emails SET status = 'cancelled', status_history = status_history ||"
                        " jsonb_build_array(jsonb_build_object('status', 'cancelled', 'at', CAST(:at AS text))) WHERE id = :id"
                    ),
                    {"at": now.isoformat(), "id": row.email},
                )
                self._log.record_status_on(conn, row.dispatch, "cancelled", at=now, source="sender")
            if rows:
                conn.execute(
                    sa.text(
                        "UPDATE bulk_runs r SET cancelled_at = :now, cancelled_by = :by WHERE r.id = :run AND r.cancelled_at IS NULL"
                        " AND NOT EXISTS (SELECT 1 FROM invitation_dispatches d WHERE d.bulk_run_id = r.id AND d.status = 'queued')"
                    ),
                    {"now": now, "by": actor.id, "run": run_id},
                )
        return len(rows)


# --- At hand-over ------------------------------------------------------------------------------


def render(conn: sa.Connection, ref_id: str, context: RenderContext) -> PlainMessage | None:
    if context.links is None or context.public_address is None:
        raise RenderNotReady
    row = conn.execute(
        sa.text(
            "SELECT d.id, d.household_id, d.contact_id, d.guest_id, d.language, d.sender_id, d.bulk_run_id, u.name AS sender_name, br.started_at, br.filters, hc.owner_guest_id"
            " FROM invitation_dispatches d JOIN users u ON u.id = d.sender_id JOIN emails e ON e.id = d.email_id"
            " JOIN bulk_runs br ON br.id = d.bulk_run_id"
            " JOIN households h ON h.id = d.household_id AND h.removed_at IS NULL AND h.planning_status = 'accepted'"
            " JOIN household_contacts hc ON hc.household_id = d.household_id AND hc.contact_id = d.contact_id AND hc.removed_at IS NULL"
            " JOIN contacts c ON c.id = d.contact_id AND c.value = e.recipient"
            " WHERE d.id = CAST(:id AS uuid)"
        ),
        {"id": ref_id},
    ).one_or_none()
    if row is None or unusable_contacts(conn, [row.contact_id]):
        return None
    guest = guests_written_to(conn, Households(context.engine, context.now), row.household_id).get(row.contact_id)
    if (guest.guest_id if guest else None) != row.guest_id:
        return None  # the address now belongs to someone else, or to the Household: the next run picks it up
    if "send_again" not in row.filters:
        # Another send since Confirm may have done the Household. A Household Link email after another
        # Household Link is caught below, by the link's replacement.
        if guest and _sent_since(conn, row, guest_link=False):
            return None
        if not guest and row.owner_guest_id and _sent_since(conn, row, guest_link=True):
            return None  # a minor's or an uninvited adult's own address is nobody left to reach
    ceremony_ids = guest.ceremony_ids if guest else invited_ceremony_ids(conn, row.household_id)
    if not ceremony_ids:
        return None
    links = LinkManagement(context.engine, context.links, context.now, context.app_origin)
    try:
        link = links.sendable_link(
            row.household_id, row.guest_id, actor_id=row.sender_id, once=f"bulk-run:{row.bulk_run_id}", since=row.started_at
        )
    except NotFound:
        return None
    except LinkWithdrawn as withdrawn:
        raise Withdrawn(withdrawn.code) from None
    cards = invitation_cards(
        conn, row.household_id, row.language, context.public_address, guest.ceremony_ids if guest else None
    ).cards
    message = compose_message(
        conn, row.household_id, row.language, row.sender_name, link.address, cards=cards, guest_id=row.guest_id
    )
    # The log records what actually went, which may differ from what was chosen at Confirm.
    conn.execute(sa.text("DELETE FROM dispatch_ceremonies WHERE dispatch_id = :d"), {"d": row.id})
    for position, ceremony_id in enumerate(ceremony_ids):
        conn.execute(
            sa.text("INSERT INTO dispatch_ceremonies (dispatch_id, ceremony_id, position) VALUES (:d, :c, :p)"),
            {"d": row.id, "c": ceremony_id, "p": position},
        )
    conn.execute(sa.text("DELETE FROM dispatch_assets WHERE dispatch_id = :d"), {"d": row.id})
    for card in cards:
        conn.execute(
            sa.text("INSERT INTO dispatch_assets (dispatch_id, asset_id, how) VALUES (:d, :a, 'linked')"), {"d": row.id, "a": card.id}
        )
    # The wording may have changed since Confirm.
    conn.execute(
        sa.text("UPDATE invitation_dispatches SET message_version = :v WHERE id = :d"),
        {"v": message.message_version, "d": row.id},
    )
    footer = unsubscribe_line(conn, row.language)
    conn.commit()
    return PlainMessage(message.subject, message.text, unsubscribe_line=footer)


def _sent_since(conn: sa.Connection, row, *, guest_link: bool) -> bool:
    """Whether a Guest Link (else a Household Link) has gone, by another send, since the run `row`
    belongs to was confirmed."""
    return conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM invitation_dispatches WHERE household_id = :h"
            f" AND guest_id IS {'NOT NULL' if guest_link else 'NULL'}"
            f" AND status NOT IN ({_NOT_COUNTED_SQL}) AND bulk_run_id IS DISTINCT FROM :run AND created_at > :since)"
        ),
        {"h": row.household_id, "run": row.bulk_run_id, "since": row.started_at},
    ).scalar_one()


def settled(conn: sa.Connection, ref_id: str, status: str, *, at, account, provider, provider_message_id, error_code) -> None:
    """The Email Queue's outcome, written to the Dispatch in the same transaction."""
    clock = lambda: at  # noqa: E731
    Dispatches(conn.engine, clock).record_status_on(
        conn, uuid.UUID(ref_id), status, at=at, provider=provider, provider_message_id=provider_message_id,
        detail_code=error_code, sending_account=account,
    )


for _kind in (KIND, GUEST_KIND):
    register_renderer(_kind, render)
    register_outcome(_kind, settled)
