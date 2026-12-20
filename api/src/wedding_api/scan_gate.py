"""The scan gate: the rules of the dependency-scan, image-scan and secret-scan CI checks
(Spec 0.2, #154; ADR-020, ADR-024).

The pinned scanners only report (Trivy for vulnerabilities, gitleaks for secrets;
`scripts/dev/scan.sh` runs them). This decides pass or fail, so the rules live in tested
code, not in workflow YAML:

    wedding-scan-gate vulns REPORT... [--accepted FILE] [--today D] [--scan NAME] [--summary FILE]
        Trivy JSON reports. Fails (exit 1) on any HIGH or CRITICAL finding that no live
        Accepted Finding covers, and on any expired or malformed Accepted Finding.
    wedding-scan-gate check-accepted [--accepted FILE] [--today D]
        Checks the Accepted Findings file alone.
    wedding-scan-gate secrets REPORT [--summary FILE]
        A gitleaks JSON report. Any finding fails: a secret is rotated, never accepted,
        so this command takes no accepted list. Names rule, file, line and commit, never
        the secret.
    wedding-scan-gate canary-vulns REPORT --package NAME...
    wedding-scan-gate canary-secrets REPORT
        Pass only when the scan of the planted fixtures (security/fixtures/) caught every
        planted package, or the planted secret: proof the pinned scanner still works.

The Accepted Findings file (default security/accepted-findings.yaml) is
`findings: [...]`, each entry with exactly id, package, reason, accepted_by and expires
(a date at most 30 days after today). An entry covers a finding with the same id and
package until the end of its expiry day; after that it suppresses nothing and fails the
scan until it is removed or renewed. Exit 2 on input that isn't a scanner report.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BLOCKING_SEVERITIES = ("CRITICAL", "HIGH")
MAX_DAYS_AHEAD = 30
FIELDS = ("id", "package", "reason", "accepted_by", "expires")
DEFAULT_ACCEPTED = Path(__file__).resolve().parents[3] / "security" / "accepted-findings.yaml"
# A vulnerability id starts with an upper-case source prefix: CVE-, GHSA-, PYSEC-,
# GO-, RUSTSEC-, NSWG-ECO-, DLA-… gitleaks rule ids are lower case and its fingerprints
# hold colons, so neither can pass for one.
VULNERABILITY_ID = re.compile(r"^[A-Z][A-Z0-9]*(-[A-Za-z0-9]+)+$")
SECRET_REFUSED = "only vulnerability findings can be accepted: a secret is rotated, never accepted"

PASS, FAIL, INVALID = 0, 1, 2


class ScanInputError(ValueError):
    pass


@dataclass(frozen=True)
class Finding:
    id: str
    package: str
    version: str
    fixed: str
    severity: str
    target: str


@dataclass(frozen=True)
class Accepted:
    id: str
    package: str
    reason: str
    accepted_by: str
    expires: date


def read_accepted(text: str, today: date) -> tuple[list[Accepted], list[str]]:
    """The live entries and the problems (expired or malformed entries) of the file."""
    import yaml  # only the scan jobs need it

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        return [], [f"accepted-findings: not YAML ({error.__class__.__name__})"]
    if not isinstance(data, dict) or set(data) != {"findings"} or not isinstance(data["findings"], list):
        return [], ["accepted-findings: the file must be a mapping with one key, `findings`, holding a list"]

    live: list[Accepted] = []
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    for number, raw in enumerate(data["findings"], start=1):
        where = f"accepted-findings entry {number}"
        if not isinstance(raw, dict):
            problems.append(f"{where}: not a mapping")
            continue
        label = f"{where} ({raw.get('id', '?')})"
        if str(raw.get("kind", raw.get("type", ""))).lower() == "secret":
            problems.append(f"{label}: {SECRET_REFUSED}")
            continue
        entry_id = raw.get("id")
        if isinstance(entry_id, str) and entry_id.strip() and not VULNERABILITY_ID.match(entry_id):
            problems.append(f"{label}: `{entry_id}` is not a vulnerability id; {SECRET_REFUSED}")
            continue
        unknown = sorted(set(raw) - set(FIELDS))
        if unknown:
            problems.append(f"{label}: unknown field {', '.join(unknown)}")
        missing = [name for name in FIELDS[:4] if not isinstance(raw.get(name), str) or not raw[name].strip()]
        for name in missing:
            problems.append(f"{label}: `{name}` is missing or empty")
        expires = _date(raw.get("expires"))
        if expires is None:
            problems.append(f"{label}: `expires` must be a date (YYYY-MM-DD)")
        elif expires > today + timedelta(days=MAX_DAYS_AHEAD):
            problems.append(f"{label}: expires {expires} is more than {MAX_DAYS_AHEAD} days ahead")
        elif expires < today:
            problems.append(f"{label}: expired on {expires}; fix the finding or renew the entry with review")
        if unknown or missing or expires is None or expires < today or expires > today + timedelta(MAX_DAYS_AHEAD):
            continue
        key = (raw["id"], raw["package"])
        if key in seen:
            problems.append(f"{label}: duplicate entry for {raw['id']} in {raw['package']}")
            continue
        seen.add(key)
        live.append(Accepted(raw["id"], raw["package"], raw["reason"].strip(), raw["accepted_by"].strip(), expires))
    return live, problems


def _date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


def trivy_findings(report: dict) -> list[Finding]:
    """Every HIGH or CRITICAL vulnerability in a Trivy JSON report."""
    if not isinstance(report, dict) or not isinstance(report.get("Results", []), list):
        raise ScanInputError("not a Trivy JSON report (no Results list)")
    findings = []
    for result in report.get("Results") or []:
        for vuln in result.get("Vulnerabilities") or []:
            if vuln.get("Severity") in BLOCKING_SEVERITIES:
                findings.append(
                    Finding(
                        id=vuln["VulnerabilityID"],
                        package=vuln["PkgName"],
                        version=vuln.get("InstalledVersion", ""),
                        fixed=vuln.get("FixedVersion") or "no fix yet",
                        severity=vuln["Severity"],
                        target=result.get("Target", ""),
                    )
                )
    return findings


def _load_json(path: str):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise ScanInputError(f"{path}: not a JSON report ({error.__class__.__name__})") from None


def _today(value: str | None) -> date:
    return date.fromisoformat(value) if value else datetime.now(timezone.utc).date()


def _emit(lines: list[str], summary: str | None) -> None:
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if summary:
        with open(summary, "a") as out:
            out.write(text + "\n")


def _problem_lines(problems: list[str]) -> list[str]:
    if not problems:
        return []
    return ["", "**Accepted Findings file problems** (each fails the scan):", *[f"- {p}" for p in problems]]


def run_vulns(args) -> int:
    today = _today(args.today)
    findings: list[Finding] = []
    for path in args.reports:
        findings.extend(trivy_findings(_load_json(path)))
    live, problems = read_accepted(Path(args.accepted).read_text(), today)
    covered = {(a.id, a.package): a for a in live}
    blocking = [f for f in findings if (f.id, f.package) not in covered]
    accepted = [f for f in findings if (f.id, f.package) in covered]

    failed = bool(blocking or problems)
    lines = [f"## {args.scan}: {'FAIL' if failed else 'pass'}", ""]
    if not findings:
        lines.append("No high or critical finding.")
    if blocking:
        lines += [
            f"{len(blocking)} high or critical finding(s) not accepted:",
            "",
            "| Finding | Package | Installed | Fixed in | Severity | Where |",
            "| :-- | :-- | :-- | :-- | :-- | :-- |",
        ]
        lines += [
            f"| {f.id} | {f.package} | {f.version} | {f.fixed} | {f.severity} | {f.target} |" for f in blocking
        ]
    if accepted:
        lines += ["", "Accepted (security/accepted-findings.yaml):", ""]
        lines += [
            f"- {f.id} in {f.package} ({f.target}): accepted by {covered[(f.id, f.package)].accepted_by} "
            f"until {covered[(f.id, f.package)].expires}"
            for f in accepted
        ]
    soon = sorted({a for a in live if a.expires <= today + timedelta(days=7)}, key=lambda a: a.expires)
    if soon:
        lines += ["", "Expiring within 7 days: " + ", ".join(f"{a.id} in {a.package} ({a.expires})" for a in soon)]
    lines += _problem_lines(problems)
    if blocking:
        lines += ["", "Fix: upgrade the package (or base image); if no fix exists yet, add an Accepted Finding."]
    _emit(lines, args.summary)
    return FAIL if failed else PASS


def run_check_accepted(args) -> int:
    live, problems = read_accepted(Path(args.accepted).read_text(), _today(args.today))
    lines = [f"Accepted Findings: {len(live)} live entr{'y' if len(live) == 1 else 'ies'}"]
    lines += _problem_lines(problems)
    _emit(lines, None)
    return FAIL if problems else PASS


def _gitleaks(path: str) -> list[dict]:
    report = _load_json(path)
    if not isinstance(report, list) or not all(isinstance(item, dict) for item in report):
        raise ScanInputError(f"{path}: not a gitleaks JSON report (a list of findings)")
    return report


def run_secrets(args) -> int:
    leaks = _gitleaks(args.report)
    if not leaks:
        _emit(["## secret-scan: pass", "", "No secret in the git history."], args.summary)
        return PASS
    lines = [
        "## secret-scan: FAIL",
        "",
        f"{len(leaks)} secret(s) found. Rotate each one at its provider now (RUNBOOK, \"A key or password "
        "leaked\"), then remove it from the code; a secret can never be an Accepted Finding.",
        "",
        "| Rule | File | Line | Commit |",
        "| :-- | :-- | :-- | :-- |",
    ]
    # Never the Secret or Match fields: the run log is readable by everyone with access.
    lines += [
        f"| {leak.get('RuleID', '?')} | {leak.get('File', '?')} | {leak.get('StartLine', '?')} "
        f"| {str(leak.get('Commit', ''))[:12]} |"
        for leak in leaks
    ]
    _emit(lines, args.summary)
    return FAIL


def run_canary_vulns(args) -> int:
    caught = {f.package for f in trivy_findings(_load_json(args.report))}
    missed = [name for name in args.package if name not in caught]
    if missed:
        print(f"canary FAIL: the scanner missed the planted vulnerable package(s): {', '.join(missed)}")
        return FAIL
    print(f"canary ok: the planted vulnerable packages were caught ({', '.join(args.package)})")
    return PASS


def run_canary_secrets(args) -> int:
    if _gitleaks(args.report):
        print("canary ok: the planted secret was caught")
        return PASS
    print("canary FAIL: the secret scanner missed the planted secret")
    return FAIL


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="wedding-scan-gate", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    vulns = sub.add_parser("vulns", help="fail on unaccepted high or critical findings")
    vulns.add_argument("reports", nargs="+", help="Trivy JSON reports")
    vulns.add_argument("--accepted", default=str(DEFAULT_ACCEPTED))
    vulns.add_argument("--today", help="YYYY-MM-DD (default: today, UTC)")
    vulns.add_argument("--scan", default="vulnerability scan", help="the check's name, for the summary")
    vulns.add_argument("--summary", help="append the Markdown result here (e.g. $GITHUB_STEP_SUMMARY)")
    vulns.set_defaults(run=run_vulns)

    check = sub.add_parser("check-accepted", help="check the Accepted Findings file alone")
    check.add_argument("--accepted", default=str(DEFAULT_ACCEPTED))
    check.add_argument("--today", help="YYYY-MM-DD (default: today, UTC)")
    check.set_defaults(run=run_check_accepted)

    secrets = sub.add_parser("secrets", help="fail on any secret (never accepted)")
    secrets.add_argument("report", help="gitleaks JSON report")
    secrets.add_argument("--summary")
    secrets.set_defaults(run=run_secrets)

    canary_vulns = sub.add_parser("canary-vulns", help="the planted vulnerable packages were caught")
    canary_vulns.add_argument("report")
    canary_vulns.add_argument("--package", action="append", required=True)
    canary_vulns.set_defaults(run=run_canary_vulns)

    canary_secrets = sub.add_parser("canary-secrets", help="the planted secret was caught")
    canary_secrets.add_argument("report")
    canary_secrets.set_defaults(run=run_canary_secrets)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (ScanInputError, KeyError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return INVALID


if __name__ == "__main__":
    raise SystemExit(main())
