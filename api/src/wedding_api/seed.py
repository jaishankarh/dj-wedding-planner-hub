"""The seed wedding as an ordered list of idempotent seed steps (Spec 0.4, #92).

`seed` and `reset-and-seed` (ops.py) check the environment marker, then call
`prepare` (refuses before anything is written) and `run_steps`. Each later spec adds
its step to `SEED_STEPS` beside its own tables; a step takes the connection and the
`SeedContext`, never commits, and must be safe to run twice. The cast (Households and
Guests, `seed_data.build_cast`) is written by `seed_households.households_step` (Spec 2.1).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlalchemy as sa

from .providers.registry import ProviderConfigError, build_providers
from .providers.staging_guard import allowed_mailboxes, mailbox_of
from .seed_data import staff_id, staff_roster
from .seed_ceremonies import assets_step, ceremonies_step, hot_periods_step
from .help_number import help_number_step
from .seed_hotels import hotels_step
from .seed_places import places_step
from .seed_vendors import vendors_step
from .seed_grants import grants_step
from .seed_headcounts import headcount_items_step
from .seed_health_notes import health_notes_step
from .seed_households import households_step
from .seed_bulk import bulk_step
from .seed_circles import circles_step
from .seed_consents import consents_step
from .seed_deletion_requests import deletion_requests_step
from .seed_dispatches import dispatches_step
from .seed_invitations import invitations_step
from .seed_proposals import proposals_step
from .seed_quotas import quotas_step
from .seed_replies import replies_step
from .seed_rsvps import rsvps_step
from .settings import Settings


class Refused(Exception):
    pass


@dataclass(frozen=True)
class SeedContext:
    app_env: str
    mailbox: str | None  # staging only: the family mailbox every seed email is a +tag of
    size: str
    storage: object | None = None  # the storage provider, where one is configured (sample Ceremony Assets)
    sealed_data: object | None = None  # dev only: the fake sealer, for the seed Health Notes (Spec 2.4)


def prepare(settings: Settings, app_env: str) -> SeedContext:
    """Validate the configuration for this environment. Raises Refused; writes nothing."""
    mailbox = None
    if app_env == "staging":
        mailbox = settings.family_mailbox
        if not mailbox or mailbox.count("@") != 1 or "+" in mailbox.split("@")[0] or mailbox.startswith("@"):
            raise Refused("staging seeds only with the family mailbox configured (FAMILY_MAILBOX, a plain address)")
        if mailbox_of(mailbox) not in allowed_mailboxes(settings.email_allow_list):
            raise Refused("the family mailbox is not on the email allow-list (EMAIL_ALLOW_LIST)")
    try:
        storage = build_providers(settings).storage
    except ProviderConfigError:  # no buckets configured here: the seed skips the sample files, never fails for them
        storage = None
    sealed = None
    if app_env == "dev":  # staging's ops function can't use the Health Notes key (Spec 0.2 #158): no seed notes there
        from .providers.fake import FakeSealedData

        sealed = FakeSealedData(settings.fake_provider_dir)
    return SeedContext(app_env=app_env, mailbox=mailbox, size=settings.seed_size, storage=storage, sealed_data=sealed)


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


# Which Admin each seeded Inviter reports to (Spec 1.1, #83).
SEED_REPORTING = {"inviter-1": "admin-1", "inviter-2": "admin-1", "inviter-3": "admin-2", "inviter-deactivated": "admin-2"}


def reporting_step(conn: sa.Connection, ctx: SeedContext) -> None:
    """Seeded Inviters report to a seeded Admin. Only fills a blank, so a reassignment survives a re-seed."""
    for inviter, admin in SEED_REPORTING.items():
        conn.execute(
            sa.text("UPDATE users SET reports_to = :admin WHERE id = :id AND reports_to IS NULL"),
            {"admin": staff_id(admin), "id": staff_id(inviter)},
        )


SEED_STEPS: list[Callable[[sa.Connection, SeedContext], None]] = [
    staff_step,
    reporting_step,
    grants_step,
    quotas_step,
    ceremonies_step,
    hot_periods_step,
    places_step,
    hotels_step,
    vendors_step,
    households_step,
    consents_step,
    deletion_requests_step,
    proposals_step,
    circles_step,
    health_notes_step,
    invitations_step,
    rsvps_step,
    headcount_items_step,
    dispatches_step,
    bulk_step,
    help_number_step,
    replies_step,
    assets_step,
]


def run_steps(conn: sa.Connection, ctx: SeedContext) -> None:
    for step in SEED_STEPS:
        step(conn, ctx)
