"""Ops entrypoint, run as the ops function (it holds the migrator credential;
the API function doesn't).

    wedding-ops migrate          upgrade to head; on a revision this code doesn't
                                 know (a rollback) skip and report, never downgrade
    wedding-ops seed             idempotent; refuses in production and when the
                                 environment marker names another environment
    wedding-ops reset-and-seed   drop and recreate schema public, migrate, seed;
                                 refuses unless APP_ENV and the environment marker
                                 both say dev or staging (and agree)
    wedding-ops sign-out-person --email <address>
                                 end every session of that person; safe to repeat;
                                 the report carries a count only, never the address

Each command prints one JSON line (no connection URLs, no personal data) and
exits 0 on success, 2 on a refusal.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import command

from .db import alembic_config, create_engine, current_revision, known_revisions
from .seed_data import KNOWN_SEED_STAFF, staff_id
from .settings import load_settings
from .staff_sessions import Sessions

REFUSED = 2
RESETTABLE = ("dev", "staging")


class Refused(Exception):
    pass


def migrate(engine: sa.Engine, app_env: str) -> dict:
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


def _marker(conn: sa.Connection, lock: bool = False) -> str | None:
    if conn.execute(sa.text("SELECT to_regclass('public.environment_marker')")).scalar() is None:
        return None
    sql = "SELECT environment FROM environment_marker" + (" FOR UPDATE" if lock else "")
    return conn.execute(sa.text(sql)).scalar()


def _seed(conn: sa.Connection, app_env: str) -> str:
    """Writes the seed data. In Spec 0.1 that is only the marker's seeded_at
    placeholder; the seed wedding arrives with #8."""
    if app_env == "production":
        raise Refused("seed never runs in production")
    marker = _marker(conn, lock=True)
    if marker is None:
        raise Refused("no environment marker; run migrate first")
    if marker != app_env:
        raise Refused(f"APP_ENV is {app_env} but the environment marker says {marker}")
    updated = conn.execute(
        sa.text("UPDATE environment_marker SET seeded_at = now() WHERE seeded_at IS NULL")
    ).rowcount
    if app_env == "dev":
        _seed_staff(conn)
    return "seeded" if updated else "already-seeded"


def _seed_staff(conn: sa.Connection) -> None:
    """The dev Super Admin, a fixed invented identity. Idempotent. The full roster
    and the staging cast arrive with #91; staging's Super Admin with #90."""
    person = KNOWN_SEED_STAFF
    conn.execute(
        sa.text(
            "INSERT INTO users (id, name, email, role) VALUES (:id, :name, :email, :role)"
            " ON CONFLICT DO NOTHING"
        ),
        {"id": staff_id(person["key"]), **{k: person[k] for k in ("name", "email", "role")}},
    )


def sign_out_person(engine: sa.Engine, app_env: str, email: str) -> dict:
    """Signs a person out of every device, by email: for a lost phone before the People
    screen exists, and for a Tech Deputy at any time. Works for a deactivated person too.
    An address with no account reports 0, in the same shape, so the report never says
    whether someone works for the families. Nothing here logs or returns the address."""
    with engine.connect() as conn:
        found = conn.execute(sa.text("SELECT id FROM users WHERE lower(email) = :e"), {"e": email.strip().lower()}).one_or_none()
    ended = Sessions(engine, lambda: datetime.now(UTC)).end_all(found.id, reason="ops-sign-out") if found else 0
    return {"command": "sign-out-person", "result": "signed-out", "sessions_ended": ended}


def seed(engine: sa.Engine, app_env: str) -> dict:
    with engine.begin() as conn:
        result = _seed(conn, app_env)
    return {"command": "seed", "result": result, "environment": app_env}


def reset_and_seed(engine: sa.Engine, app_env: str) -> dict:
    if app_env not in RESETTABLE:
        raise Refused(f"reset-and-seed runs only when APP_ENV is dev or staging, not {app_env}")
    with engine.begin() as conn:
        marker = _marker(conn, lock=True)
        if marker not in RESETTABLE or marker != app_env:
            raise Refused(f"the environment marker says {marker or 'nothing'}; APP_ENV is {app_env}")
        conn.execute(sa.text("DROP SCHEMA public CASCADE"))
        conn.execute(sa.text("CREATE SCHEMA public"))
        conn.execute(sa.text("GRANT USAGE ON SCHEMA public TO PUBLIC"))
    migrated = migrate(engine, app_env)
    with engine.begin() as conn:
        _seed(conn, app_env)
    return {
        "command": "reset-and-seed",
        "result": "seeded",
        "environment": app_env,
        "schema_revision": migrated["to"],
    }


COMMANDS = {"migrate": migrate, "seed": seed, "reset-and-seed": reset_and_seed, "sign-out-person": sign_out_person}


def run(command_name: str, **params: str) -> tuple[int, dict]:
    """Run one ops command against the migrator database; (exit code, report).

    Shared by the CLI (`main`) and the Lambda handler (`ops_lambda`), so both refuse alike.
    """
    settings = load_settings()
    try:
        if not settings.migrator_database_url:
            raise SystemExit("MIGRATOR_DATABASE_URL is not set")
        engine = create_engine(settings.migrator_database_url)
        try:
            report = COMMANDS[command_name](engine, settings.app_env, **params)
        finally:
            engine.dispose()
    except Refused as refusal:
        return REFUSED, {"command": command_name, "result": "refused", "reason": str(refusal)}
    return 0, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-ops", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--email", help="sign-out-person: the person's address")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    params = {}
    if args.command == "sign-out-person":
        if not args.email:
            parser.error("sign-out-person needs --email")
        params["email"] = args.email

    code, report = run(args.command, **params)
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
