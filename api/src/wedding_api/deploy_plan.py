"""The Deploy Plan: every deploy rule in one pure function (Spec 0.1, ADR-017, ADR-020).

Deploy workflows only gather facts, ask for a plan and execute its steps:

    wedding-deploy-plan [FILE]            read {"request": …, "facts": …} as JSON from
                                          FILE (default stdin) and print the plan as JSON
    wedding-deploy-plan --required-checks print the named required-check list
    wedding-deploy-plan --summary PLAN    print a printed plan as Markdown, for the
                                          workflow's run summary

Exit 0 whenever a plan is printed, whether its decision is go or stop (a stopped
production plan still has notifications to send); exit 2 on malformed input, with
{"error": …}. The input and output shapes are documented in
docs/developer/features/deploys.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

PRODUCTION = "production"
MAIN_REF = "refs/heads/main"
MAIN_TO_STAGING = "main-to-staging"
BRANCH_TO_STAGING = "branch-to-staging"
KINDS = (MAIN_TO_STAGING, BRANCH_TO_STAGING, PRODUCTION)

# The named required checks (CI job names). docs-build and api-image joined in #105,
# release-compat (the Release in production works on the candidate schema) in #110, the
# scans (dependency-scan, image-scan, secret-scan) in #154; #6 adds cross-Household
# access tests.
REQUIRED_CHECKS = (
    "api-tests",
    "web-tests",
    "e2e-tests",
    "migration-checks",
    "tofu-validate",
    "docs-build",
    "api-image",
    "release-compat",
    "dependency-scan",
    "image-scan",
    "secret-scan",
)
CHECK_RESULTS = ("pass", "fail", "missing")

INVALID = 2


class PlanInputError(ValueError):
    pass


def plan(request: dict, facts: dict) -> dict:
    """Go or stop, with reasons, the ordered steps and the notifications."""
    _validate(request, facts)
    kind = request["kind"]
    force = request.get("force") is True
    checks = _check_results(facts.get("checks") or {})
    failed = [name for name in REQUIRED_CHECKS if checks[name] != "pass"]

    # The database is at a revision the target code doesn't know: an older Release.
    rollback = kind == PRODUCTION and facts["database_revision_known"] is False
    # Production never uses anything a staging run built; an existing production
    # image (immutable tag) for this commit is reused, e.g. for a rollback.
    reuse_image = kind == PRODUCTION and facts["production_image_exists"] is True
    # That image means this exact commit was built for production and let through its gate
    # once, so required checks added since (they never ran for it) are waived; a check that
    # ran and failed still stops it (#109 rollbacks to commits before #105 or #110).
    waived = [name for name in failed if checks[name] == "missing"] if reuse_image else []
    blocking = [name for name in failed if name not in waived]

    reasons: list[str] = []
    forced = False
    if kind == PRODUCTION:
        if facts["workflow_ref"] != MAIN_REF:
            reasons.append(f"Deploy production runs only from main, not {facts['workflow_ref']}")
        if facts["commit_on_main"] is not True:
            reasons.append("production deploys only from a commit on main")
        if blocking:
            if force:
                forced = True
            else:
                reasons.append(f"required checks did not pass: {', '.join(blocking)}")
        # Applies even when forced. A rollback runs no migrations, so none can block it.
        freeze_from = facts.get("change_freeze_from") or None
        if freeze_from and not rollback and date.fromisoformat(facts["today"]) >= date.fromisoformat(freeze_from):
            for migration in facts.get("pending_migrations") or []:
                if migration.get("phase") != "expand":  # an unlabelled migration counts as contract
                    reasons.append(
                        f"Change Freeze since {freeze_from}: contract migration {migration['revision']} can't ship"
                    )
    elif kind == MAIN_TO_STAGING and failed:
        reasons.append(f"CI did not pass on main: {', '.join(failed)}")
    # branch-to-staging goes regardless and reports `checks` and `failed_checks`.

    go = not reasons
    forced = forced and go
    notifications: list[str] = []
    if kind == PRODUCTION:
        notifications = ["deploy-log-comment", "mention-tech-deputies"]
        if forced:
            notifications.append("open-forced-deploy-issue")
    return {
        "decision": "go" if go else "stop",
        "reasons": reasons,
        "forced": forced,
        "failed_checks": failed,
        "waived_checks": waived,
        "checks": checks,
        "environment": PRODUCTION if kind == PRODUCTION else "staging",
        "rollback": rollback,
        "image": "reuse" if reuse_image else "build",
        "steps": _steps(kind, rollback, reuse_image, _backup_first(kind, rollback, facts)) if go else [],
        "notifications": notifications,
        "previous_release": facts.get("previous_release") or None,
        "request": request,
    }


def summary(result: dict) -> str:
    """A printed plan as Markdown for $GITHUB_STEP_SUMMARY: decision, checks, steps."""
    request = result["request"]
    decision = "Go" if result["decision"] == "go" else "Stop"
    lines = [
        f"## Deploy Plan: {request['kind']} of `{request['commit']}` to {result['environment']}",
        "",
        f"**{decision}**" + (" (FORCED: required checks bypassed)" if result["forced"] else ""),
    ]
    lines += [f"- {reason}" for reason in result["reasons"]]
    waived = result.get("waived_checks") or []
    if waived and result["decision"] == "go":
        lines += [
            "",
            f"Waived: {', '.join(waived)} never ran for this commit; its production image exists, "
            "so production's gate already let it through once.",
        ]
    unwaived = [name for name in result["failed_checks"] if name not in waived]
    if result["decision"] == "go" and unwaived and not result["forced"]:
        lines += ["", f"Goes anyway; these checks did not pass: {', '.join(unwaived)}"]
    lines += ["", "| Check | Result |", "| :-- | :-- |"]
    for name, outcome in result["checks"].items():
        lines.append(f"| `{name}` | {outcome if outcome == 'pass' else f'**{outcome}**'} |")
    if result["steps"]:
        lines += ["", "Steps: " + ", ".join(f"`{step}`" for step in result["steps"])]
    return "\n".join(lines) + "\n"


def _backup_first(kind: str, rollback: bool, facts: dict) -> bool:
    """Production backs up right before it migrates a database that holds data (Spec 0.3, #122).

    Only when migrations are pending and the live database has a schema revision: an empty
    or never-migrated database has nothing to lose, a rollback runs no migrations, staging
    is reset and seeded. Without the `database_revision` fact at all it backs up, to be safe.
    A Forced Deploy keeps it: force is about checks, not runtime steps.
    """
    if kind != PRODUCTION or rollback or not facts.get("pending_migrations"):
        return False
    return "database_revision" not in facts or bool(facts["database_revision"])


def _steps(kind: str, rollback: bool, reuse_image: bool, backup: bool = False) -> list[str]:
    if kind != PRODUCTION:
        database = ["reset-and-seed"]  # the ops function also checks the Environment Marker
    elif rollback:
        database = ["skip-migrations-rollback"]
    else:
        database = ["backup", "migrate"] if backup else ["migrate"]
    build = [] if reuse_image else ["build-image"]
    # The Super Admin comes from configuration after every database step, and new or changed
    # Catalogue strings are translated before the new API goes live (Spec 4.2). A rollback leaves
    # the database alone: the older Release's keys were kept, so it finds its text as it is.
    after_database = [] if rollback and kind == PRODUCTION else ["ensure-super-admin", "translate-catalogue"]
    return [*build, "build-web", "apply-infra", *database, *after_database, "switch-api", "publish-web", "smoke"]


def _check_results(reported: dict) -> dict:
    """Every required check, plus any other reported; a required check never reported is missing."""
    results = {name: "missing" for name in REQUIRED_CHECKS}
    results.update(reported)
    return results


def _validate(request: dict, facts: dict) -> None:
    if not isinstance(request, dict) or not isinstance(facts, dict):
        raise PlanInputError("input must be an object with request and facts objects")
    if request.get("kind") not in KINDS:
        raise PlanInputError(f"request.kind must be one of {', '.join(KINDS)}")
    if not isinstance(request.get("commit"), str) or not request["commit"]:
        raise PlanInputError("request.commit is required")
    if "force" in request and not isinstance(request["force"], bool):
        raise PlanInputError("request.force must be true or false")

    checks = facts.get("checks") or {}
    if not isinstance(checks, dict):
        raise PlanInputError("facts.checks must be an object of check name to result")
    for name, result in checks.items():
        if result not in CHECK_RESULTS:
            raise PlanInputError(f"facts.checks.{name} must be pass, fail or missing")

    production = request["kind"] == PRODUCTION
    if production and (not isinstance(facts.get("workflow_ref"), str) or not facts["workflow_ref"]):
        raise PlanInputError("facts.workflow_ref (the ref Deploy production ran from) is required for production")
    for key in ("commit_on_main", "database_revision_known", "production_image_exists"):
        if (production or key in facts) and not isinstance(facts.get(key), bool):
            raise PlanInputError(f"facts.{key} must be true or false")
    freeze_from = facts.get("change_freeze_from") or None
    for key, needed in (("change_freeze_from", freeze_from is not None), ("today", production and freeze_from)):
        if needed or facts.get(key):
            try:
                date.fromisoformat(facts.get(key) or "")
            except (TypeError, ValueError):
                raise PlanInputError(f"facts.{key} must be a date (YYYY-MM-DD)") from None
    revision = facts.get("database_revision")
    if revision is not None and not isinstance(revision, str):
        raise PlanInputError("facts.database_revision (the live schema revision) must be text or null")
    migrations = facts.get("pending_migrations") or []
    if not isinstance(migrations, list):
        raise PlanInputError("facts.pending_migrations must be a list")
    for i, migration in enumerate(migrations):
        if not isinstance(migration, dict) or not migration.get("revision"):
            raise PlanInputError(f"facts.pending_migrations[{i}].revision is required")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-plan", description=__doc__.split("\n")[0])
    parser.add_argument("file", nargs="?", help="JSON file with request and facts (default: stdin)")
    parser.add_argument("--required-checks", action="store_true", help="print the required-check list")
    parser.add_argument("--summary", metavar="PLAN", help="print the plan in this file (the output of a run) as Markdown")
    args = parser.parse_args(argv)

    if args.summary:
        try:
            print(summary(json.loads(open(args.summary).read())), end="")
        except (OSError, ValueError, KeyError, TypeError) as error:
            _print({"error": f"not a plan: {type(error).__name__}"})
            return INVALID
        return 0
    if args.required_checks:
        _print({"required_checks": list(REQUIRED_CHECKS)})
        return 0
    try:
        text = open(args.file).read() if args.file and args.file != "-" else sys.stdin.read()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            raise PlanInputError("input is not JSON") from None
        if not isinstance(data, dict):
            raise PlanInputError("input must be an object with request and facts objects")
        result = plan(data.get("request"), data.get("facts"))
    except PlanInputError as error:
        _print({"error": str(error)})
        return INVALID
    _print(result)
    return 0


def _print(obj: dict) -> None:
    print(json.dumps(obj, indent=2))


if __name__ == "__main__":
    sys.exit(main())
