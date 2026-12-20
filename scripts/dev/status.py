#!/usr/bin/env python3
"""Where the build stands, read live from GitHub (issues, sub-issues, blocked-by
links, open PRs and branches). Prints Markdown: progress per epic and spec, what is
being built, what is ready, what is blocked and by what, human work, and next steps.

Usage: scripts/dev/status.sh [--all]   (--all also lists finished epics)
Needs only `gh` (REST) and `git`; no database, no AWS.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

REPO = "jaishankarh/dj-wedding-planner-hub"
QUESTIONS_ISSUE = 120
IN_PROGRESS = "in-progress"


def gh(path: str):
    out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def gh_pages(path: str) -> list:
    items, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = gh(f"{path}{sep}per_page=100&page={page}")
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def labels(issue) -> set[str]:
    return {label["name"] for label in issue["labels"]}


def number_from_url(url: str | None) -> int | None:
    return int(url.rsplit("/", 1)[1]) if url else None


def sort_key(issue) -> tuple:
    # "Spec 2.1: ..." / "Epic 6a: ..." sort by their numbers, then by issue number.
    m = re.match(r"(?:Spec|Epic) ([0-9A-Z]+)(?:\.([0-9]+))?", issue["title"])
    if not m:
        return (99, "", 0, issue["number"])
    head = m.group(1)
    num = re.match(r"(\d+)(\D*)", head)
    major = int(num.group(1)) if num else 98
    suffix = num.group(2) if num else head
    return (major, suffix, int(m.group(2) or 0), issue["number"])


def spec_code(title: str) -> str | None:
    m = re.match(r"Spec ([0-9A-Za-z]+\.[0-9]+)", title)
    return m.group(1) if m else None


def remote_branches() -> set[str]:
    try:
        out = subprocess.run(
            ["git", "ls-remote", "--heads", f"https://github.com/{REPO}"],
            check=True, capture_output=True, text=True, timeout=60,
        ).stdout
    except Exception:
        return set()
    return {line.split("refs/heads/", 1)[1] for line in out.splitlines() if "refs/heads/" in line}


def pr_checks(sha: str) -> str:
    runs = gh(f"repos/{REPO}/commits/{sha}/check-runs?per_page=100").get("check_runs", [])
    if not runs:
        return "no checks yet"
    if any(r["status"] != "completed" for r in runs):
        return "checks running"
    bad = [r["name"] for r in runs if r["conclusion"] not in ("success", "skipped", "neutral")]
    return f"failing: {', '.join(sorted(set(bad)))}" if bad else "checks green"


def main() -> int:
    show_all = "--all" in sys.argv
    issues = [i for i in gh_pages(f"repos/{REPO}/issues?state=all") if "pull_request" not in i]
    by_num = {i["number"]: i for i in issues}
    children: dict[int, list] = {}
    for i in issues:
        parent = number_from_url(i.get("parent_issue_url"))
        if parent:
            children.setdefault(parent, []).append(i)

    prs = gh_pages(f"repos/{REPO}/pulls?state=open")
    branches = remote_branches()

    # Which issues an open PR will close, and which spec branches exist.
    in_pr: dict[int, int] = {}
    for pr in prs:
        text = f"{pr['title']}\n{pr.get('body') or ''}"
        for n in re.findall(r"(?i)(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s*#(\d+)", text):
            in_pr[int(n)] = pr["number"]
        for n in re.findall(r"(?i)(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)[^\n]*", text):
            for m in re.findall(r"#(\d+)", n):
                in_pr.setdefault(int(m), pr["number"])

    def blockers(issue) -> list[int]:
        if issue["state"] != "open" or not (issue.get("issue_dependencies_summary") or {}).get("blocked_by"):
            return []
        deps = gh(f"repos/{REPO}/issues/{issue['number']}/dependencies/blocked_by")
        return [d["number"] for d in deps if d["state"] == "open"]

    def ticket_state(t) -> tuple[str, str]:
        n = t["number"]
        if t["state"] == "closed":
            return "done", ""
        if n in in_pr:
            return "in PR", f"PR #{in_pr[n]}"
        if IN_PROGRESS in labels(t):
            return "building", ""
        if "ready-for-human" in labels(t):
            b = blockers(t)
            return ("human, waiting", "on " + ", ".join(f"#{x}" for x in b)) if b else ("human, ready", "")
        b = blockers(t)
        if b:
            return "blocked", "by " + ", ".join(f"#{x}" for x in b)
        return "ready", ""

    epics = sorted((i for i in issues if "epic" in labels(i)), key=sort_key)
    lines: list[str] = ["# Build status", ""]
    ready_specs, building_specs, waiting_specs, unwritten, human = [], [], [], [], []

    for epic in epics:
        specs = sorted((c for c in children.get(epic["number"], []) if "spec" in labels(c)), key=sort_key)
        if epic["state"] == "closed" and not show_all:
            continue
        done_specs = sum(1 for s in specs if s["state"] == "closed")
        lines.append(f"## {epic['title']} (#{epic['number']}): {done_specs}/{len(specs)} specs done")
        for spec in specs:
            code = spec_code(spec["title"]) or ""
            tickets = sorted(children.get(spec["number"], []), key=lambda t: t["number"])
            placeholder = (spec.get("body") or "").lstrip().startswith("**Placeholder.**")
            branch = f"claude/spec-{code.replace('.', '-').lower()}" if code else ""
            on_branch = branch in branches
            spec_pr = in_pr.get(spec["number"])
            if spec["state"] == "closed":
                status = "done"
            elif placeholder:
                status = "not written"
                unwritten.append(spec)
            elif not tickets:
                status = "written, no tickets (run /to-tickets)"
                unwritten.append(spec)
            else:
                status = ""
            states = [(t, *ticket_state(t)) for t in tickets] if status == "" else []
            if states:
                done = sum(1 for _, s, _ in states if s == "done")
                counts: dict[str, int] = {}
                for _, s, _ in states:
                    counts[s] = counts.get(s, 0) + 1
                summary = ", ".join(f"{v} {k}" for k, v in counts.items() if k != "done")
                building = (
                    spec_pr or on_branch or IN_PROGRESS in labels(spec)
                    or any(s in ("in PR", "building") for _, s, _ in states)
                )
                if done == len(states):
                    status = f"all {done} tickets done (close the spec)"
                else:
                    status = f"{done}/{len(states)} tickets done; {summary}"
                    if building:
                        where = f"PR #{spec_pr}" if spec_pr else (f"branch `{branch}`" if on_branch else "session running")
                        status = f"**building** ({where}); " + status
                        building_specs.append(spec)
                    elif any(s == "ready" for _, s, _ in states):
                        ready_specs.append(spec)
                    elif any(s == "blocked" for _, s, _ in states):
                        own = {t["number"] for t in tickets}
                        outside = {int(x) for _, s, w in states if s == "blocked" for x in re.findall(r"#(\d+)", w)} - own
                        waiting_specs.append((spec, sorted(outside)))
            lines.append(f"- {spec['title']} (#{spec['number']}): {status}")
            for t, s, why in states:
                if s.startswith("human"):
                    human.append((t, s, why))
                if s in ("done",) and not show_all:
                    continue
                lines.append(f"  - #{t['number']} {t['title']}: {s}{(' ' + why) if why else ''}")
        lines.append("")

    # Human tickets outside the epic tree (e.g. setup issues).
    seen = {t["number"] for t, _, _ in human}
    for i in issues:
        if i["state"] == "open" and "ready-for-human" in labels(i) and i["number"] not in seen and i["number"] != QUESTIONS_ISSUE:
            human.append((i, "human", ""))

    lines.append("## Open pull requests")
    if not prs:
        lines.append("- none")
    for pr in prs:
        lines.append(f"- PR #{pr['number']} {pr['title']} (`{pr['head']['ref']}`): {pr_checks(pr['head']['sha'])}"
                     + (" (draft)" if pr.get("draft") else ""))
    lines.append("")

    lines.append("## Waiting on the builder")
    q = by_num.get(QUESTIONS_ISSUE)
    if q and q["state"] == "open":
        lines.append(f"- Questions: #{QUESTIONS_ISSUE} ({q['comments']} comments; only BLOCKING ones hold up work)")
    for t, s, why in sorted(human, key=lambda x: x[0]["number"]):
        lines.append(f"- #{t['number']} {t['title']}{(' (' + s + (' ' + why if why else '') + ')') if s != 'human' else ''}")
    lines.append("")

    lines.append("## Next steps")
    for pr in prs:
        if pr_checks(pr["head"]["sha"]) == "checks green" and not pr.get("draft"):
            lines.append(f"- Merge PR #{pr['number']} ({pr['title']}): checks are green.")
    for spec in ready_specs:
        lines.append(f"- Start a build session for {spec['title']} (#{spec['number']}): it has unblocked tickets.")
    for spec, by in waiting_specs:
        lines.append(f"- {spec['title']} (#{spec['number']}) waits on "
                     + (", ".join(f"#{b} ({by_num[b]['title'].split(':')[0]})" for b in by) if by else "its own earlier tickets") + ".")
    if unwritten:
        nxt = [s for s in sorted(unwritten, key=sort_key)][:8]
        lines.append("- Write specs and tickets next (/to-spec then /to-tickets): "
                     + ", ".join(f"{spec_code(s['title']) or s['title']} (#{s['number']})" for s in nxt) + ".")
    if not (prs or ready_specs or waiting_specs or unwritten):
        lines.append("- Nothing queued.")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
