"""The `forced-deploy` issue (Spec 0.1, #108; ADR-020).

A Forced Deploy that goes (the plan's notifications include `open-forced-deploy-issue`)
opens one issue, 'Fix checks bypassed on <date>', labelled `forced-deploy`, listing the
failed checks and the run link and assigned to the Tech Deputies. The first time every
required check passes on main, each open `forced-deploy` issue is closed with a comment
linking that run. The workflows only call:

    wedding-deploy-forced open --plan plan.json --today YYYY-MM-DD --run-url URL
                               --repo-url URL [--tech-deputies "a, b"]
        Deploy production's log job. Prints `opened #<n>`, or that it isn't a
        Forced Deploy (a missing, empty or stopped plan, or force with every check
        passing) and calls nothing.

    wedding-deploy-forced close --checks checks.json --run-url URL
        Deploy to staging, after CI finished on main. checks.json is the output of
        wedding-deploy-checks. Closes only when every required check passed.

GitHub is reached with $GH_TOKEN for $GITHUB_REPOSITORY ($GITHUB_API_URL, default
https://api.github.com); the token needs `issues: write`. Exit 0 when done, 2 on a
usage error or a refused GitHub call, with {"error": …} on stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from .deploy_log import tech_deputy_handles
from .deploy_plan import REQUIRED_CHECKS

LABEL = "forced-deploy"
INVALID = 2


class GitHubError(RuntimeError):
    pass


class GitHub(Protocol):
    def request(self, method: str, path: str, body: dict | None = None) -> tuple[int, object]:
        """`path` is relative to the repository (`issues`, `labels/<name>`); returns (status, JSON)."""


class RestGitHub:
    def __init__(self, token: str, repository: str, api_url: str = "https://api.github.com"):
        self._base = f"{api_url.rstrip('/')}/repos/{repository}/"
        self._token = token

    def request(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self._base + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self._token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                status, text = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, text = error.code, error.read()
        return status, json.loads(text) if text else None


def rest_github() -> RestGitHub:
    token, repository = os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repository:
        raise GitHubError("GH_TOKEN and GITHUB_REPOSITORY must be set")
    return RestGitHub(token, repository, os.environ.get("GITHUB_API_URL", "https://api.github.com"))


def forced_issue(plan: dict | None, *, today: str, run_url: str, repo_url: str, tech_deputies: str) -> dict | None:
    """The issue a Forced Deploy opens, or None when the plan opens none."""
    if not plan or "open-forced-deploy-issue" not in (plan.get("notifications") or []):
        return None
    request = plan.get("request") or {}
    commit = request.get("commit", "")
    deputies = tech_deputy_handles(tech_deputies)
    lines = [
        f"A Forced Deploy put [`{commit[:7]}`]({repo_url}/commit/{commit}) on production on {today} "
        "although these required checks had not passed:",
        "",
        *[f"- `{name}`" for name in plan.get("failed_checks") or []],
        "",
        f"- **Requested by:** {request.get('requested_by') or request.get('actor') or 'unknown'}",
        f"- **Run:** {run_url}",
        "",
        "Fix them on `main` the same day. This issue closes by itself, with a link, the first time "
        "every required check passes on `main` (RUNBOOK → Forced deploy).",
    ]
    if not deputies:
        lines += ["", "No Tech Deputies to assign: the TECH_DEPUTIES repository variable is empty."]
    return {
        "title": f"Fix checks bypassed on {today}",
        "body": "\n".join(lines) + "\n",
        "labels": [LABEL],
        "assignees": deputies,
    }


def open_forced_issue(github: GitHub, issue: dict) -> int:
    status, _ = github.request("GET", f"labels/{LABEL}")
    if status == 404:
        _ok(github.request("POST", "labels", {"name": LABEL, "color": "b60205", "description": "Production deployed past failed checks"}), "creating the label")
    created = _ok(github.request("POST", "issues", issue), "opening the issue")
    return created["number"]


def close_forced_issues(github: GitHub, checks: dict, run_url: str) -> list[int]:
    """Close every open forced-deploy issue, only when every required check passed."""
    if any(checks.get(name) != "pass" for name in REQUIRED_CHECKS):
        return []
    found = _ok(github.request("GET", f"issues?state=open&labels={LABEL}&per_page=100"), "listing the issues")
    closed = []
    for issue in found:
        number = issue["number"]
        comment = f"Every required check passed on `main` in {run_url}: closing."
        _ok(github.request("POST", f"issues/{number}/comments", {"body": comment}), f"commenting on #{number}")
        _ok(github.request("PATCH", f"issues/{number}", {"state": "closed", "state_reason": "completed"}), f"closing #{number}")
        closed.append(number)
    return closed


def _ok(answer: tuple, doing: str):
    status, data = answer
    if not 200 <= status < 300:
        message = data.get("message") if isinstance(data, dict) else ""
        raise GitHubError(f"GitHub refused {doing}: HTTP {status} {message}".strip())
    return data


def _read_json(path: str):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-deploy-forced", description=__doc__.split("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    opening = commands.add_parser("open", help="open the forced-deploy issue of a Forced Deploy")
    opening.add_argument("--plan", required=True, help="the printed Deploy Plan (missing or empty: none)")
    opening.add_argument("--today", required=True, help="the date in India, YYYY-MM-DD")
    opening.add_argument("--run-url", required=True)
    opening.add_argument("--repo-url", required=True)
    opening.add_argument("--tech-deputies", default="")
    closing = commands.add_parser("close", help="close open forced-deploy issues after a fully green run on main")
    closing.add_argument("--checks", required=True, help="the output of wedding-deploy-checks")
    closing.add_argument("--run-url", required=True, help="the CI run whose checks these are")
    args = parser.parse_args(argv)

    try:
        if args.command == "open":
            plan = _read_json(args.plan)
            issue = forced_issue(
                plan if isinstance(plan, dict) else None,
                today=args.today,
                run_url=args.run_url,
                repo_url=args.repo_url,
                tech_deputies=args.tech_deputies,
            )
            if issue is None:
                print("no forced-deploy issue: not a Forced Deploy")
                return 0
            print(f"opened #{open_forced_issue(rest_github(), issue)}: {issue['title']}")
            return 0
        checks = (_read_json(args.checks) or {}).get("checks")
        if not isinstance(checks, dict):
            raise GitHubError("--checks is not the output of wedding-deploy-checks")
        closed = close_forced_issues(rest_github(), checks, args.run_url)
        print(f"closed {', '.join(f'#{n}' for n in closed)}" if closed else "no forced-deploy issue closed")
        return 0
    except GitHubError as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID


if __name__ == "__main__":
    sys.exit(main())
