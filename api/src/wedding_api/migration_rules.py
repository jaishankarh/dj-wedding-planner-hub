"""Checks every Alembic revision against the migration rules (ADR-020).

- forward-only: no revision defines `downgrade()`;
- each revision sets `phase = "expand"` or `phase = "contract"`.

CI runs this through the test suite (tests/test_migrations.py); the deploy plan
reads the phases of pending migrations.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

PHASES = ("expand", "contract")


def check_revisions(script_location: Path) -> list[str]:
    """Problems found, oldest revision first; an empty list means all is well."""
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location))
    revisions = reversed(list(ScriptDirectory.from_config(cfg).walk_revisions()))
    problems = []
    for rev in revisions:
        if hasattr(rev.module, "downgrade"):
            problems.append(f"{rev.revision}: defines downgrade(); migrations are forward-only")
        if getattr(rev.module, "phase", None) not in PHASES:
            problems.append(f"{rev.revision}: phase must be 'expand' or 'contract'")
    return problems
