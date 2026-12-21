"""Seed step: Household Invitations for the seed wedding (Spec 3.3, #169).

Every Seed Cast Household is invited to the Reception; every other one (the Known Seed Guest's
first) to the Muhurtham. One Exclusion (#171): the last Guest of the seventh Household (four Guests)
left out of its Muhurtham Invitation. One Individual Invitation (#172): the first Guest of the
second Household (not invited to the Muhurtham) asked to the Muhurtham alone. Made by the seeded Admin `admin-1` in the app, each with its
`invitation_added` Household history entry. Ids and times are fixed (UUIDv5, a fixed past instant),
so a second run adds nothing (`ON CONFLICT DO NOTHING`) and an Invitation ended in the app stays
ended. Dev and staging only. Writes the tables directly, like every seed step; the app's writes go
through `invitations.py`. Never commits.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa

from .ceremonies import ceremonies
from .seed_ceremonies import ceremony_id
from .seed_data import SEED_NAMESPACE, build_cast, staff_id

INVITED_AT = datetime(2026, 6, 20, 9, 0, tzinfo=UTC)  # after the Households were seeded, before any real change
BY = "admin-1"


def seed_invitations(cast) -> list[tuple[str, uuid.UUID, str]]:
    """(Household key, Household id, Ceremony key) of every seeded Household Invitation."""
    out = []
    for i, household in enumerate(cast.households):
        out.append((household.key, household.id, "reception"))
        if i % 2 == 0:
            out.append((household.key, household.id, "muhurtham"))
    return out


INDIVIDUAL_HOUSEHOLD = 1  # index in the cast: odd, so its Household isn't invited to the Muhurtham
EXCLUDED_HOUSEHOLD = 6  # index in the cast: four Guests, invited to the Muhurtham


def seed_exclusion(cast) -> tuple[str, uuid.UUID, uuid.UUID, str] | None:
    """(Household key, Household id, Guest id, Ceremony key) of the seeded Exclusion, if the cast is big enough."""
    if len(cast.households) <= EXCLUDED_HOUSEHOLD or len(cast.households[EXCLUDED_HOUSEHOLD].guests) < 2:
        return None
    household = cast.households[EXCLUDED_HOUSEHOLD]
    return household.key, household.id, household.guests[-1].id, "muhurtham"


def seed_individual(cast) -> tuple[str, uuid.UUID, uuid.UUID, str] | None:
    """(Household key, Household id, Guest id, Ceremony key) of the seeded Individual Invitation."""
    if len(cast.households) <= INDIVIDUAL_HOUSEHOLD:
        return None
    household = cast.households[INDIVIDUAL_HOUSEHOLD]
    return household.key, household.id, household.guests[0].id, "muhurtham"


def _seed_individual(conn: sa.Connection, cast, names: dict, by) -> None:
    found = seed_individual(cast)
    if found is None or ceremony_id(found[3]) not in names:
        return
    key, household_id, guest_id, ceremony = found
    cid = ceremony_id(ceremony)
    params = {
        "id": uuid.uuid5(SEED_NAMESPACE, f"individual:{guest_id}:{ceremony}"), "g": guest_id, "c": cid, "h": household_id,
        "by": by, "at": INVITED_AT, "history": uuid.uuid5(SEED_NAMESPACE, f"history:{key}:individual:{ceremony}"),
        "changes": json.dumps({"ceremony_id": {"old": None, "new": str(cid)}, "ceremony": {"old": None, "new": names[cid]}}),
    }
    conn.execute(
        sa.text(
            "INSERT INTO individual_invitations (id, guest_id, ceremony_id, created_by, created_at)"
            " SELECT :id, :g, :c, :by, :at WHERE EXISTS (SELECT 1 FROM guests WHERE id = :g) ON CONFLICT DO NOTHING"
        ),
        params,
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " SELECT :history, :h, :g, :by, 'app', 'individual_invitation_added', CAST(:changes AS jsonb), :at"
            " WHERE EXISTS (SELECT 1 FROM individual_invitations WHERE id = :id) ON CONFLICT DO NOTHING"
        ),
        params,
    )


def invitations_step(conn: sa.Connection, ctx) -> None:
    by = staff_id(BY)
    if conn.execute(sa.text("SELECT 1 FROM users WHERE id = :id"), {"id": by}).first() is None:
        return
    names = {uuid.UUID(c["id"]): c["name"] for c in ceremonies(conn)}
    rows, history = [], []
    cast = build_cast(ctx.size, ctx.mailbox)
    for key, household_id, ceremony in seed_invitations(cast):
        cid = ceremony_id(ceremony)
        if cid not in names:
            continue
        rows.append({"id": uuid.uuid5(SEED_NAMESPACE, f"invitation:{key}:{ceremony}"), "h": household_id, "c": cid, "by": by, "at": INVITED_AT})
        changes = {"ceremony_id": str(cid), "ceremony": names[cid], "invited_how": "app"}
        history.append(
            {
                "id": uuid.uuid5(SEED_NAMESPACE, f"history:{key}:invited:{ceremony}"), "h": household_id, "by": by, "at": INVITED_AT,
                "changes": json.dumps({k: {"old": None, "new": v} for k, v in changes.items()}),
            }
        )
    if not rows:
        return
    conn.execute(
        sa.text(
            "INSERT INTO household_invitations (id, household_id, ceremony_id, how, created_by, created_at)"
            " SELECT :id, :h, :c, 'app', :by, :at WHERE EXISTS (SELECT 1 FROM households WHERE id = :h)"
            " ON CONFLICT DO NOTHING"
        ),
        rows,
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, actor_id, how, action, changes, at)"
            " SELECT :id, :h, :by, 'app', 'invitation_added', CAST(:changes AS jsonb), :at"
            " WHERE EXISTS (SELECT 1 FROM households WHERE id = :h) ON CONFLICT DO NOTHING"
        ),
        history,
    )

    _seed_individual(conn, cast, names, by)
    excluded = seed_exclusion(cast)
    if excluded is None or ceremony_id(excluded[3]) not in names:
        return
    key, household_id, guest_id, ceremony = excluded
    cid = ceremony_id(ceremony)
    params = {
        "id": uuid.uuid5(SEED_NAMESPACE, f"exclusion:{key}:{ceremony}"), "i": uuid.uuid5(SEED_NAMESPACE, f"invitation:{key}:{ceremony}"),
        "g": guest_id, "h": household_id, "by": by, "at": INVITED_AT, "history": uuid.uuid5(SEED_NAMESPACE, f"history:{key}:excluded:{ceremony}"),
        "changes": json.dumps({"ceremony_id": {"old": None, "new": str(cid)}, "ceremony": {"old": None, "new": names[cid]}, "excluded": {"old": False, "new": True}}),
    }
    conn.execute(
        sa.text(
            "INSERT INTO invitation_exclusions (id, household_invitation_id, guest_id, created_by, created_at)"
            " SELECT :id, :i, :g, :by, :at WHERE EXISTS (SELECT 1 FROM household_invitations WHERE id = :i)"
            " AND EXISTS (SELECT 1 FROM guests WHERE id = :g) ON CONFLICT DO NOTHING"
        ),
        params,
    )
    conn.execute(
        sa.text(
            "INSERT INTO household_history (id, household_id, guest_id, actor_id, how, action, changes, at)"
            " SELECT :history, :h, :g, :by, 'family_list', 'exclusion_added', CAST(:changes AS jsonb), :at"
            " WHERE EXISTS (SELECT 1 FROM invitation_exclusions WHERE id = :id) ON CONFLICT DO NOTHING"
        ),
        params,
    )
