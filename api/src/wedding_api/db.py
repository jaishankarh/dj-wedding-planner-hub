"""Database access: engines, Alembic configuration, revision facts."""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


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
