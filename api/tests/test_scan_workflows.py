"""The scan checks (Spec 0.2, #154) keep the promises the Deploy Plan relies on.

dependency-scan, image-scan and secret-scan run in ci.yml on every pull request and push,
and again daily on main from scans-daily.yml (schedule only) under the same names (so a vulnerability
published after a commit was tested fails that commit's check). Their pass or fail rules
are in wedding_api.scan_gate (test_scan_gate.py); the scanners themselves are proven by
real runs and by the canaries in scripts/dev/scan.sh. These tests pin what would
otherwise break quietly: names, triggers, pinned versions, full history, and that nothing
can quietly let a secret through.
"""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

from wedding_api.deploy_plan import REQUIRED_CHECKS

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
SCAN_SH = REPO / "scripts" / "dev" / "scan.sh"
SCANS = {"dependency-scan": "dependency", "image-scan": "image", "secret-scan": "secret"}


def load(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())


def triggers(workflow):
    return workflow.get(True, workflow.get("on"))  # YAML reads a bare `on` as True


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


@pytest.fixture(scope="module")
def ci():
    return load("ci.yml")


@pytest.fixture(scope="module")
def daily():
    return load("scans-daily.yml")


@pytest.mark.parametrize("name, kind", SCANS.items())
def test_each_scan_is_a_required_ci_job_running_its_scan(ci, name, kind):
    assert name in REQUIRED_CHECKS
    job = ci["jobs"][name]
    assert job["name"] == name
    assert f"scripts/dev/scan.sh {kind}" in commands(job)


def test_the_secret_scan_checks_out_the_full_history(ci, daily):
    for workflow in (ci, daily):
        checkout = next(s for s in workflow["jobs"]["secret-scan"]["steps"] if "actions/checkout" in s.get("uses", ""))
        assert checkout.get("with", {}).get("fetch-depth") == 0


def test_the_scans_also_run_daily_on_main_under_the_same_names(ci, daily):
    on = triggers(daily)
    assert re.fullmatch(r"\d+ \d+ \* \* \*", on["schedule"][0]["cron"]), "once a day"
    assert set(on) == {"schedule"}, "scheduled runs use main; a run started on a branch would mark that commit"
    assert daily["permissions"] == {"contents": "read"}
    # Same job names and the same steps, so the daily result is the check the Deploy Plan reads.
    assert set(daily["jobs"]) == set(SCANS)
    for name in SCANS:
        assert daily["jobs"][name] == ci["jobs"][name], f"{name} differs between ci.yml and scans-daily.yml"


def test_the_scanners_are_pinned_and_built_with_verified_checksums():
    text = SCAN_SH.read_text()

    assert re.search(r"^TRIVY_VERSION=v\d+\.\d+\.\d+$", text, re.M)
    assert re.search(r"^GITLEAKS_VERSION=v\d+\.\d+\.\d+$", text, re.M)
    assert "@latest" not in text
    assert 'go install' in text and "GOFLAGS=-modcacherw" in text
    assert "GONOSUMDB" not in text and "GOSUMDB=off" not in text and "GOINSECURE" not in text


def test_the_scan_jobs_cache_the_scanners_by_the_scripts_pins(ci):
    for name in SCANS:
        caches = [s for s in ci["jobs"][name]["steps"] if "actions/cache" in s.get("uses", "")]
        assert caches and "hashFiles('scripts/dev/scan.sh')" in caches[0]["with"]["key"]


def test_scans_fail_on_high_and_critical_findings():
    text = SCAN_SH.read_text()

    assert text.count("--severity HIGH,CRITICAL") == 3, "the canary, the dependency scan and the image scan"
    assert "--include-dev-deps" in text


def test_fixtures_are_caught_by_a_canary_and_left_out_of_the_real_scan():
    text = SCAN_SH.read_text()
    gitleaks = tomllib.loads((REPO / ".gitleaks.toml").read_text())

    assert "canary-vulns" in text and "canary-secrets" in text
    assert '--skip-dirs "$FIXTURES"' in text and 'FIXTURES="security/fixtures"' in text
    assert gitleaks["extend"] == {"useDefault": True}
    assert [a["paths"] for a in gitleaks["allowlists"]] == [["^security/fixtures/"]], (
        "the only allowlisted path is the planted canary; a real secret is never allowlisted"
    )
    fixtures = sorted(p.relative_to(REPO / "security" / "fixtures").as_posix() for p in (REPO / "security" / "fixtures").rglob("*") if p.is_file())
    assert all(name.endswith(".fixture") or name == "README.md" for name in fixtures), (
        "fixtures get their real file names only in a temporary copy, so nothing else reads them as lock files"
    )


def test_nothing_can_quietly_accept_a_secret():
    text = SCAN_SH.read_text()

    assert not (REPO / ".gitleaksignore").exists()
    assert text.count("--ignore-gitleaks-allow") == 2, "a gitleaks:allow comment never hides a secret"
    assert ".gitleaksignore is not allowed" in text
    assert '--log-opts="--full-history HEAD"' in text, "the checked commit's own history, not every branch's"
    assert "--accepted" not in text.split("gate secrets", 1)[1].splitlines()[0]


def test_every_node_and_python_package_has_a_lock_file_to_scan():
    ignored = {"node_modules", ".venv", ".dev", "fixtures"}

    def files(pattern):
        return [p for p in REPO.rglob(pattern) if not ignored & set(p.relative_to(REPO).parts)]

    for package in files("package.json"):
        assert (package.parent / "package-lock.json").exists(), f"{package}: Node dependencies need a lock file to be scanned"
    for project in files("pyproject.toml"):
        assert (project.parent / "uv.lock").exists(), f"{project}: Python dependencies need a lock file to be scanned"


def test_the_image_scan_covers_every_image_ci_and_the_deploy_runner_build(ci):
    # Today CI builds only the API image (api-image, and build-image in the deploy runner).
    built = set()
    for path in [*WORKFLOWS.glob("*.yml"), REPO / "api" / "image-check.sh"]:
        built |= set(re.findall(r"docker build[^\n]*?\s(\S+)\s*$", path.read_text(), re.M))
    images = re.search(r"^IMAGES=\((.*)\)$", SCAN_SH.read_text(), re.M).group(1).split()

    assert "api=api" in images
    assert built <= {'"$api_dir"'}, f"a new image is built in CI: add it to IMAGES in scan.sh ({built})"
