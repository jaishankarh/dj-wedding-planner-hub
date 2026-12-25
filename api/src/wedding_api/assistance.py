"""Assistance Requests (ADR-022): the one record of a Guest asking the families to arrange something.
Spec 4.3 creates and withdraws them; deciding them is Spec 6.2's. The only writer of the table.

    sync(conn, kind, guest_id, wanted, requested_by, now, source="")   make the record match the answer
    withdraw_all(conn, household_id, now, guest_id=None)               a removed Guest's or Household's
    states(conn, kind, guest_ids) -> {(guest_id, source): state}       the latest state of each

`kind` is `stay` (#200), `leg` (#201) or `transfer` (#202). `source` says which answer it came from
within that kind: empty for stay (one Stay Need per Guest); the leg's or the transfer's identity for
the others. A Guest has at most one `requested` record per kind and source (the database enforces
it). `wanted` with none makes a `requested` one; not `wanted` moves it to `withdrawn`, which is
kept: asking again makes a new record. `requested_by` is the source answer's author and how it was
heard: `actor_kind`, `link_id`, `user_id`, `how`. Logs carry ids, enums and counts only.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import datetime

import sqlalchemy as sa

from . import logs

REQUESTED, WITHDRAWN = "requested", "withdrawn"


def sync(
    conn: sa.Connection, kind: str, guest_id: uuid.UUID, wanted: bool, requested_by: Mapping, now: datetime, source: str = ""
) -> None:
    """In the caller's transaction, which holds the Household's row."""
    key = {"kind": kind, "guest": guest_id, "source": source}
    open_one = conn.execute(
        sa.text(
            "SELECT id FROM assistance_requests WHERE kind = :kind AND guest_id = :guest AND source = :source"
            " AND state = 'requested'"
        ),
        key,
    ).scalar()
    if wanted and open_one is None:
        new = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO assistance_requests (id, kind, guest_id, source, state, actor_kind, link_id, user_id, how,"
                " requested_at, updated_at) VALUES (:id, :kind, :guest, :source, 'requested', :actor_kind, :link_id,"
                " :user_id, :how, :now, :now)"
            ),
            {**key, **{k: requested_by[k] for k in ("actor_kind", "link_id", "user_id", "how")}, "id": new, "now": now},
        )
        logs.event("assistance requested", id=new)
    elif not wanted and open_one is not None:
        conn.execute(
            sa.text("UPDATE assistance_requests SET state = 'withdrawn', updated_at = :now WHERE id = :id"),
            {"id": open_one, "now": now},
        )
        logs.event("assistance withdrawn", id=open_one)


def withdraw_all(conn: sa.Connection, household_id: uuid.UUID, now: datetime, guest_id: uuid.UUID | None = None) -> None:
    """Withdraw every `requested` record of this Household's Guests, or of one of them, in the
    caller's transaction: nothing is asked for someone who has been removed."""
    ids = conn.execute(
        sa.text(
            "UPDATE assistance_requests r SET state = 'withdrawn', updated_at = :now FROM guests g"
            " WHERE g.id = r.guest_id AND r.state = 'requested' AND g.household_id = :household"
            + (" AND g.id = :guest" if guest_id else "")
            + " RETURNING r.id"
        ),
        {"household": household_id, "guest": guest_id, "now": now},
    ).scalars()
    for request_id in ids:
        logs.event("assistance withdrawn", id=request_id)


def states(conn: sa.Connection, kind: str, guest_ids) -> dict[tuple[uuid.UUID, str], str]:
    rows = conn.execute(
        sa.text(
            "SELECT DISTINCT ON (guest_id, source) guest_id, source, state FROM assistance_requests"
            " WHERE kind = :kind AND guest_id = ANY(:g)"
            " ORDER BY guest_id, source, (state = 'withdrawn'), requested_at DESC"
        ),
        {"kind": kind, "g": list(guest_ids)},
    )
    return {(r.guest_id, r.source): r.state for r in rows}
