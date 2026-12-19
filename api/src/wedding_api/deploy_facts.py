"""Migration facts for the Deploy Plan (Spec 0.1, #70).

A deploy runner holds no database credentials (ADR-020), so it reads the deployed
stack's schema revision from `/api/health` and asks this module two questions about
the code it is about to deploy:

- which migrations are pending, oldest first, with their phase;
- is the stack's revision one this code knows? When it is not, the deploy is a
  rollback to an earlier Release and skips migrations (it never downgrades).

    wedding-deploy-facts --current-revision 0001      # prints the facts as JSON
    wedding-deploy-facts                              # empty database: all pending
    wedding-deploy-facts --chain                      # every migration, oldest first (#107)

Deploy production reads the target's chain with --chain in a job that holds no AWS
role, and works out the facts with `facts_from_chain` beside the live revision.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from .db import MIGRATIONS_DIR

EMPTY_DATABASE = (None, "", "none", "base")


def migration_facts(current_revision: str | None, script_location: Path = MIGRATIONS_DIR) -> dict:
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location))
    scripts = ScriptDirectory.from_config(cfg)

    if current_revision in EMPTY_DATABASE:
        start = "base"
    elif current_revision in {rev.revision for rev in scripts.walk_revisions()}:
        start = current_revision
    else:
        return {"pending_migrations": [], "database_revision_known": False}

    pending = reversed(list(scripts.iterate_revisions("heads", start)))
    return {
        "pending_migrations": [
            {"revision": rev.revision, "phase": getattr(rev.module, "phase", None)}
            for rev in pending
            if rev.revision != start
        ],
        "database_revision_known": True,
    }


def migration_chain(script_location: Path = MIGRATIONS_DIR) -> list[dict]:
    """Every migration, oldest first, with its phase (None when it declares none)."""
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location))
    revisions = reversed(list(ScriptDirectory.from_config(cfg).walk_revisions()))
    return [{"revision": rev.revision, "phase": getattr(rev.module, "phase", None)} for rev in revisions]


def facts_from_chain(chain: list[dict], current_revision: str | None) -> dict:
    """The same facts as migration_facts, from a chain migration_chain printed."""
    revisions = [migration["revision"] for migration in chain]
    if current_revision in EMPTY_DATABASE:
        start = 0
    elif current_revision in revisions:
        start = revisions.index(current_revision) + 1
    else:
        return {"pending_migrations": [], "database_revision_known": False}
    return {"pending_migrations": [dict(m) for m in chain[start:]], "database_revision_known": True}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-facts", description=__doc__.split("\n\n")[0])
    parser.add_argument("--current-revision", help="schema_revision from the live /api/health; leave out for an empty database")
    parser.add_argument("--chain", action="store_true", help="print every migration, oldest first, instead")
    parser.add_argument(
        "--script-location", type=Path, default=MIGRATIONS_DIR, help="the migrations to read (default: this package's)"
    )
    args = parser.parse_args(argv)
    try:
        if args.chain:
            facts = {"migrations": migration_chain(args.script_location)}
        else:
            facts = migration_facts(args.current_revision, args.script_location)
    except Exception as err:  # a broken migration chain must stop the deploy, loudly
        print(json.dumps({"error": str(err)}), file=sys.stderr)
        return 2
    print(json.dumps(facts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
