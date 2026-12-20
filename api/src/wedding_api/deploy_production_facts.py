"""The production facts for the Deploy Plan, gathered by Deploy production (Spec 0.1, #107).

Two commands, run in two jobs so that code not on `main` never runs where the
production role can be had (ADR-020):

    wedding-deploy-production-facts on-main COMPARE.json
        COMPARE.json is `gh api repos/<owner>/<repo>/compare/main...<commit>`; prints
        {"commit_on_main": …}. Runs in a job with no AWS role.

    wedding-deploy-production-facts live --migrations CHAIN.json --commit SHA
                                         [--state-bucket B] [--infra-dir infra]
        CHAIN.json is the target's `wedding-deploy-facts --chain`. With the production
        role, using this checkout's own infra/production (never the target's): reads the
        stack's url from `tofu output`, the live /api/health, and ECR. Prints
        {"production_image_exists", "pending_migrations", "database_revision_known",
        "database_revision", "previous_release"}. No stack yet (the first deploy) means an empty database.

JSON goes to stdout; tofu's own output goes to stderr. Exit 0 with facts, 2 with
{"error": …} on stderr when a fact can't be known: a live stack whose /api/health
doesn't give its schema revision stops the deploy rather than guess, unless it says its
database answered (`database: ok`) with no revision: an empty, never-migrated database.

Details: docs/developer/features/deploys.md.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from .deploy_facts import facts_from_chain
from .deploy_runner import Cloud, Commands, StepFailed

INVALID = 2
ENVIRONMENT = "production"
REPOSITORY = "wedding-production-app"  # deploy_runner.Context.repository for production
ON_MAIN = ("identical", "behind")  # compare/main...<commit>: main's tip contains the commit
HEALTH_TIMEOUT = 15

# Fetch: url -> (HTTP status or None when nothing answered, the JSON body or None).
Fetch = Callable[[str], tuple]


class FactsError(ValueError):
    pass


def commit_on_main(compare: dict) -> dict:
    if not isinstance(compare, dict) or not isinstance(compare.get("status"), str):
        raise FactsError("input is not the compare API (no status)")
    return {"commit_on_main": compare["status"] in ON_MAIN}


def live_facts(chain: list[dict], commit: str, *, cloud: Cloud, outputs: dict, fetch: Fetch) -> dict:
    image_exists = cloud.registry_uri(REPOSITORY) is not None and cloud.image_exists(REPOSITORY, commit)
    url = outputs.get("url")
    if not url:
        revision, previous = None, None  # no stack yet: the first production deploy
    else:
        status, body = fetch(f"{url.rstrip('/')}/api/health")
        answered = status == 200 and isinstance(body, dict)
        # The database answered but was never migrated (e.g. the first deploy failed before
        # `migrate`): an empty database, so every migration is pending.
        empty = answered and body.get("database") == "ok" and not body.get("schema_revision")
        if not answered or not (body.get("schema_revision") or empty):
            why = "no answer" if status is None else f"HTTP {status}"
            raise FactsError(
                f"production's /api/health gave no schema revision ({why}): the deploy can't tell which "
                "migrations are pending. Bring the database back first (RUNBOOK)."
            )
        revision, previous = body.get("schema_revision") or None, body.get("release") or None
    return {
        "production_image_exists": image_exists,
        **facts_from_chain(chain, revision),
        # The plan backs up a database that has a revision before migrating it (Spec 0.3, #122).
        "database_revision": revision,
        "previous_release": previous,
    }


def stack_outputs(infra_dir: Path, state_bucket: str, commands: Commands) -> dict:
    """The production stack's `stack` output, or {} when there is no stack yet."""
    root = f"-chdir={Path(infra_dir) / ENVIRONMENT}"
    commands(["tofu", root, "init", "-input=false", f"-backend-config=bucket={state_bucket}"], Path.cwd())
    text = commands(["tofu", root, "output", "-json"], Path.cwd(), capture=True) or "{}"
    try:
        return (json.loads(text).get("stack") or {}).get("value") or {}
    except (json.JSONDecodeError, AttributeError):
        raise FactsError("`tofu output -json` did not print JSON") from None


def fetch_json(url: str) -> tuple:
    try:
        with urllib.request.urlopen(url, timeout=HEALTH_TIMEOUT) as response:
            status, text = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, text = error.code, error.read()
    except (urllib.error.URLError, OSError):
        return None, None
    try:
        return status, json.loads(text)
    except ValueError:
        return status, None


def _commands_to_stderr(argv: list[str], cwd: Path, *, stdin: bytes | None = None, capture: bool = False) -> str | None:
    """deploy_runner.run_command, but tofu's chatter goes to stderr: stdout is the facts."""
    result = subprocess.run(argv, cwd=cwd, input=stdin, stdout=subprocess.PIPE if capture else sys.stderr)
    if result.returncode != 0:
        raise StepFailed(f"`{' '.join(argv)}` exited {result.returncode}")
    return result.stdout.decode() if capture else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-production-facts", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    on_main = commands.add_parser("on-main", help="is the commit on main? (GitHub's compare API, no AWS)")
    on_main.add_argument("compare", help="compare/main...<commit> as JSON")
    live = commands.add_parser("live", help="the live production stack's facts (needs the production role)")
    live.add_argument("--migrations", required=True, help="the target's `wedding-deploy-facts --chain`")
    live.add_argument("--commit", required=True, help="the commit being deployed (the image tag)")
    live.add_argument("--state-bucket", default=os.environ.get("TOFU_STATE_BUCKET"), help="default: $TOFU_STATE_BUCKET")
    live.add_argument("--infra-dir", default="infra", help="this checkout's OpenTofu roots (default: infra)")
    args = parser.parse_args(argv)

    try:
        if args.command == "on-main":
            result = commit_on_main(_read_json(args.compare))
        else:
            if not args.state_bucket:
                raise FactsError("no state bucket: pass --state-bucket or set TOFU_STATE_BUCKET")
            chain = _read_json(args.migrations).get("migrations")
            if not isinstance(chain, list):
                raise FactsError("--migrations is not the output of `wedding-deploy-facts --chain`")
            from .deploy_aws import Boto3Cloud  # the AWS SDK lives there (ADR-012)

            outputs = stack_outputs(Path(args.infra_dir), args.state_bucket, _commands_to_stderr)
            result = live_facts(chain, args.commit, cloud=Boto3Cloud(), outputs=outputs, fetch=fetch_json)
    except (FactsError, StepFailed) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID
    print(json.dumps(result, indent=2))
    return 0


def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise FactsError(f"can't read {path}: {type(error).__name__}") from None


if __name__ == "__main__":
    sys.exit(main())
