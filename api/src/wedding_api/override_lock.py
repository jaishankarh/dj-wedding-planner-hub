"""The one override lock check (Spec 1.2, #133): may this person change this overridable value?

    override_lock.check(conn, "view_id_proofs", str(person_id), actor)   # raises Overridden

The Super Admin always may. Anyone else is refused while a live override exists for that kind and
target. It runs after the Permission check (so the order of refusals is 401, 403, then 409 and the
lock reveals nothing to someone who couldn't act anyway), inside the feature's own write, so every
route that reaches the write asks it. Kept free of imports so any feature service can call it.
"""

from __future__ import annotations

import logging

import sqlalchemy as sa

log = logging.getLogger("wedding_api.overrides")

SUPER_ADMIN = "super_admin"
OVERRIDDEN_BODY = {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}


class Overridden(Exception):
    def __init__(self, kind: str, target: str):
        super().__init__(kind)
        self.kind, self.target = kind, target


def is_overridden(conn: sa.Connection, kind: str, target: str) -> bool:
    return conn.execute(
        sa.text("SELECT 1 FROM overrides WHERE kind = :k AND target = :t AND lifted_at IS NULL"), {"k": kind, "t": target}
    ).first() is not None


def check(conn: sa.Connection, kind: str, target: str, actor) -> None:
    if actor.role != SUPER_ADMIN and is_overridden(conn, kind, target):
        log.info("override refused kind=%s target=%s by=%s", kind, target, actor.id)  # ids and the kind only
        raise Overridden(kind, target)


def status(conn: sa.Connection, kind: str, targets) -> dict[str, dict]:
    """The marker for a batch of targets: {target: {"since": iso}} for each one overridden now. No reason."""
    targets = [str(t) for t in targets]
    if not targets:
        return {}
    rows = conn.execute(
        sa.text("SELECT target, set_at FROM overrides WHERE kind = :k AND target = ANY(:ts) AND lifted_at IS NULL"),
        {"k": kind, "ts": targets},
    ).all()
    return {r.target: {"since": r.set_at.isoformat()} for r in rows}
