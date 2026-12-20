"""The Production deploy log comment (Spec 0.1, #107; ADR-017, ADR-020).

Every Deploy production run, go or stop, comments on the Production deploy log issue
(`DEPLOY_LOG_ISSUE`): who asked, why, the commit, a compare link from the previous
Release and the result, mentioning the Tech Deputies (`TECH_DEPUTIES`). This renders the
comment; the workflow only posts it.

    wedding-deploy-log --plan plan.json --commit SHA --actor LOGIN
                       --facts-result R --deploy-result R --run-url URL --repo-url URL
                       [--requested-by TEXT] [--reason TEXT] [--tech-deputies "a, b"]
                       [--failed-step STEP] [--backup-key KEY]

The results are the GitHub job results (success, failure, cancelled, skipped). A plan
file that is missing, empty or not JSON means the run failed before a plan was made;
that is logged too. `--failed-step` is the step the deploy runner says failed (its
`--failed-step-file`). When it failed at or after `switch-api`, the new Release may be
live, so the comment adds a ready-to-run roll back to the previous Release (#109): the
builder's "roll back prod" in chat, the GitHub mobile steps and the `gh api` dispatch.
Nothing rolls back by itself. `--backup-key` is the backup production took right before
migrating (the runner's `--backup-key-file`, Spec 0.3): the comment names it, and after a
failed `migrate` says to restore it if the data must go back. Prints Markdown and exits 0.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def comment(
    *,
    plan: dict | None,
    commit: str,
    requested_by: str,
    reason: str,
    actor: str,
    facts_result: str,
    deploy_result: str,
    run_url: str,
    repo_url: str,
    tech_deputies: str,
    failed_step: str = "",
    backup_key: str = "",
) -> str:
    request = (plan or {}).get("request") or {}
    commit = request.get("commit") or commit
    requested_by = request.get("requested_by") or requested_by or actor
    reason = request.get("reason") or reason or "(none given)"
    result, details = _result(plan, facts_result, deploy_result, failed_step)

    lines = [
        f"### Deploy production: {result}",
        "",
        f"- **Commit:** [`{commit[:7]}`]({repo_url}/commit/{commit})",
        f"- **Requested by:** {requested_by} (run started by `{actor}`)",
        f"- **Reason:** {reason}",
        f"- **Changes:** {_changes(plan, commit, repo_url)}",
        f"- **Result:** {result}",
        *[f"  - {line}" for line in details],
        *([f"- **Backup before migrating:** `{backup_key}`"] if backup_key else []),
        f"- **Run:** {run_url}",
        "",
    ]
    if plan is not None and plan.get("decision") == "go" and deploy_result == "failure" and failed_step:
        lines += _after_a_failed_step(plan, commit, failed_step, repo_url, backup_key)
    mention = plan is None or "mention-tech-deputies" in plan.get("notifications", [])
    if mention:
        lines.append(_mentions(tech_deputies))
    return "\n".join(lines) + "\n"


def _result(plan: dict | None, facts_result: str, deploy_result: str, failed_step: str = "") -> tuple[str, list[str]]:
    if plan is None:
        cancelled = "cancelled" in (facts_result, deploy_result)
        return ("Cancelled" if cancelled else "Failed") + " before a Deploy Plan was made", ["see the run"]
    if plan.get("decision") != "go":
        asked = ["force was asked for; a stopped plan is never forced"] if (plan.get("request") or {}).get("force") else []
        return "Stopped by the Deploy Plan", list(plan.get("reasons") or []) + asked
    # A Forced Deploy (#108): the plan went past failed or missing required checks. Missing
    # checks waived for a commit already built for production (#109) are not bypassed.
    forced = " (FORCED)" if plan.get("forced") else ""
    waived = plan.get("waived_checks") or []
    unwaived = [name for name in plan.get("failed_checks") or [] if name not in waived]
    bypassed = [f"required checks bypassed: {', '.join(unwaived)}"] if forced else []
    if waived:
        bypassed.append(
            f"required checks waived (never ran for this commit; its production image exists): {', '.join(waived)}"
        )
    if deploy_result == "success":
        return f"Deployed to production{forced}", bypassed + [f"steps: {', '.join(plan.get('steps') or [])}"]
    if deploy_result == "cancelled":
        return f"Cancelled while deploying{forced}", bypassed + ["see the run for the steps that ran"]
    if failed_step:
        return f"Failed while deploying{forced}", bypassed + [f"failed step: `{failed_step}` (the run's summary says why)"]
    return f"Failed while deploying{forced}", bypassed + ["see the run: its summary names the failed step"]


# The runner's steps from `switch-api` on (deploy_plan._steps): when one of them fails, the
# new Release's API may already be live.
LIVE_STEPS = ("switch-api", "publish-web", "smoke")


def _after_a_failed_step(plan: dict, commit: str, failed_step: str, repo_url: str, backup_key: str = "") -> list[str]:
    """What is live after a failed step, and how to roll back when the new Release may be."""
    previous = plan.get("previous_release") or None
    if failed_step not in LIVE_STEPS:
        live = f"`{previous[:7]}` is still live" if previous else "nothing was live before"
        lines = [f"The new Release never went live: {live}. Fix forward and deploy again."]
        if failed_step == "backup":
            lines.append("The backup before migrating failed, so no migration ran: the database is as it was.")
        if failed_step == "migrate" and backup_key:
            lines.append(
                f"The migration failed partway, so the database may be partly migrated. If its data must go back to "
                f"before this deploy, restore `{backup_key}` into a new database (RUNBOOK: Restore the latest backup "
                "into a new database, naming this backup)."
            )
        return [*lines, ""]
    if not previous or previous == commit:
        return [
            f"**`{commit[:7]}` may be live and failed at `{failed_step}`.** There is nothing to roll back to "
            "(no earlier Release was live before this run): fix forward and deploy again.",
            "",
        ]
    what = "smoke check" if failed_step == "smoke" else failed_step
    reason = f"Roll back: {what} failed on {commit[:7]}"
    repo = repo_url.rstrip("/").split("github.com/")[-1]
    dispatch = (
        f"gh api -X POST repos/{repo}/actions/workflows/deploy-production.yml/dispatches "
        f'-f ref=main -f "inputs[commit]={previous}" -f "inputs[reason]={reason}"'
    )
    return [
        f"**Roll back?** `{commit[:7]}` may be live and failed at `{failed_step}`. Nothing has been rolled back. "
        f"The Release live before this run was `{previous[:7]}`. To put it back (it reuses that Release's production image if it still exists "
        "and leaves the database alone):",
        "",
        '- **Builder:** tell Claude in chat "roll back prod".',
        "- **Tech Deputy, GitHub mobile:** the repository → Actions → **Deploy production** → **Run workflow**, "
        f"branch `main`, **commit** `{previous}`, reason `{reason}` → **Run workflow**.",
        "- **From a terminal:**",
        "",
        "```",
        dispatch,
        "```",
        "",
    ]


def _changes(plan: dict | None, commit: str, repo_url: str) -> str:
    if plan is None:
        return "unknown (no plan)"
    previous = plan.get("previous_release")
    if not previous:
        return "first Release (nothing live before)"
    if previous == commit:
        return f"none: `{commit[:7]}` is already live"
    return f"[`{previous[:7]}...{commit[:7]}`]({repo_url}/compare/{previous}...{commit})"


def tech_deputy_handles(tech_deputies: str) -> list[str]:
    """The TECH_DEPUTIES variable's GitHub handles: comma or space separated, `@` optional, each once."""
    return list(dict.fromkeys(h.lstrip("@") for h in re.split(r"[\s,]+", tech_deputies or "") if h.strip("@")))


def _mentions(tech_deputies: str) -> str:
    handles = tech_deputy_handles(tech_deputies)
    if not handles:
        return "Tech Deputies: none set (the TECH_DEPUTIES repository variable is empty)"
    return "Tech Deputies: " + " ".join(f"@{h}" for h in handles)


def _read_plan(path: str | None) -> dict | None:
    try:
        plan = json.loads(Path(path).read_text()) if path else None
    except (OSError, ValueError):
        return None
    return plan if isinstance(plan, dict) and "decision" in plan else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-log", description=__doc__.split("\n")[0])
    parser.add_argument("--plan", help="the printed Deploy Plan (missing, empty or not JSON: no plan was made)")
    parser.add_argument("--commit", required=True, help="the commit asked for (the plan's, when there is one, wins)")
    parser.add_argument("--requested-by", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--actor", required=True, help="the GitHub login that started the run")
    parser.add_argument("--facts-result", required=True)
    parser.add_argument("--deploy-result", required=True)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--repo-url", required=True)
    parser.add_argument("--tech-deputies", default="", help="GitHub handles, comma or space separated")
    parser.add_argument("--failed-step", default="", help="the step the deploy runner says failed (empty: none)")
    parser.add_argument("--backup-key", default="", help="the backup taken before migrating (empty: none)")
    args = parser.parse_args(argv)
    print(
        comment(
            plan=_read_plan(args.plan),
            commit=args.commit,
            requested_by=args.requested_by,
            reason=args.reason,
            actor=args.actor,
            facts_result=args.facts_result,
            deploy_result=args.deploy_result,
            run_url=args.run_url,
            repo_url=args.repo_url,
            tech_deputies=args.tech_deputies,
            failed_step=args.failed_step.strip(),
            backup_key=args.backup_key.strip(),
        ),
        end="",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
