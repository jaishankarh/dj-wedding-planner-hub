"""The Dispatch module: the Dispatch log (Spec 4.4, #214), the only writer and reader of
Invitation Dispatches, for every mode and Channel.

    log = Dispatches(engine, clock)
    log.record(household_id=, channel=, mode=, sender_id=, language=, message_version=, client_id=,
               contact_id=, ceremonies=, assets=, send_run_id=, sending_account=, email_stream=,
               provider=, provider_message_id=, status=)            -> Recorded(id, created)
    log.record_on(conn, ...)                                        the same, in the caller's transaction
                                                                    (Bulk also: bulk_run_id=, email_id=)
    log.record_status(dispatch_id, status, at=, source=, provider_event_id=, detail_code=,
                      provider=, provider_message_id=, moves=True)  -> True, or False for a repeat
    log.record_status_on(conn, dispatch_id, status, ...)            the same, in the caller's transaction
    log.mark_not_sent(dispatch_id, by=, manages=False)              Personal only
    log.history(household_id)                                       newest first, with status events
    log.invitation_status(household_id)                             -> {"status", "mode"}
    log.status_query(conn, reach)                                   -> (SQL, params): household_id, status, mode, unreached
    log.households_by_status(conn, reach, status=, proposer=)       -> (FROM, WHERE, params): `st` and `h`
    left_to_reach(conn, households, household_id)                   -> [Target]: who is still to be sent theirs
    left_to_reach_many(conn, households, household_ids)             -> {household_id: [Target]}
    part_sent(conn, households)                                     -> {household_id: [Target]}

`record` takes only a live, accepted Household (`households.NotFound` otherwise), a Contact that
belongs to it and fits the Channel (a Signal or Telegram share may name none, if the Household has a
phone with that app), and Ceremonies the Household is invited to. A Personal record with `guest_id`
(one Guest's Guest Link) needs an adult, that Guest's own Contact (always named) and their own
Ceremonies. It is idempotent on `client_id`, so a retried tap never makes
two Dispatches. `record_status` is for Spec 4.5's Bulk events: idempotent on `provider_event_id`,
and the current status only ever moves forward (`_RANK`); a late or duplicate event is kept as
history. **Invitation status** is derived, never stored: the latest Dispatch that isn't `not_sent`,
`failed` or `cancelled`, or `some_sent` while someone is left to reach (unless it is `bounced`, or every
such Dispatch is still `queued`: then nothing has left, and it is `queued`; `unreached` stays true).
Callers check reach first (`require_household`), and `status_query` joins it.

**Left to reach** (nobody gets a second Invitation unless a person chooses to send again). A Household
Link sent does the whole Household, and so does nothing sent being nothing to add to: `left_to_reach`
answers only for a Household sent Guest Links alone. Left then are each invited adult with a usable
Contact of their own who hasn't been sent their link, and the usable Contacts with no owner (for the
Household Link). A Contact already written to is never counted again, and neither is a bouncing one.
One send, by any Channel, reaches a person.

No method checks the message: the log never holds its text, the Household Link or a Contact value.
Nothing here logs; the route layer logs ids and codes only (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa

from . import ceremonies as programme
from . import schedule_changes
from .access import Reach
from .households import Households, NotFound
from .invitation_message import invited_ceremony_ids
from .invitation_recipients import InvitedAdult, invited_adults, takes_guest_link
from .invitations import ANY_INVITED_SQL, invited_in_household, invited_in_households

CHANNELS = ("email", "whatsapp", "signal", "telegram", "hand_delivery", "post_courier")
PERSONAL_CHANNELS = ("email", "whatsapp", "signal", "telegram")
NEEDS_CONTACT = ("email", "whatsapp")  # a Signal or Telegram share may let the sender pick the chat
PHONE_APPS = ("whatsapp", "signal", "telegram")
LANGUAGES = ("en", "kn", "ta", "hi")
NO_PROPOSER = "none"  # the Households with no Proposer
SENDING_ACCOUNTS = ("wedding_domain", "gmail")
SOURCES = ("tap", "sender", "provider")
FIRST_BULK_STATUSES = ("queued", "handed_over")
# Forward-only order of a Bulk Dispatch's status.
# `cancelled` ends a queued one: nothing moves a Dispatch on from it.
_RANK = {"queued": 0, "cancelled": 1, "handed_over": 1, "failed": 2, "delivered": 3, "bounced": 4, "complained": 5}
# Dispatches that don't count as having told the Household.
NOT_COUNTED = ("not_sent", "failed", "cancelled")
_NOT_COUNTED_SQL = ", ".join(f"'{s}'" for s in NOT_COUNTED)


class Refused(Exception):
    """A Dispatch or status that doesn't fit; `code` names why, never the value."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class NotAllowed(Exception):
    """Only the sender or a Manage Invitations holder may mark a Dispatch Not sent."""


@dataclass(frozen=True)
class Recorded:
    id: uuid.UUID
    created: bool


@dataclass(frozen=True)
class Target:
    """One message still to be sent: `guest`'s own Guest Link, or with no guest the Household Link."""

    guest: InvitedAdult | None
    contact_ids: tuple[uuid.UUID, ...]  # the only Contacts to offer for it

    @property
    def name(self) -> str:
        """How a request names it: `household`, or the Guest's id."""
        return str(self.guest.guest_id) if self.guest else "household"


def left_to_reach(
    conn: sa.Connection, households: Households, household_id: uuid.UUID, but: Sequence[uuid.UUID] = (),
    *, bouncing: bool = False,
) -> list[Target]:
    """Empty when nothing has been sent, when the Household Link has, or when everybody is reached.
    `but` are the `client_id`s of sends to leave out: the sheet that made them reading its message again.
    `bouncing` counts a bouncing email too, for a list that names it as one it can't write to."""
    return left_to_reach_many(conn, households, [household_id], but, bouncing=bouncing).get(household_id, [])


def left_to_reach_many(
    conn: sa.Connection, households: Households, household_ids: list, but: Sequence[uuid.UUID] = (),
    *, bouncing: bool = False,
) -> dict[uuid.UUID, list[Target]]:
    """`left_to_reach` (the one rule) for many Households, in the same number of queries however many:
    {household_id: [Target]}, those with nobody left out."""
    sent: dict = {}
    for d in conn.execute(
        sa.text(
            "SELECT household_id, contact_id, guest_id FROM invitation_dispatches"
            f" WHERE household_id = ANY(:ids) AND status NOT IN ({_NOT_COUNTED_SQL})"
            " AND (client_id IS NULL OR client_id <> ALL(CAST(:but AS uuid[])))"
        ),
        {"ids": list(household_ids), "but": list(but)},
    ):
        sent.setdefault(d.household_id, []).append(d)
    open_ids = [h for h, found in sent.items() if all(d.guest_id is not None for d in found)]
    if not open_ids:
        return {}
    known = households.for_links(conn, open_ids)
    invited = invited_in_households(conn, open_ids)
    anything = set(conn.execute(
        sa.text(f"SELECT ai.household_id FROM ({ANY_INVITED_SQL}) ai WHERE ai.household_id = ANY(:ids)"), {"ids": open_ids}
    ).scalars())
    usable: dict = {}
    for contact in conn.execute(
        sa.text(
            "SELECT hc.household_id, c.id, hc.owner_guest_id FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
            " WHERE hc.household_id = ANY(:ids) AND hc.removed_at IS NULL"
            " AND (c.kind = 'email' AND (:bouncing OR c.bounce_state = 'none')"
            " OR c.kind = 'phone' AND cardinality(c.apps) > 0) ORDER BY c.kind, c.value, c.id"
        ),
        {"ids": open_ids, "bouncing": bouncing},
    ):
        usable.setdefault(contact.household_id, []).append(contact)
    left: dict = {}
    for household_id in open_ids:
        if household_id not in known or household_id not in anything:
            continue
        adults = invited_adults(known[household_id]["guests"], invited.get(household_id, {}))
        reached = {d.guest_id for d in sent[household_id]}
        written_to = {d.contact_id for d in sent[household_id]}
        found: dict = {}
        for contact in usable.get(household_id, []):
            if contact.id not in written_to:
                found.setdefault(contact.owner_guest_id, []).append(contact.id)
        targets = [
            Target(adult, tuple(found[guest_id]))
            for guest_id, adult in adults.items()
            if guest_id in found and guest_id not in reached
        ]
        # People first: the Household Link does the whole Household, so it would drop anyone not yet sent theirs.
        if None in found:
            targets.append(Target(None, tuple(found[None])))
        if targets:
            left[household_id] = targets
    return left


def part_sent(conn: sa.Connection, households: Households) -> dict[uuid.UUID, list[Target]]:
    """Every live Household with someone left to reach."""
    sent_guest_links_only = conn.execute(
        sa.text(
            "SELECT d.household_id FROM invitation_dispatches d JOIN households h ON h.id = d.household_id"
            f" AND h.removed_at IS NULL WHERE d.status NOT IN ({_NOT_COUNTED_SQL})"
            " GROUP BY d.household_id HAVING bool_and(d.guest_id IS NOT NULL)"
        )
    ).scalars().all()
    return left_to_reach_many(conn, households, sent_guest_links_only)


def status_condition(wanted: str) -> str:
    """A condition on `status_query`'s row `st`, for one status filter (bound as `:invitation_status`).
    `to_send` is everyone a fresh send is still for: nothing sent, or someone left to reach."""
    if wanted == "to_send":
        return "(st.status = 'not_sent' OR st.unreached)"
    return "st.status = :invitation_status"


def _status_sql(alias: str = "h") -> str:
    """The Invitation status and mode of the `households` row `alias`. Bounced means the latest bounce
    stands: no Dispatch after it got through, and none is the latest to another address the Household
    still has (so one Guest's bounce doesn't hide the others' Invitations). An older Dispatch with no
    address, or to one since removed, never hides a bounce. A Dispatch is as old as its Bulk Run.
    `gone` is false while every counted Dispatch is still queued: nothing has left yet."""
    newest = "coalesce(br.started_at, i.created_at) DESC, i.created_at DESC, i.seq DESC"
    return (
        "SELECT CASE d.status WHEN 'queued' THEN 'queued' WHEN 'opened' THEN 'sent'"
        " WHEN 'handed_over' THEN 'sent' WHEN 'delivered' THEN 'delivered' ELSE 'bounced' END AS status, d.mode, d.gone"
        # `age` 1 is the newest; `bounce_age` is the newest bounce's.
        " FROM (SELECT a.*, min(a.age) FILTER (WHERE a.bounced) OVER () AS bounce_age,"
        " bool_or(a.status <> 'queued') OVER () AS gone FROM ("
        " SELECT i.status, i.mode, i.status IN ('bounced', 'complained') AS bounced,"
        f" row_number() OVER (ORDER BY {newest}) AS age,"
        f" row_number() OVER (PARTITION BY i.contact_id ORDER BY {newest}) = 1 AND EXISTS (SELECT 1"
        " FROM household_contacts hc WHERE hc.household_id = i.household_id AND hc.contact_id = i.contact_id"
        " AND hc.removed_at IS NULL) AS latest_to_address"
        " FROM invitation_dispatches i LEFT JOIN bulk_runs br ON br.id = i.bulk_run_id"
        f" WHERE i.household_id = {alias}.id AND i.status NOT IN ({_NOT_COUNTED_SQL})) a) d"
        # What got through and still counts, else the bounce.
        " ORDER BY CASE WHEN d.bounced THEN 1"
        " WHEN d.latest_to_address OR d.bounce_age IS NULL OR d.age < d.bounce_age THEN 0 ELSE 2 END, d.age LIMIT 1"
    )


def reach_of_ceremony(conn: sa.Connection, ceremony_id) -> dict:
    """Spec 3.1's reach: the live Households already sent an Invitation listing this Ceremony."""
    households = conn.execute(
        sa.text(
            "SELECT count(DISTINCT d.household_id) FROM invitation_dispatches d"
            " JOIN dispatch_ceremonies dc ON dc.dispatch_id = d.id"
            " JOIN households h ON h.id = d.household_id AND h.removed_at IS NULL"
            f" WHERE dc.ceremony_id = :c AND d.status NOT IN ({_NOT_COUNTED_SQL})"
        ),
        {"c": ceremony_id},
    ).scalar_one()
    return {"households": households, "no_invitations_sent_yet": households == 0}


schedule_changes.set_reach_provider(reach_of_ceremony)


class Dispatches:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock
        self._households = Households(engine, clock)

    # --- writes ---------------------------------------------------------------------------------

    def record(self, **dispatch) -> Recorded:
        with self._engine.begin() as conn:
            return self.record_on(conn, **dispatch)

    def record_on(
        self, conn: sa.Connection, *, household_id: uuid.UUID, channel: str, mode: str, sender_id: uuid.UUID,
        language: str, message_version: str, client_id: uuid.UUID, contact_id: uuid.UUID | None = None,
        ceremonies: list = (), assets: list = (), send_run_id: uuid.UUID | None = None,
        sending_account: str | None = None, email_stream: str | None = None, provider: str | None = None,
        provider_message_id: str | None = None, status: str | None = None,
        bulk_run_id: uuid.UUID | None = None, email_id: uuid.UUID | None = None,
        guest_id: uuid.UUID | None = None,
    ) -> Recorded:
        """One Dispatch and its first status event. `assets` are (asset_id, "attached"|"linked")."""
        found = self._by_client_id(conn, client_id, household_id, sender_id)
        if found is not None:
            return found
        self._households.lock(conn, household_id)
        bulk_fields = (sending_account, email_stream, provider, provider_message_id, status, bulk_run_id, email_id)
        if mode == "personal":
            if channel not in PERSONAL_CHANNELS:
                raise Refused("invalid_channel")
            if any(v is not None for v in bulk_fields):
                raise Refused("invalid_mode_fields")
            status, source = "opened", "tap"
        elif mode == "bulk":
            if channel != "email":
                raise Refused("invalid_channel")
            status = status or "queued"
            if sending_account not in SENDING_ACCOUNTS or status not in FIRST_BULK_STATUSES:
                raise Refused("invalid_mode_fields")
            source = "provider"
        else:  # Hand Delivery and Post/Courier: Spec 5.2 adds their statuses
            raise Refused("invalid_channel")
        if language not in LANGUAGES:
            raise Refused("invalid_language")
        if not isinstance(message_version, str) or not 0 < len(message_version) <= 64:
            raise Refused("invalid_message_version")
        if guest_id is not None:
            self._check_guest(conn, household_id, mode, guest_id)
        own = guest_id if mode == "personal" else None
        self._check_contact(conn, household_id, channel, mode, contact_id, owner=own)
        ceremonies = list(dict.fromkeys(ceremonies))
        if own is None:
            invited = set(invited_ceremony_ids(conn, household_id))
        else:
            invited = set(invited_in_household(conn, household_id).get(guest_id, []))
        if not invited and mode == "personal":
            raise Refused("no_invitations")
        if not invited.issuperset(ceremonies):
            raise Refused("invalid_ceremonies")
        assets = list(dict(assets).items())
        self._check_assets(conn, assets, invited)
        now, dispatch_id = self._clock(), uuid.uuid4()
        made = conn.execute(
            sa.text(
                "INSERT INTO invitation_dispatches (id, household_id, channel, mode, sender_id, contact_id, language,"
                " message_version, send_run_id, client_id, sending_account, email_stream, provider,"
                " provider_message_id, status, status_at, created_at, bulk_run_id, email_id, guest_id)"
                " VALUES (:id, :household, :channel, :mode, :sender, :contact, :language, :version, :run, :client,"
                " :account, :stream, :provider, :message, :status, :now, :now, :bulk_run, :email, :guest)"
                " ON CONFLICT (client_id) DO NOTHING RETURNING id"
            ),
            {
                "id": dispatch_id, "household": household_id, "channel": channel, "mode": mode, "sender": sender_id,
                "contact": contact_id, "language": language, "version": message_version, "run": send_run_id,
                "client": client_id, "account": sending_account, "stream": email_stream, "provider": provider,
                "message": provider_message_id, "status": status, "now": now, "bulk_run": bulk_run_id, "email": email_id, "guest": guest_id,
            },
        ).first()
        if made is None:  # the same client id, recorded at the same moment
            return self._by_client_id(conn, client_id, household_id, sender_id)
        for position, ceremony_id in enumerate(ceremonies):
            conn.execute(
                sa.text("INSERT INTO dispatch_ceremonies (dispatch_id, ceremony_id, position) VALUES (:d, :c, :p)"),
                {"d": dispatch_id, "c": ceremony_id, "p": position},
            )
        for asset_id, how in assets:
            conn.execute(
                sa.text("INSERT INTO dispatch_assets (dispatch_id, asset_id, how) VALUES (:d, :a, :how)"),
                {"d": dispatch_id, "a": asset_id, "how": how},
            )
        self._event(conn, dispatch_id, status, now, source)
        return Recorded(dispatch_id, True)

    def record_status(self, dispatch_id: uuid.UUID, status: str, **event) -> bool:
        """Appends a status event to a Bulk Dispatch and, unless it is behind the current status or
        `moves` is False (a transient bounce, a delay), makes it current. False for a repeated event."""
        with self._engine.begin() as conn:
            return self.record_status_on(conn, dispatch_id, status, **event)

    def record_status_on(
        self, conn: sa.Connection, dispatch_id: uuid.UUID, status: str, *, at: datetime, source: str = "provider",
        provider_event_id: str | None = None, detail_code: str | None = None, provider: str | None = None,
        provider_message_id: str | None = None, moves: bool = True, sending_account: str | None = None,
    ) -> bool:
        if status not in _RANK or source not in SOURCES:
            raise Refused("invalid_status")
        row = self._locked(conn, dispatch_id)
        if row.mode != "bulk":
            raise Refused("not_bulk")
        if not self._event(conn, dispatch_id, status, at, source, provider_event_id, detail_code):
            return False
        conn.execute(
            sa.text(
                "UPDATE invitation_dispatches SET provider = coalesce(:provider, provider),"
                " provider_message_id = coalesce(:message, provider_message_id),"
                " sending_account = coalesce(:account, sending_account) WHERE id = :id"
            ),
            {"id": dispatch_id, "provider": provider, "message": provider_message_id, "account": sending_account},
        )
        if moves and row.status != "cancelled" and _RANK[status] > _RANK[row.status]:
            self._move(conn, dispatch_id, status, at)
        return True

    def mark_not_sent(self, dispatch_id: uuid.UUID, *, by: uuid.UUID, manages: bool = False) -> None:
        """"I didn't send it": Personal only, by its sender or (`manages`) a Manage Invitations holder."""
        with self._engine.begin() as conn:
            row = self._locked(conn, dispatch_id)
            if row.sender_id != by and not manages:
                raise NotAllowed
            if row.mode != "personal":
                raise Refused("not_personal")
            if row.status == "not_sent":
                return
            now = self._clock()
            self._event(conn, dispatch_id, "not_sent", now, "sender")
            self._move(conn, dispatch_id, "not_sent", now)

    # --- reads ----------------------------------------------------------------------------------

    def household_of(self, dispatch_id: uuid.UUID) -> uuid.UUID | None:
        with self._engine.connect() as conn:
            return conn.execute(
                sa.text("SELECT household_id FROM invitation_dispatches WHERE id = :id"), {"id": dispatch_id}
            ).scalar()

    def history(self, household_id: uuid.UUID) -> list[dict]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT d.id, d.channel, d.mode, d.sender_id, u.name AS sender_name, c.kind AS contact_kind,"
                    " d.language, d.status, d.created_at, d.sending_account, g.id AS guest_id, g.name AS guest_name"
                    " FROM invitation_dispatches d JOIN users u ON u.id = d.sender_id"
                    " LEFT JOIN contacts c ON c.id = d.contact_id"
                    # Named only while still this Household's Guest.
                    " LEFT JOIN guests g ON g.id = d.guest_id AND g.household_id = d.household_id"
                    " WHERE d.household_id = :h ORDER BY d.created_at DESC, d.seq DESC"
                ),
                {"h": household_id},
            ).all()
            ids = [r.id for r in rows]
            listed: dict = {}
            for r in conn.execute(
                sa.text(
                    f"SELECT dc.dispatch_id, dc.ceremony_id AS id, {programme.name_sql('dc.ceremony_id')} AS name"
                    " FROM dispatch_ceremonies dc WHERE dc.dispatch_id = ANY(:ids) ORDER BY dc.position"
                ),
                {"ids": ids},
            ):
                listed.setdefault(r.dispatch_id, []).append({"id": str(r.id), "name": r.name})
            assets: dict = {}
            for r in conn.execute(
                sa.text("SELECT dispatch_id, asset_id, how FROM dispatch_assets WHERE dispatch_id = ANY(:ids)"), {"ids": ids}
            ):
                assets.setdefault(r.dispatch_id, []).append({"id": str(r.asset_id), "how": r.how})
            events: dict = {}
            for r in conn.execute(
                sa.text(
                    "SELECT dispatch_id, status, at, source, detail_code FROM dispatch_status_events"
                    " WHERE dispatch_id = ANY(:ids) ORDER BY seq"
                ),
                {"ids": ids},
            ):
                events.setdefault(r.dispatch_id, []).append(
                    {"status": r.status, "at": r.at.isoformat(), "source": r.source, "detail_code": r.detail_code}
                )
        return [
            {
                "id": str(r.id), "channel": r.channel, "mode": r.mode,
                "sender": {"id": str(r.sender_id), "name": r.sender_name},
                "guest": {"id": str(r.guest_id), "name": r.guest_name} if r.guest_id else None,
                "contact_kind": r.contact_kind, "language": r.language, "status": r.status,
                "sending_account": r.sending_account, "at": r.created_at.isoformat(),
                "ceremonies": listed.get(r.id, []), "assets": assets.get(r.id, []), "events": events.get(r.id, []),
            }
            for r in rows
        ]

    def invitation_status(self, household_id: uuid.UUID) -> dict:
        with self._engine.connect() as conn:
            left = bool(left_to_reach(conn, self._households, household_id))
            row = conn.execute(
                sa.text(f"SELECT s.status, s.mode, s.gone FROM households h LEFT JOIN LATERAL ({_status_sql('h')}) s ON true WHERE h.id = :h"),
                {"h": household_id},
            ).one_or_none()
        if row is None:
            return {"status": "not_sent", "mode": None}
        status = "some_sent" if left and row.gone and row.status != "bounced" else row.status or "not_sent"
        return {"status": status, "mode": row.mode}

    def status_query(self, conn: sa.Connection, reach: Reach) -> tuple[str, dict]:
        """(SQL, params) giving every live Household in `reach` with columns `household_id`, `status`
        (`not_sent`, `some_sent`, `queued`, `sent`, `delivered`, `bounced`), `mode` and `unreached`
        (someone is left to reach), to join."""
        clause, params = reach.clause("sh")
        unreached = "sh.id = ANY(CAST(:part_sent AS uuid[]))"
        return (
            f"SELECT sh.id AS household_id, CASE WHEN {unreached} AND s.gone AND s.status <> 'bounced'"
            f" THEN 'some_sent' ELSE coalesce(s.status, 'not_sent') END AS status, s.mode, {unreached} AS unreached"
            f" FROM households sh LEFT JOIN LATERAL ({_status_sql('sh')}) s ON true WHERE sh.removed_at IS NULL AND {clause}",
            {**params, "part_sent": list(part_sent(conn, self._households))},
        )

    def households_by_status(
        self, conn: sa.Connection, reach: Reach, *, status: str | None = None, proposer: str | None = None
    ) -> tuple[str, str, dict]:
        """(FROM, WHERE, params): `status_query` as `st` joined to `households h`, narrowed to one
        status filter (`status_condition`) and to a Proposer (a User id, or "none" for no Proposer).
        None means any."""
        status_sql, params = self.status_query(conn, reach)
        where = ["TRUE"]
        if status is not None:
            where.append(status_condition(status))
            params["invitation_status"] = status
        if proposer == NO_PROPOSER:
            where.append("h.proposer_id IS NULL")
        elif proposer is not None:
            where.append("h.proposer_id = :proposer")
            params["proposer"] = uuid.UUID(proposer)
        return f"FROM ({status_sql}) st JOIN households h ON h.id = st.household_id", " AND ".join(where), params

    # --- private --------------------------------------------------------------------------------

    @staticmethod
    def _by_client_id(conn, client_id, household_id, sender_id) -> Recorded | None:
        row = conn.execute(
            sa.text("SELECT id, household_id, sender_id FROM invitation_dispatches WHERE client_id = :c"), {"c": client_id}
        ).one_or_none()
        if row is None:
            return None
        if row.household_id != household_id or row.sender_id != sender_id:
            raise Refused("client_id_used")
        return Recorded(row.id, False)

    def _check_guest(self, conn, household_id, mode: str, guest_id) -> None:
        """A live Guest of the Household; for a Personal send (a new Guest Link) also an adult."""
        household = self._households.for_link(conn, household_id)
        guest = next((g for g in household["guests"] if g["id"] == guest_id), None)
        if guest is None:
            raise Refused("invalid_guest")
        if mode == "personal" and not takes_guest_link(guest):
            raise Refused("minor_no_guest_link")

    @staticmethod
    def _check_contact(conn, household_id, channel: str, mode: str, contact_id, *, owner=None) -> None:
        """With `owner` (a Personal send to one Guest) the Contact must be that Guest's own."""
        if contact_id is None:
            if channel in NEEDS_CONTACT or mode == "bulk" or owner is not None:
                raise Refused("invalid_contact")
            # A share where the sender picks the chat: the Household must still be reachable on that app.
            reachable = conn.execute(
                sa.text(
                    "SELECT 1 FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                    " WHERE hc.household_id = :h AND hc.removed_at IS NULL AND c.kind = 'phone' AND :app = ANY(c.apps)"
                    " LIMIT 1"
                ),
                {"h": household_id, "app": channel},
            ).first()
            if reachable is None:
                raise Refused("invalid_channel")
            return
        row = conn.execute(
            sa.text(
                "SELECT c.kind, c.apps, hc.owner_guest_id FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                " WHERE hc.household_id = :h AND hc.contact_id = :c AND hc.removed_at IS NULL"
            ),
            {"h": household_id, "c": contact_id},
        ).one_or_none()
        if row is None or (owner is not None and row.owner_guest_id != owner):
            raise Refused("invalid_contact")
        fits = row.kind == "email" if channel == "email" else row.kind == "phone" and channel in row.apps
        if not fits:
            raise Refused("invalid_contact")

    @staticmethod
    def _check_assets(conn, assets: list, invited: set) -> None:
        """Each is a Ceremony Asset of a Ceremony the Household is invited to, `attached` or `linked`."""
        if not assets:
            return
        found = conn.execute(
            sa.text("SELECT count(*) FROM ceremony_assets WHERE id = ANY(:ids) AND ceremony_id = ANY(:invited)"),
            {"ids": [a for a, _ in assets], "invited": list(invited)},
        ).scalar_one()
        if found != len(assets) or any(how not in ("attached", "linked") for _, how in assets):
            raise Refused("invalid_assets")

    @staticmethod
    def _locked(conn, dispatch_id):
        row = conn.execute(
            sa.text("SELECT mode, status, sender_id FROM invitation_dispatches WHERE id = :id FOR UPDATE"), {"id": dispatch_id}
        ).one_or_none()
        if row is None:
            raise NotFound
        return row

    @staticmethod
    def _move(conn, dispatch_id, status: str, at: datetime) -> None:
        conn.execute(
            sa.text("UPDATE invitation_dispatches SET status = :s, status_at = :at WHERE id = :id"),
            {"id": dispatch_id, "s": status, "at": at},
        )

    @staticmethod
    def _event(conn, dispatch_id, status, at, source, provider_event_id=None, detail_code=None) -> bool:
        return conn.execute(
            sa.text(
                "INSERT INTO dispatch_status_events (id, dispatch_id, status, at, source, provider_event_id, detail_code)"
                " VALUES (:id, :d, :s, :at, :source, :event, :detail)"
                " ON CONFLICT (provider_event_id) DO NOTHING RETURNING id"
            ),
            {"id": uuid.uuid4(), "d": dispatch_id, "s": status, "at": at, "source": source,
             "event": provider_event_id, "detail": detail_code},
        ).first() is not None
