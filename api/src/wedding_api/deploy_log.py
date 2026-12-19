"""The Production deploy log comment (Spec 0.1, #107; ADR-017, ADR-020).

Every Deploy production run, go or stop, comments on the Production deploy log issue
(`DEPLOY_LOG_ISSUE`): who asked, why, the commit, a compare link from the previous
Release and the result, mentioning the Tech Deputies (`TECH_DEPUTIES`). This renders the
comment; the workflow only posts it.

    wedding-deploy-log --plan plan.json --commit SHA --actor LOGIN
                       --facts-result R --deploy-result R --run-url URL --repo-url URL
                       [--requested-by TEXT] [--reason TEXT] [--tech-deputies "a, b"]

The results are the GitHub job results (success, failure, cancelled, skipped). A plan
file that is missing, empty or not JSON means the run failed before a plan was made;
that is logged too. Prints Markdown and exits 0.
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
) -> str:
    request = (plan or {}).get("request") or {}
    commit = request.get("commit") or commit
    requested_by = request.get("requested_by") or requested_by or actor
    reason = request.get("reason") or reason or "(none given)"
    result, details = _result(plan, facts_result, deploy_result)

    lines = [
        f"### Deploy production: {result}",
        "",
        f"- **Commit:** [`{commit[:7]}`]({repo_url}/commit/{commit})",
        f"- **Requested by:** {requested_by} (run started by `{actor}`)",
        f"- **Reason:** {reason}",
        f"- **Changes:** {_changes(plan, commit, repo_url)}",
        f"- **Result:** {result}",
        *[f"  - {line}" for line in details],
        f"- **Run:** {run_url}",
        "",
    ]
    mention = plan is None or "mention-tech-deputies" in plan.get("notifications", [])
    if mention:
        lines.append(_mentions(tech_deputies))
    return "\n".join(lines) + "\n"


def _result(plan: dict | None, facts_result: str, deploy_result: str) -> tuple[str, list[str]]:
    if plan is None:
        cancelled = "cancelled" in (facts_result, deploy_result)
        return ("Cancelled" if cancelled else "Failed") + " before a Deploy Plan was made", ["see the run"]
    if plan.get("decision") != "go":
        return "Stopped by the Deploy Plan", list(plan.get("reasons") or [])
    if deploy_result == "success":
        return "Deployed to production", [f"steps: {', '.join(plan.get('steps') or [])}"]
    if deploy_result == "cancelled":
        return "Cancelled while deploying", ["see the run for the steps that ran"]
    return "Failed while deploying", ["see the run: its summary names the failed step"]


def _changes(plan: dict | None, commit: str, repo_url: str) -> str:
    if plan is None:
        return "unknown (no plan)"
    previous = plan.get("previous_release")
    if not previous:
        return "first Release (nothing live before)"
    if previous == commit:
        return f"none: `{commit[:7]}` is already live"
    return f"[`{previous[:7]}...{commit[:7]}`]({repo_url}/compare/{previous}...{commit})"


def _mentions(tech_deputies: str) -> str:
    handles = list(dict.fromkeys(h.lstrip("@") for h in re.split(r"[\s,]+", tech_deputies or "") if h.strip("@")))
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
        ),
        end="",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
