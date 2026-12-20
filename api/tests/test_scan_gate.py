"""The scan gate (wedding-scan-gate): what makes dependency-scan, image-scan and
secret-scan pass or fail (Spec 0.2, #154).

The scanners (Trivy, gitleaks) only report; the rules are here: high or critical
findings fail unless an Accepted Finding covers them, the Accepted Findings file is
checked on every run (an expired or malformed entry fails the scan), secrets can never
be accepted, and the canaries prove the scanners still catch the planted fixtures.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from wedding_api.scan_gate import main

TODAY = date(2026, 12, 20)
REPO = Path(__file__).resolve().parents[2]


def trivy_report(*findings, target="web/package-lock.json"):
    """A Trivy JSON report with (id, package, severity) findings in one target."""
    return {
        "SchemaVersion": 2,
        "Results": [
            {
                "Target": target,
                "Type": "npm",
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": vuln_id,
                        "PkgName": package,
                        "InstalledVersion": "1.0.0",
                        "FixedVersion": "1.0.1",
                        "Severity": severity,
                        "Title": "a title",
                    }
                    for vuln_id, package, severity in findings
                ],
            }
        ],
    }


def entry(**overrides):
    base = {
        "id": "CVE-2026-0001",
        "package": "left-pad",
        "reason": "No fix released yet; the function is never called with user input.",
        "accepted_by": "jaishankarh",
        "expires": "2027-01-10",
    }
    base.update(overrides)
    return {key: value for key, value in base.items() if value is not None}


@pytest.fixture
def files(tmp_path):
    def write(report=None, accepted=None, accepted_text=None):
        report_path = tmp_path / "report.json"
        report_path.write_text(json.dumps(report or trivy_report()))
        accepted_path = tmp_path / "accepted-findings.yaml"
        if accepted_text is None:
            accepted_text = json.dumps({"findings": accepted or []})  # JSON is YAML
        accepted_path.write_text(accepted_text)
        return str(report_path), str(accepted_path)

    return write


def vulns(report_path, accepted_path, *extra):
    return main(["vulns", report_path, "--accepted", accepted_path, "--today", TODAY.isoformat(), *extra])


def test_a_report_without_high_or_critical_findings_passes(files, capsys):
    report, accepted = files(trivy_report(("CVE-2026-0002", "lodash", "MEDIUM")))

    assert vulns(report, accepted) == 0
    assert "No high or critical finding" in capsys.readouterr().out


@pytest.mark.parametrize("severity", ["HIGH", "CRITICAL"])
def test_a_high_or_critical_finding_fails_and_is_named(files, capsys, severity):
    report, accepted = files(trivy_report(("CVE-2026-0001", "lodash", severity)))

    assert vulns(report, accepted) == 1
    out = capsys.readouterr().out
    assert "CVE-2026-0001" in out and "lodash" in out and severity in out


def test_a_report_with_no_results_passes(files):
    report, accepted = files({"SchemaVersion": 2})

    assert vulns(report, accepted) == 0


def test_an_accepted_finding_no_longer_fails(files, capsys):
    report, accepted = files(trivy_report(("CVE-2026-0001", "left-pad", "HIGH")), [entry()])

    assert vulns(report, accepted) == 0
    out = capsys.readouterr().out
    assert "Accepted" in out and "2027-01-10" in out


def test_an_accepted_finding_covers_only_its_own_package(files):
    report, accepted = files(trivy_report(("CVE-2026-0001", "lodash", "HIGH")), [entry(package="left-pad")])

    assert vulns(report, accepted) == 1


def test_findings_from_several_reports_are_gathered(files, tmp_path):
    report, accepted = files(trivy_report(("CVE-2026-0001", "left-pad", "HIGH")), [entry()])
    second = tmp_path / "second.json"
    second.write_text(json.dumps(trivy_report(("CVE-2026-0003", "zlib1g", "CRITICAL"), target="wedding-api")))

    assert main(["vulns", report, str(second), "--accepted", accepted, "--today", TODAY.isoformat()]) == 1


def test_an_expired_entry_suppresses_nothing_and_fails_the_scan(files, capsys):
    report, accepted = files(
        trivy_report(("CVE-2026-0001", "left-pad", "HIGH")), [entry(expires="2026-12-19")]
    )

    assert vulns(report, accepted) == 1
    out = capsys.readouterr().out
    assert "expired on 2026-12-19" in out
    assert "| CVE-2026-0001 | left-pad |" in out, "the finding it covered blocks again"


def test_an_expired_entry_fails_even_when_its_finding_is_gone(files, capsys):
    report, accepted = files(trivy_report(), [entry(expires="2026-12-01")])

    assert vulns(report, accepted) == 1
    assert "expired" in capsys.readouterr().out


def test_an_entry_expiring_today_still_suppresses(files):
    report, accepted = files(trivy_report(("CVE-2026-0001", "left-pad", "HIGH")), [entry(expires="2026-12-20")])

    assert vulns(report, accepted) == 0


def test_an_entry_expiring_exactly_30_days_ahead_is_allowed(files):
    report, accepted = files(trivy_report(), [entry(expires="2027-01-19")])

    assert vulns(report, accepted) == 0


def test_an_entry_expiring_more_than_30_days_ahead_is_malformed(files, capsys):
    report, accepted = files(trivy_report(), [entry(expires="2027-01-20")])

    assert vulns(report, accepted) == 1
    assert "more than 30 days ahead" in capsys.readouterr().out


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"reason": None}, "reason"),
        ({"reason": "  "}, "reason"),
        ({"accepted_by": None}, "accepted_by"),
        ({"package": None}, "package"),
        ({"id": None}, "id"),
        ({"expires": None}, "expires"),
        ({"expires": "next month"}, "expires"),
        ({"note": "extra"}, "unknown field"),
    ],
)
def test_a_malformed_entry_fails_the_scan(files, capsys, overrides, message):
    report, accepted = files(trivy_report(), [entry(**overrides)])

    assert vulns(report, accepted) == 1
    assert message in capsys.readouterr().out


def test_a_duplicate_entry_is_malformed(files, capsys):
    report, accepted = files(trivy_report(), [entry(), entry()])

    assert vulns(report, accepted) == 1
    assert "duplicate" in capsys.readouterr().out


@pytest.mark.parametrize(
    "text",
    ["findings: [", "- just a list", "findings: {}", "other: []"],
)
def test_a_file_that_is_not_a_findings_list_fails(files, capsys, text):
    report, accepted = files(trivy_report(), accepted_text=text)

    assert vulns(report, accepted) == 1
    assert "accepted-findings" in capsys.readouterr().out


def test_an_empty_findings_list_is_fine(files):
    report, accepted = files(trivy_report(), accepted_text="findings: []\n")

    assert vulns(report, accepted) == 0


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": "generic-api-key"},  # a gitleaks rule
        {"id": "3f1c2a9:config/app.env:generic-api-key:2"},  # a gitleaks fingerprint
        {"kind": "secret"},
    ],
)
def test_a_secret_can_never_be_accepted(files, capsys, overrides):
    report, accepted = files(trivy_report(), [entry(**overrides)])

    assert vulns(report, accepted) == 1
    assert "a secret is rotated, never accepted" in capsys.readouterr().out


def test_check_accepted_validates_the_file_alone(files):
    _, good = files(accepted=[entry()])
    assert main(["check-accepted", "--accepted", good, "--today", TODAY.isoformat()]) == 0

    _, expired = files(accepted=[entry(expires="2026-11-30")])
    assert main(["check-accepted", "--accepted", expired, "--today", TODAY.isoformat()]) == 1


def test_the_result_is_appended_to_the_run_summary(files, tmp_path):
    report, accepted = files(trivy_report(("CVE-2026-0001", "lodash", "HIGH")))
    summary = tmp_path / "summary.md"
    summary.write_text("before\n")

    vulns(report, accepted, "--summary", str(summary), "--scan", "dependency-scan")

    text = summary.read_text()
    assert text.startswith("before\n")
    assert "dependency-scan" in text and "CVE-2026-0001" in text


def test_a_report_that_is_not_trivy_json_is_an_input_error(files, tmp_path, capsys):
    _, accepted = files()
    bad = tmp_path / "bad.json"
    bad.write_text("not json")

    assert main(["vulns", str(bad), "--accepted", accepted, "--today", TODAY.isoformat()]) == 2
    assert "error" in capsys.readouterr().err


# Secrets: any finding fails; there is no accepted list for them.


def gitleaks_report(tmp_path, findings):
    path = tmp_path / "gitleaks.json"
    path.write_text(json.dumps(findings))
    return str(path)


def leak(**overrides):
    base = {
        "RuleID": "generic-api-key",
        "File": "config/app.env",
        "StartLine": 2,
        "Commit": "3f1c2a9d4e5b6c7d8e9f0a1b2c3d4e5f6a7b8c9d",
        "Secret": "REDACTED",
        "Match": "API_KEY=REDACTED",
    }
    base.update(overrides)
    return base


def test_no_secret_passes(tmp_path):
    assert main(["secrets", gitleaks_report(tmp_path, [])]) == 0


def test_any_secret_fails_and_names_where_but_never_what(tmp_path, capsys):
    report = gitleaks_report(tmp_path, [leak(Secret="aaaabbbbccccdddd", Match="KEY=aaaabbbbccccdddd")])

    assert main(["secrets", report]) == 1
    out = capsys.readouterr().out
    assert "generic-api-key" in out and "config/app.env" in out and "3f1c2a9" in out
    assert "aaaabbbbccccdddd" not in out
    assert "rotate" in out.lower()


def test_an_accepted_findings_file_cannot_let_a_secret_through(tmp_path, files):
    _, accepted = files(accepted=[entry(id="CVE-2026-0001")])
    report = gitleaks_report(tmp_path, [leak()])

    with pytest.raises(SystemExit):  # `secrets` takes no accepted list at all
        main(["secrets", report, "--accepted", accepted])


# Canaries: the planted fixtures are still caught by the pinned scanners.


def test_the_vulnerability_canary_passes_when_every_planted_package_is_caught(files, capsys):
    report, _ = files(
        trivy_report(("CVE-2020-8203", "lodash", "HIGH"), ("CVE-2020-14343", "pyyaml", "CRITICAL"))
    )

    assert main(["canary-vulns", report, "--package", "lodash", "--package", "pyyaml"]) == 0


def test_the_vulnerability_canary_fails_when_a_planted_package_is_missed(files, capsys):
    report, _ = files(trivy_report(("CVE-2020-8203", "lodash", "HIGH"), ("CVE-2020-9999", "pyyaml", "MEDIUM")))

    assert main(["canary-vulns", report, "--package", "lodash", "--package", "pyyaml"]) == 1
    assert "pyyaml" in capsys.readouterr().out


def test_the_secret_canary_passes_only_when_the_planted_secret_is_found(tmp_path):
    assert main(["canary-secrets", gitleaks_report(tmp_path, [leak(File="planted.env")])]) == 0
    assert main(["canary-secrets", gitleaks_report(tmp_path, [])]) == 1
