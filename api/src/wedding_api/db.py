"""Database access: engines, Alembic configuration, revision facts."""

from __future__ import annotations

import logging
from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

log = logging.getLogger(__name__)


class DatabaseRoleError(RuntimeError):
    """The API's database role can change the schema; outside dev the API refuses to start."""


def create_engine(url: str, **kwargs) -> sa.Engine:
    """An engine for a `postgresql://` URL, using psycopg 3.

    Prepared statements are off so the Supabase transaction pooler works.
    """
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    connect_args = {"connect_timeout": 3, "prepare_threshold": None}
    return sa.create_engine(url, connect_args=connect_args, pool_pre_ping=True, **kwargs)


def alembic_config(engine: sa.Engine, app_env: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["engine"] = engine
    cfg.attributes["app_env"] = app_env
    return cfg


def script_directory() -> ScriptDirectory:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return ScriptDirectory.from_config(cfg)


def current_revision(conn: sa.Connection) -> str | None:
    """The database's Alembic revision, or None for an empty database."""
    exists = conn.execute(sa.text("SELECT to_regclass('public.alembic_version')")).scalar()
    if exists is None:
        return None
    return conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()


def known_revisions() -> set[str]:
    return {script.revision for script in script_directory().walk_revisions()}


def check_app_role(target: str | sa.Engine) -> None:
    """Refuses (DatabaseRoleError) a role that can change the schema: one that can create in
    `public` or owns any of its tables, sequences or views (directly or through a role it is
    a member of; a superuser is both). The app role `wedding_app` passes (#157).

    Fails closed: if the role can't be verified (the database is unreachable), it logs an error
    and refuses (DatabaseRoleError) too, so an unverified API never serves. The caller skips
    the check in dev. Messages carry role facts only, never the connection URL.
    """
    engine = create_engine(target) if isinstance(target, str) else target
    try:
        with engine.connect() as conn:
            can_create = conn.execute(sa.text("SELECT has_schema_privilege('public', 'CREATE')")).scalar()
            owned = conn.execute(
                sa.text(
                    "SELECT count(*) FROM pg_class"
                    " WHERE relnamespace = 'public'::regnamespace AND pg_has_role(relowner, 'USAGE')"
                )
            ).scalar()
    except sa.exc.OperationalError:
        message = (
            "the API's database role could not be verified (the database is unreachable); "
            "refusing to start. Check the database and the API's database URL parameter."
        )
        log.error(message)
        raise DatabaseRoleError(message) from None
    finally:
        if isinstance(target, str):
            engine.dispose()
    problems = []
    if can_create:
        problems.append("it can create in schema public")
    if owned:
        problems.append(f"it owns {owned} object(s) in schema public")
    if problems:
        message = (
            "the API's database role can change the schema (" + "; ".join(problems) + "); "
            "connect the API as wedding_app (api/sql/database-roles.sql). Refusing to start."
        )
        log.error(message)
        raise DatabaseRoleError(message)
