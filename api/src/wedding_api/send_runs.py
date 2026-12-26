"""Send Runs (Spec 4.4, #217): a sender's walk, one tap per item, through a snapshot of items.

    runs = SendRuns(engine, clock, InvitationItems(engine, clock))
    runs.start(owner_id, reach, filter)        -> state
    runs.current(owner_id, reach)              -> state, or {"run": None}
    runs.skip(run_id, owner_id, reach, item_id)                          -> (state, skipped)
    runs.pause / resume / finish(run_id, owner_id, reach)                -> state
    runs.holds(run_id, owner_id, item_id)      whether this person's run lists this item

The walker knows nothing of Households: an **item source** (`kind`, `snapshot`, `read`) gives the
items and how each stands now, so Spec 5.4's Notice Run can bring its own. `snapshot` answers the
ordered item ids at the start; `read` answers, for those still in the caller's reach, one `Item` each,
in the same order. An item outside reach is simply absent, so every read is cut to the reach the
caller has now. The next item is the first one still `pending` and not skipped.

`skip` answers (state, whether anything was newly skipped). A run of another person is `NotFound`;
changing a finished one is `Refused("run_finished")`. Nothing here logs (the routes do), and the
table holds ids and codes only (ADR-021).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from . import logs
from .access import Reach
from .dispatch import NOT_COUNTED, PERSONAL_CHANNELS, Dispatches, Refused, part_sent
from .households import Households, NotFound
from .invitations import ANY_INVITED_SQL

# How an item stands: waiting to be sent, sent in this run, sent by someone since the run started,
# or unable to be messaged (`reason` says why).
PENDING, SENT, SENT_ELSEWHERE, UNMESSAGEABLE = "pending", "sent", "sent_elsewhere", "unmessageable"

logs.register_field("run", "id")  # named by this module's routes and by the Dispatch routes


@dataclass(frozen=True)
class Item:
    id: uuid.UUID
    name: str
    state: str
    shown: dict = field(default_factory=dict)  # extra fields of the current item, or of an end list
    reason: str | None = None


class ItemSource(Protocol):
    kind: str

    def snapshot(self, conn: sa.Connection, reach: Reach, filter: dict) -> list[uuid.UUID]: ...

    def read(self, conn: sa.Connection, reach: Reach, run) -> list[Item]: ...

    def describe(self, conn: sa.Connection, filter: dict) -> dict: ...


class InvitationItems:
    """The Households of an Invitation Send Run. `filter`: `include_sent`, `channel` (or None),
    `status` (one Invitation status, or None) and `proposer_id` (a User id, "none" or None).

    Without `include_sent` the run is over those still to send: a Household stays until nobody is left
    to reach (`dispatch.left_to_reach`), and only those left are what can be sent to. An item's `key`
    names who is left, so the screen starts the send sheet afresh when that changes."""

    kind = "invitation"

    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._log = Dispatches(engine, clock)
        self._reader = Households(engine, clock)

    def snapshot(self, conn, reach, filter):
        status = filter["status"] or (None if filter["include_sent"] else "to_send")
        source, where, params = self._log.households_by_status(conn, reach, status=status, proposer=filter["proposer_id"])
        ids = conn.execute(
            sa.text(
                f"SELECT h.id {source} WHERE {where} ORDER BY lower(h.name), h.id"
            ),
            params,
        ).scalars().all()
        wanted = filter["channel"]
        if not wanted:
            return list(ids)
        # One Channel: those who prefer it, and those whose preference can't be used but who can be
        # reached on it. Those who can't be messaged at all stay, to be listed at the end.
        found = self._households(conn, reach, ids, {} if filter["include_sent"] else part_sent(conn, self._reader))
        return [
            i for i in ids
            if not found[i]["usable"]
            or (wanted in found[i]["usable"]
                and (found[i]["preferred"] == wanted or found[i]["preferred"] not in found[i]["usable"]))
        ]

    def read(self, conn, reach, run):
        ids = list(run.items)
        fresh = not run.filter["include_sent"]
        left = part_sent(conn, self._reader) if fresh else {}
        found = self._households(conn, reach, ids, left)
        # A fresh run's Household that is done otherwise than by a send since it started (a Contact
        # removed, say) just leaves the run.
        ever_sent = set() if not fresh else set(conn.execute(
            sa.text(
                "SELECT household_id FROM invitation_dispatches WHERE household_id = ANY(:ids)"
                f" AND status NOT IN ({', '.join(repr(s) for s in NOT_COUNTED)})"
            ),
            {"ids": ids},
        ).scalars())
        since = {
            r.household_id: r
            for r in conn.execute(
                sa.text(
                    "SELECT DISTINCT ON (d.household_id) d.household_id, d.send_run_id, d.created_at, u.name AS by_name"
                    " FROM invitation_dispatches d JOIN users u ON u.id = d.sender_id"
                    f" WHERE d.household_id = ANY(:ids) AND d.status NOT IN ({', '.join(repr(s) for s in NOT_COUNTED)})"
                    " AND (d.send_run_id = :run OR d.created_at >= :since)"
                    " ORDER BY d.household_id, (d.send_run_id IS NOT DISTINCT FROM :run) DESC, d.created_at DESC, d.seq DESC"
                ),
                {"ids": ids, "run": run.id, "since": run.started_at},
            )
        }
        wanted = run.filter["channel"]
        items = []
        for ident in ids:
            h = found.get(ident)
            if h is None:
                continue
            sent = None if ident in left else since.get(ident)
            if sent is not None and sent.send_run_id == run.id:
                items.append(Item(ident, h["name"], SENT))
            elif sent is not None:
                items.append(Item(ident, h["name"], SENT_ELSEWHERE, {"by": sent.by_name, "at": sent.created_at.isoformat()}))
            elif ident in ever_sent and ident not in left:
                continue
            elif not h["invited"]:
                items.append(Item(ident, h["name"], UNMESSAGEABLE, reason="no_invitations"))
            elif not h["usable"]:
                items.append(Item(ident, h["name"], UNMESSAGEABLE, reason="not_reachable"))
            elif wanted and wanted not in h["usable"]:
                continue  # their Contacts changed: they no longer belong to a one-Channel run
            else:
                channel = wanted or (h["preferred"] if h["preferred"] in h["usable"] else h["usable"][0])
                # Who the card opens for, and a `key` that changes when those left to reach do.
                targets = left.get(ident, [])
                first = next((t for t in targets if channel in h["channels_of"](t)), targets[0] if targets else None)
                items.append(Item(ident, h["name"], PENDING, {
                    "channel": channel, "target": first.name if first else None,
                    "key": f"{ident}:{','.join(t.name for t in targets)}",
                }))
        return items

    def describe(self, conn, filter):
        proposer = filter["proposer_id"]
        if proposer and proposer != "none":
            name = conn.execute(sa.text("SELECT name FROM users WHERE id = :id"), {"id": uuid.UUID(proposer)}).scalar()
            return {**filter, "proposer": {"id": proposer, "name": name}}
        return {**filter, "proposer": None}

    @staticmethod
    def _households(conn, reach: Reach, ids: list, left: dict) -> dict:
        """The Households of `ids` still in `reach`: name, preference, whether invited to anything and
        the Personal Channels their Contacts allow (for one in `left`, the Contacts left to reach)."""
        clause, params = reach.clause("h")
        rows = conn.execute(
            sa.text(
                "SELECT h.id, h.name, h.preferred_channel,"
                f" EXISTS (SELECT 1 FROM ({ANY_INVITED_SQL}) ai WHERE ai.household_id = h.id) AS invited,"
                " ARRAY(SELECT CASE WHEN c.kind = 'email' THEN 'email' ELSE app END FROM household_contacts hc"
                " JOIN contacts c ON c.id = hc.contact_id"
                " LEFT JOIN LATERAL unnest(c.apps) app ON c.kind = 'phone'"
                " WHERE hc.household_id = h.id AND hc.removed_at IS NULL AND c.kind IN ('email', 'phone')) AS channels"
                f" FROM households h WHERE h.id = ANY(:ids) AND h.removed_at IS NULL AND {clause}"
            ),
            {"ids": ids, **params},
        ).all()
        offered = {h: [c for t in targets for c in t.contact_ids] for h, targets in left.items()}
        narrowed: dict = {}
        by_contact: dict = {}
        for r in conn.execute(
            sa.text(
                "SELECT hc.household_id, c.id AS contact_id, CASE WHEN c.kind = 'email' THEN 'email' ELSE app END AS channel"
                " FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
                " LEFT JOIN LATERAL unnest(c.apps) app ON c.kind = 'phone'"
                " WHERE hc.removed_at IS NULL AND hc.household_id = ANY(:households) AND c.id = ANY(:contacts)"
            ),
            {"households": list(offered), "contacts": [c for found in offered.values() for c in found]},
        ):
            narrowed.setdefault(r.household_id, set()).add(r.channel)
            by_contact.setdefault((r.household_id, r.contact_id), set()).add(r.channel)
        return {
            r.id: {
                "name": r.name, "preferred": r.preferred_channel, "invited": r.invited,
                "usable": [c for c in PERSONAL_CHANNELS if c in narrowed.get(r.id, r.channels)],
                "channels_of": lambda target, household=r.id: set().union(
                    *(by_contact.get((household, c), set()) for c in target.contact_ids)
                ),
            }
            for r in rows
        }


class SendRuns:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime], source: ItemSource):
        self._engine = engine
        self._clock = clock
        self._source = source

    def start(self, owner_id: uuid.UUID, reach: Reach, filter: dict) -> dict:
        """Raises `Refused("run_open")` while another run still has something to send (one with
        nothing left is finished for the sender) and `Refused("nothing_to_send")` for an empty one."""
        run_id = uuid.uuid4()
        try:
            with self._engine.begin() as conn:
                open_run = conn.execute(
                    sa.text("SELECT * FROM send_runs WHERE owner_id = :o AND finished_at IS NULL FOR UPDATE"), {"o": owner_id}
                ).one_or_none()
                if open_run is not None:
                    if open_run.source != self._source.kind or self._state(conn, reach, open_run)["item"] is not None:
                        raise Refused("run_open")
                    self._set(conn, open_run.id, "finished_at = :now", now=self._clock())
                items = self._source.snapshot(conn, reach, filter)
                if not items:
                    raise Refused("nothing_to_send")
                conn.execute(
                    sa.text(
                        "INSERT INTO send_runs (id, owner_id, source, filter, items, started_at)"
                        " VALUES (:id, :owner, :source, CAST(:filter AS jsonb), :items, :now)"
                    ),
                    {"id": run_id, "owner": owner_id, "source": self._source.kind, "filter": json.dumps(filter),
                     "items": items, "now": self._clock()},
                )
                return self._state(conn, reach, self._row(conn, run_id, owner_id))
        except IntegrityError as exc:  # started at the same moment on another device
            raise Refused("run_open") from exc

    def current(self, owner_id: uuid.UUID, reach: Reach) -> dict:
        with self._engine.connect() as conn:
            run = conn.execute(
                sa.text("SELECT * FROM send_runs WHERE owner_id = :o AND source = :s AND finished_at IS NULL"),
                {"o": owner_id, "s": self._source.kind},
            ).one_or_none()
            return {"run": None} if run is None else self._state(conn, reach, run)

    def skip(self, run_id, owner_id, reach: Reach, item_id: uuid.UUID) -> tuple[dict, bool]:
        """Skipping names the item, so a repeated tap skips it once. An id the run doesn't hold is ignored."""
        skipped = []

        def wanted(run) -> bool:
            skipped.append(item_id in run.items and item_id not in run.skipped)
            return skipped[0]

        state = self._change(
            run_id, owner_id, reach, "skipped = skipped || CAST(:item AS uuid)", item=item_id, only=wanted
        )
        return state, skipped[0]

    def pause(self, run_id, owner_id, reach: Reach) -> dict:
        return self._change(run_id, owner_id, reach, "paused_at = coalesce(paused_at, :now)", now=self._clock())

    def resume(self, run_id, owner_id, reach: Reach) -> dict:
        return self._change(run_id, owner_id, reach, "paused_at = NULL")

    def finish(self, run_id, owner_id, reach: Reach) -> dict:
        return self._change(run_id, owner_id, reach, "finished_at = :now", now=self._clock())

    def holds(self, run_id: uuid.UUID, owner_id: uuid.UUID, item_id: uuid.UUID) -> bool:
        with self._engine.connect() as conn:
            return conn.execute(
                sa.text(
                    "SELECT 1 FROM send_runs WHERE id = :id AND owner_id = :o AND source = :s AND :item = ANY(items)"
                ),
                {"id": run_id, "o": owner_id, "s": self._source.kind, "item": item_id},
            ).first() is not None

    # --- private --------------------------------------------------------------------------------

    def _row(self, conn, run_id, owner_id, lock: str = ""):
        row = conn.execute(
            sa.text(f"SELECT * FROM send_runs WHERE id = :id AND owner_id = :o AND source = :s{lock}"),
            {"id": run_id, "o": owner_id, "s": self._source.kind},
        ).one_or_none()
        if row is None:
            raise NotFound
        return row

    def _change(self, run_id, owner_id, reach, assignment: str, only=None, **params) -> dict:
        with self._engine.begin() as conn:
            run = self._row(conn, run_id, owner_id, lock=" FOR UPDATE")
            if run.finished_at is not None:
                raise Refused("run_finished")
            if only is None or only(run):
                self._set(conn, run.id, assignment, **params)
            state = self._state(conn, reach, self._row(conn, run_id, owner_id))
            # Where the walk has got to in the snapshot.
            at = run.items.index(uuid.UUID(state["item"]["id"])) if state["item"] else len(run.items)
            self._set(conn, run.id, "position = :at", at=at)
            return state

    @staticmethod
    def _set(conn, run_id, assignment: str, **params) -> None:
        conn.execute(sa.text(f"UPDATE send_runs SET {assignment} WHERE id = :run_id"), {"run_id": run_id, **params})

    def _state(self, conn, reach: Reach, run) -> dict:
        skipped_ids = set(run.skipped)
        items = self._source.read(conn, reach, run)
        sent = [i for i in items if i.state == SENT]
        pending = [i for i in items if i.state == PENDING]
        skipped = [i for i in pending if i.id in skipped_ids]
        item = next((i for i in pending if i.id not in skipped_ids), None)
        total = len(sent) + len(pending)
        row = lambda i, **more: {"id": str(i.id), "name": i.name, **more}
        return {
            "run": {
                "id": str(run.id), "filter": self._source.describe(conn, run.filter),
                "started_at": run.started_at.isoformat(), "paused": run.paused_at is not None,
                "finished": run.finished_at is not None, "total": total, "sent": len(sent), "skipped": len(skipped),
                "number": len(sent) + len(skipped) + 1 if item else total,
            },
            "item": row(item, **item.shown) if item else None,
            "skipped": [row(i) for i in skipped],
            "unreachable": [row(i, reason=i.reason) for i in items if i.state == UNMESSAGEABLE],
            "just_sent": [row(i, **i.shown) for i in items if i.state == SENT_ELSEWHERE],
        }
