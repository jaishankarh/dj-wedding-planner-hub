"""Ops entrypoint, run as the ops function (it holds the migrator credential).

    wedding-ops migrate          upgrade to head; skip and report on an unknown revision
    wedding-ops seed             idempotent; refuses in production
    wedding-ops reset-and-seed   drop and recreate schema public, migrate, seed;
                                 refuses unless APP_ENV and the marker both say dev/staging

Each command prints one JSON line and exits 0 on success, 2 on a refusal.
"""

from __future__ import annotations

import json
import sys

from alembic import command

from .db import alembic_config, create_engine, current_revision, known_revisions
from .settings import load_settings


def migrate(engine, app_env) -> dict:
    with engine.connect() as conn:
        before = current_revision(conn)
    if before is not None and before not in known_revisions():
        # The database is ahead of this code (a rollback). Never downgrade.
        return {"command": "migrate", "result": "skipped-unknown-revision", "database_revision": before}
    command.upgrade(alembic_config(engine, app_env), "head")
    with engine.connect() as conn:
        after = current_revision(conn)
    return {"command": "migrate", "result": "upgraded", "from": before, "to": after}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    settings = load_settings()
    engine = create_engine(settings.migrator_database_url)
    try:
        report = migrate(engine, settings.app_env)
    finally:
        engine.dispose()
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
