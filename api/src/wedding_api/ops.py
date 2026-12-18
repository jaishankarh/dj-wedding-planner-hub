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
                                 both say dev or staging (and agree)

Each command prints one JSON line (no connection URLs, no personal data) and
exits 0 on success, 2 on a refusal.
"""

from __future__ import annotations

import argparse
import json
import sys

import sqlalchemy as sa
from alembic import command

from .db import alembic_config, create_engine, current_revision, known_revisions
from .seed_data import KNOWN_SEED_STAFF, staff_id
from .settings import load_settings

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


def ensure_super_admin(engine: sa.Engine, app_env: str, settings=None) -> dict:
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


COMMANDS = {
    "migrate": migrate,
    "seed": seed,
    "reset-and-seed": reset_and_seed,
    "ensure-super-admin": ensure_super_admin,
}


def run(command_name: str) -> tuple[int, dict]:
    """Run one ops command against the migrator database; (exit code, report).

    Shared by the CLI (`main`) and the Lambda handler (`ops_lambda`), so both refuse alike.
    """
    settings = load_settings()
    try:
        if not settings.migrator_database_url:
            raise SystemExit("MIGRATOR_DATABASE_URL is not set")
        engine = create_engine(settings.migrator_database_url)
        try:
            if command_name == "ensure-super-admin":
                report = ensure_super_admin(engine, settings.app_env, settings)
            else:
                report = COMMANDS[command_name](engine, settings.app_env)
        finally:
            engine.dispose()
    except Refused as refusal:
        return REFUSED, {"command": command_name, "result": "refused", "reason": str(refusal)}
    return 0, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-ops", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=sorted(COMMANDS))
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    code, report = run(args.command)
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main())
