"""Ops entrypoint, run as the ops function (it holds the migrator credential;
the API function doesn't).

    wedding-ops migrate          upgrade to head; on a revision this code doesn't
                                 know (a rollback) skip and report, never downgrade
    wedding-ops seed             idempotent; refuses in production and when the
                                 environment marker names another environment
    wedding-ops ensure-super-admin
                                 create the Super Admin from SUPER_ADMIN_EMAIL and
                                 SUPER_ADMIN_NAME; a no-op if it exists; refuses if a
                                 Super Admin with another email exists
    wedding-ops reset-and-seed   drop and recreate schema public, migrate, seed;
                                 refuses unless APP_ENV and the environment marker
                                 both say dev or staging (and agree); a brand-new
                                 database (nothing in public, so no marker) is set
                                 up instead, in dev or staging only
    wedding-ops translate-catalogue
                                 machine-translate new and changed Catalogue strings into
                                 kn, ta and hi (Spec 4.2); idempotent; a provider failure
                                 leaves strings pending and still succeeds; reports counts
    wedding-ops send-queue       one pass of the Email Queue worker (Spec 4.5): hands waiting emails
                                 over, oldest first, within the daily budget on Gmail; idempotent;
                                 reports counts only; the ops function runs it every 5 minutes
    wedding-ops expire-imports   the Bulk Import expiry sweep on its own (the API also sweeps at the start of
                                 every import call); reports a count only
    wedding-ops sign-out-person --email <address>
                                 end every session of that person; safe to repeat;
                                 the report carries a count only, never the address
    wedding-ops issue-link --household <seed key> [--guest <seed key>]
                                 dev only: (re)issue a Magic Link for a seed Household
                                 (or one of its Guests) and print it; refuses unless
                                 APP_ENV and the environment marker both say dev, so
                                 no token is ever printed in staging or production;
                                 not offered by the ops function
    wedding-ops purge-health-notes [--confirm-super-admin]
                                 delete every Health Note and mark every Consent withdrawn
                                 by purge (Spec 2.4, for Spec 9.1's purge with ID Proofs);
                                 safe to repeat; in production refuses without the flag,
                                 the Super Admin's explicit confirmation; reports a count;
                                 not offered by the ops function

Each command prints one JSON line (no connection URLs, no personal data) and
exits 0 on success, 2 on a refusal. Log lines (the logging module, component `ops`) go
to standard error, so standard output stays that one report; each run writes an
`ops command` line with the command and result.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import command

from . import logs
from .db import alembic_config, create_engine, current_revision, known_revisions
from .seed import Refused, SeedContext, prepare, run_steps
from .seed_data import staff_id
from .settings import Settings, load_settings
from .staff_sessions import Sessions

REFUSED = 2
RESETTABLE = ("dev", "staging")


def migrate(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    with engine.connect() as conn:
        before = current_revision(conn)
    if before is not None and before not in known_revisions():
        # The database is ahead of this code (a rollback). Never downgrade.
        return {"command": "migrate", "result": "skipped-unknown-revision", "database_revision": before}
    command.upgrade(alembic_config(engine, app_env), "head")
    with engine.connect() as conn:
        after = current_revision(conn)
    result = "up-to-date" if after == before else "upgraded"
    return {"command": "migrate", "result": result, "from": before, "to": after}


def _schema_is_empty(conn: sa.Connection) -> bool:
    """No table, view, sequence, function or type of its own in `public`."""
    return not conn.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM pg_class WHERE relnamespace = 'public'::regnamespace)"
            " OR EXISTS (SELECT 1 FROM pg_proc WHERE pronamespace = 'public'::regnamespace)"
            " OR EXISTS (SELECT 1 FROM pg_type t WHERE typnamespace = 'public'::regnamespace"
            "            AND NOT EXISTS (SELECT 1 FROM pg_class c WHERE c.reltype = t.oid))"
        )
    ).scalar()


def _marker(conn: sa.Connection, lock: bool = False) -> str | None:
    if conn.execute(sa.text("SELECT to_regclass('public.environment_marker')")).scalar() is None:
        return None
    sql = "SELECT environment FROM environment_marker" + (" FOR UPDATE" if lock else "")
    return conn.execute(sa.text(sql)).scalar()


def _seed(conn: sa.Connection, ctx: SeedContext) -> str:
    """Runs the seed steps behind the environment-marker checks."""
    if ctx.app_env == "production":
        raise Refused("seed never runs in production")
    marker = _marker(conn, lock=True)
    if marker is None:
        raise Refused("no environment marker; run migrate first")
    if marker != ctx.app_env:
        raise Refused(f"APP_ENV is {ctx.app_env} but the environment marker says {marker}")
    updated = conn.execute(
        sa.text("UPDATE environment_marker SET seeded_at = now() WHERE seeded_at IS NULL")
    ).rowcount
    run_steps(conn, ctx)
    return "seeded" if updated else "already-seeded"


def ensure_super_admin(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    """The Super Admin account exists, from configuration (never through the app).

    Reports result words only: no email, name or other personal data, even in a refusal.
    """
    settings = settings or load_settings()
    email = (settings.super_admin_email or "").strip()
    name = (settings.super_admin_name or "").strip()
    if not name or "@" not in email or email.startswith("@") or email.endswith("@") or " " in email:
        raise Refused("the Super Admin email and name are not configured (or the email is not an address)")
    with engine.begin() as conn:
        conn.execute(sa.text("SELECT pg_advisory_xact_lock(hashtext('ensure-super-admin'))"))
        existing = conn.execute(sa.text("SELECT lower(email) FROM users WHERE role = 'super_admin'")).scalar()
        if existing is not None:
            if existing != email.lower():
                raise Refused("a Super Admin with a different email already exists; moving the Super Admin is a deliberate act")
            return {"command": "ensure-super-admin", "result": "already-exists"}
        if conn.execute(sa.text("SELECT 1 FROM users WHERE lower(email) = :e"), {"e": email.lower()}).scalar():
            raise Refused("the configured Super Admin email already belongs to another account")
        conn.execute(
            sa.text("INSERT INTO users (id, name, email, role) VALUES (:id, :name, :email, 'super_admin')"),
            {"id": staff_id("super-admin"), "name": name, "email": email},
        )
    return {"command": "ensure-super-admin", "result": "created"}


def seed(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    ctx = prepare(settings or load_settings(), app_env)
    with engine.begin() as conn:
        result = _seed(conn, ctx)
    return {"command": "seed", "result": result, "environment": app_env}


def reset_and_seed(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    if app_env not in RESETTABLE:
        raise Refused(f"reset-and-seed runs only when APP_ENV is dev or staging, not {app_env}")
    ctx = prepare(settings or load_settings(), app_env)  # before the drop: a bad config wipes nothing
    with engine.begin() as conn:
        marker = _marker(conn, lock=True)
        # A brand-new database (the first staging deploy) has nothing in `public` and so no
        # marker yet: nothing can be lost, so it is set up instead of dropped. Anything else
        # without the marker is refused.
        brand_new = marker is None and _schema_is_empty(conn)
        if not brand_new and (marker not in RESETTABLE or marker != app_env):
            raise Refused(f"the environment marker says {marker or 'nothing'}; APP_ENV is {app_env}")
        if not brand_new:
            conn.execute(sa.text("DROP SCHEMA public CASCADE"))
            conn.execute(sa.text("CREATE SCHEMA public"))
            conn.execute(sa.text("GRANT USAGE ON SCHEMA public TO PUBLIC"))
    migrated = migrate(engine, app_env)
    with engine.begin() as conn:
        _seed(conn, ctx)
    return {
        "command": "reset-and-seed",
        "result": "seeded",
        "environment": app_env,
        "schema_revision": migrated["to"],
    }


def sign_out_person(engine: sa.Engine, app_env: str, settings: Settings | None = None, *, email: str) -> dict:
    """Signs a person out of every device, by email: for a lost phone before the People
    screen exists, and for a Tech Deputy at any time. Works for a deactivated person too.
    An address with no account reports 0, in the same shape, so the report never says
    whether someone works for the families. Nothing here logs or returns the address."""
    with engine.connect() as conn:
        found = conn.execute(sa.text("SELECT id FROM users WHERE lower(email) = :e"), {"e": email.strip().lower()}).one_or_none()
    ended = Sessions(engine, lambda: datetime.now(UTC)).end_all(found.id, reason="ops-sign-out") if found else 0
    return {"command": "sign-out-person", "result": "signed-out", "sessions_ended": ended}


def issue_link(engine: sa.Engine, app_env: str, settings: Settings | None = None, *, household: str, guest: str | None = None) -> dict:
    """A working Magic Link for a seed Household (or one of its Guests), printed for trying link
    pages locally. Reissues, so it is safe to run again (the previous link stops working). The
    report is the only place the token goes: the log line carries the command and result only."""
    from .magic_links import MagicLinks, link_address
    from .seed_data import build_cast

    settings = settings or load_settings()
    if app_env != "dev":
        raise Refused(f"issue-link runs only in dev, not {app_env}: a printed token would land in a log")
    with engine.connect() as conn:
        marker = _marker(conn)
    if marker != "dev":
        raise Refused(f"issue-link runs only on a dev database; the environment marker says {marker or 'nothing'}")
    found = next((h for h in build_cast(settings.seed_size).households if h.key == household), None)
    if found is None:
        raise Refused("no seed Household has that key (household-001, household-002, ...)")
    guest_id = None
    if guest is not None:
        member = next((g for g in found.guests if g.key == guest), None)
        if member is None:
            raise Refused("that Household has no seed Guest with that key")
        guest_id = member.id
    token = MagicLinks(engine, settings.link_hash_key, lambda: datetime.now(UTC)).reissue(household=found.id, guest=guest_id)
    kind = "guest" if guest_id else "household"
    return {"command": "issue-link", "result": "issued", "kind": kind, "link": link_address(settings.app_origin, kind, token)}
def translate_catalogue(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    """The catalogue sync, then any staff-written text still pending, with the configured translator
    (the fake in dev, Google elsewhere)."""
    from . import translations
    from .providers.registry import build_translator

    translator = build_translator(settings or load_settings())
    report = translations.sync_catalogue(engine, translator)
    owner = translations.translate_owner_texts(engine, translator)  # staff-written text left pending (#170)
    return {"command": "translate-catalogue", "result": "synced", **report, **owner}


def purge_health_notes(engine: sa.Engine, app_env: str, settings: Settings | None = None, *, confirm: bool = False) -> dict:
    """Every Health Note deleted and every Consent still live marked withdrawn by `purged`, in one
    transaction (`health_notes.purge_all`). The view log is kept until Closed (Spec 9.2)."""
    from . import health_notes

    if app_env == "production" and not confirm:
        raise Refused("purge-health-notes in production needs the Super Admin's confirmation (--confirm-super-admin)")
    with engine.begin() as conn:
        count = health_notes.purge_all(conn, by=None, now=datetime.now(UTC))
    return {"command": "purge-health-notes", "result": "purged", "count": count}


def send_queue(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    """One pass of the Email Queue worker (Spec 4.5, #189): the ops function runs it every 5 minutes.

    Hands waiting emails over, oldest first, within the daily budget on Gmail; idempotent, and an
    overlapping run answers `busy`. The report holds counts only."""
    from . import email_queue

    return email_queue.run_once(_sending_account(engine, settings or load_settings()))


def _sending_account(engine: sa.Engine, settings: Settings):
    """The Sending Account as the ops function uses it (the queue worker and `triage-inbound`)."""
    from .magic_links import MagicLinks
    from .providers.registry import build_email_senders, build_public_address
    from .sending_account import SendingAccount

    # A Bulk email or Auto-Reply carries a Household Link: without the link hash key and, outside
    # dev, the app's origin, those emails stay queued for a run that has them.
    ready = settings.app_env == "dev" or bool(settings.app_origin)
    links = MagicLinks(engine, settings.link_hash_key, lambda: datetime.now(UTC)) if settings.link_hash_key and ready else None
    return SendingAccount(
        engine, build_email_senders(settings), app_origin=settings.app_origin, links=links,
        public_address=build_public_address(settings),
    )
def email_event(engine: sa.Engine, app_env: str, settings: Settings | None = None, *, event: dict) -> dict:
    """Record one SES delivery, bounce, complaint or subscription event (Spec 4.5, #192): what EventBridge sends."""
    from . import email_events

    return email_events.record(engine, event, datetime.now(UTC), topic=settings.ses_contact_topic if settings else None)


def triage_inbound(engine: sa.Engine, app_env: str, settings: Settings | None = None, *, event: dict) -> dict:
    """File the mail SES received on the Wedding domain (Spec 5.3, #289): what the receipt rule sends."""
    from . import triage_inbound as job
    from .auto_reply import AutoReplies
    from .providers.registry import ProviderConfigError

    settings = settings or load_settings()
    try:
        replies = AutoReplies(_sending_account(engine, settings), settings.email_from_domain)
    except ProviderConfigError:  # mail that can't be answered is still filed
        logs.event("auto reply unavailable", level="warning")
        replies = None
    return job.run(engine, settings, event, replies)


def expire_imports(engine: sa.Engine, app_env: str, settings: Settings | None = None) -> dict:
    """Bulk Import's expiry sweep (Spec 2.3): previews not applied within 24 hours lose their rows. The API
    already does this at the start of every import call; this is the same sweep run on its own."""
    from .households import Households
    from .imports import Imports

    clock = lambda: datetime.now(UTC)  # noqa: E731
    return {"command": "expire-imports", "result": "swept", **Imports(engine, Households(engine, clock), clock).expire()}


COMMANDS = {
    "migrate": migrate,
    "seed": seed,
    "reset-and-seed": reset_and_seed,
    "ensure-super-admin": ensure_super_admin,
    "sign-out-person": sign_out_person,
    "issue-link": issue_link,
    "translate-catalogue": translate_catalogue,
    "purge-health-notes": purge_health_notes,
    "send-queue": send_queue,
    "email-event": email_event,
    "triage-inbound": triage_inbound,
    "expire-imports": expire_imports,
}
EVENT_ONLY = frozenset({"email-event", "triage-inbound"})  # takes an event: the ops function only, never the CLI
CLI_ONLY = frozenset({"issue-link", "purge-health-notes"})  # never through the ops function (it runs only in staging and production)


def run(command_name: str, **params: str) -> tuple[int, dict]:
    """Run one ops command against the migrator database; (exit code, report).

    Shared by the CLI (`main`) and the Lambda handler (`ops_lambda`), so both refuse alike.
    """
    settings = load_settings()
    logs.configure(component="ops", environment=settings.app_env, release=settings.release)
    try:
        if not settings.migrator_database_url:
            raise SystemExit("MIGRATOR_DATABASE_URL is not set")
        engine = create_engine(settings.migrator_database_url)
        try:
            report = COMMANDS[command_name](engine, settings.app_env, settings, **params)
        finally:
            engine.dispose()
    except Refused as refusal:
        logs.event("ops command", level="warning", command=command_name, result="refused")
        return REFUSED, {"command": command_name, "result": "refused", "reason": str(refusal)}
    logs.event("ops command", command=command_name, result=report.get("result"))
    return 0, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-ops", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=sorted(set(COMMANDS) - EVENT_ONLY))
    parser.add_argument("--email", help="sign-out-person: the person's address")
    parser.add_argument("--household", help="issue-link: the seed Household's key (household-001, ...)")
    parser.add_argument("--guest", help="issue-link: a seed Guest's key in that Household, for a Guest Link")
    parser.add_argument(
        "--confirm-super-admin", action="store_true",
        help="purge-health-notes: the Super Admin's explicit confirmation (required in production)",
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    params = {}
    if args.command == "sign-out-person":
        if not args.email:
            parser.error("sign-out-person needs --email")
        params["email"] = args.email
    if args.command == "issue-link":
        if not args.household:
            parser.error("issue-link needs --household")
        params["household"] = args.household
        if args.guest:
            params["guest"] = args.guest

    if args.command == "purge-health-notes" and args.confirm_super_admin:
        params["confirm"] = True

    with logs.request_context(None):  # a fresh request ID for this run's lines
        code, report = run(args.command, **params)
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
