"""The seed wedding as an ordered list of idempotent seed steps (Spec 0.4, #92).

`seed` and `reset-and-seed` (ops.py) check the environment marker, then call
`prepare` (refuses before anything is written) and `run_steps`. Each later spec adds
its step to `SEED_STEPS` beside its own tables; a step takes the connection and the
`SeedContext`, never commits, and must be safe to run twice. The cast (Households and
Guests, `seed_data.build_cast`) has no tables until Epic 2, which adds its step.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlalchemy as sa

from .providers.staging_guard import allowed_mailboxes, mailbox_of
from .seed_data import staff_roster
from .seed_grants import grants_step
from .settings import Settings


class Refused(Exception):
    pass


@dataclass(frozen=True)
class SeedContext:
    app_env: str
    mailbox: str | None  # staging only: the family mailbox every seed email is a +tag of
    size: str


def prepare(settings: Settings, app_env: str) -> SeedContext:
    """Validate the configuration for this environment. Raises Refused; writes nothing."""
    mailbox = None
    if app_env == "staging":
        mailbox = settings.family_mailbox
        if not mailbox or mailbox.count("@") != 1 or "+" in mailbox.split("@")[0] or mailbox.startswith("@"):
            raise Refused("staging seeds only with the family mailbox configured (FAMILY_MAILBOX, a plain address)")
        if mailbox_of(mailbox) not in allowed_mailboxes(settings.email_allow_list):
            raise Refused("the family mailbox is not on the email allow-list (EMAIL_ALLOW_LIST)")
    return SeedContext(app_env=app_env, mailbox=mailbox, size=settings.seed_size)


def staff_step(conn: sa.Connection, ctx: SeedContext) -> None:
    """The staff roster. In staging the Super Admin comes from configuration (#91), not here."""
    for person in staff_roster(ctx.mailbox):
        if person["role"] == "super_admin" and ctx.app_env != "dev":
            continue
        conn.execute(
            sa.text(
                "INSERT INTO users (id, name, email, role, active) VALUES (:id, :name, :email, :role, :active)"
                " ON CONFLICT DO NOTHING"
            ),
            {k: person[k] for k in ("id", "name", "email", "role", "active")},
        )


SEED_STEPS: list[Callable[[sa.Connection, SeedContext], None]] = [staff_step, grants_step]


def run_steps(conn: sa.Connection, ctx: SeedContext) -> None:
    for step in SEED_STEPS:
        step(conn, ctx)
