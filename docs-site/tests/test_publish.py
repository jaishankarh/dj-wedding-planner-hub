"""Publishing the docs (Spec 0.4 #95, ADR-026/028), tested through the scripts' CLI.

Seams: `scripts/docs/publish.sh` against a stub `aws` that records its calls, the
hosted layout `scripts/dev/docs.sh assemble` writes, the TEST banner in a staging
build, and which workflows may publish to which environment.
"""
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
PUBLISH = REPO / "scripts" / "docs" / "publish.sh"
DOCS_SH = REPO / "scripts" / "dev" / "docs.sh"

STUB = r"""#!/usr/bin/env bash
# Stub aws: log every call, answer the few reads the publish script makes.
echo "$*" >> "$STUB_LOG"
case "$1 $2" in
  "ssm get-parameter")
    name=""; while [ $# -gt 0 ]; do [ "$1" = "--name" ] && name="$2"; shift; done
    case "$name" in
      */docs/bucket) echo wedding-test-docs-1 ;;
      */docs/distribution-id) echo EDIST1 ;;
      */docs/key-value-store-arn) echo arn:aws:cloudfront::1:key-value-store/kvs-1 ;;
      */docs-pass-key) echo current-secret-key-0123456789abcdef0123 ;;
      */docs-pass-previous-key)
        if [ -n "${STUB_PREVIOUS:-}" ]; then echo previous-secret-key-0123456789abcdef; else
          echo "An error occurred (ParameterNotFound)" >&2; exit 254; fi ;;
      *) echo "unexpected parameter $name" >&2; exit 1 ;;
    esac ;;
  "cloudfront-keyvaluestore describe-key-value-store") echo etag-0 ;;
  "cloudfront-keyvaluestore put-key"|"cloudfront-keyvaluestore delete-key") echo etag-n ;;
esac
exit 0
"""


@pytest.fixture
def run(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    aws = bin_dir / "aws"
    aws.write_text(STUB)
    aws.chmod(aws.stat().st_mode | stat.S_IXUSR)
    site = tmp_path / "hosted"
    (site / "manuals").mkdir(parents=True)
    (site / "index.html").write_text("full")
    (site / "manuals" / "index.html").write_text("staff")
    log = tmp_path / "calls.log"

    def go(environment, previous=False, directory=None):
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "STUB_LOG": str(log)}
        if previous:
            env["STUB_PREVIOUS"] = "1"
        result = subprocess.run(
            ["bash", str(PUBLISH), environment, str(directory or site)],
            capture_output=True, text=True, env=env,
        )
        calls = log.read_text().splitlines() if log.exists() else []
        return result, calls

    return go


def test_publishes_the_assembled_site_and_invalidates(run):
    result, calls = run("staging")
    assert result.returncode == 0, result.stderr
    sync = [c for c in calls if c.startswith("s3 sync")]
    assert len(sync) == 1 and "s3://wedding-test-docs-1" in sync[0] and "--delete" in sync[0]
    assert any(c.startswith("cloudfront create-invalidation") and "EDIST1" in c and "/*" in c for c in calls)
    # Keys are read from this environment's SSM path only.
    assert all("/wedding/production/" not in c for c in calls)
    assert any("/wedding/staging/docs-pass-key" in c and "--with-decryption" in c for c in calls)


def test_copies_the_current_key_and_removes_the_previous_one_outside_a_rotation(run):
    result, calls = run("staging")
    puts = [c for c in calls if c.startswith("cloudfront-keyvaluestore put-key")]
    assert len(puts) == 1 and "--key docs-pass-current" in puts[0]
    assert any(c.startswith("cloudfront-keyvaluestore delete-key") and "docs-pass-previous" in c for c in calls)


def test_during_a_rotation_both_keys_are_in_the_store(run):
    result, calls = run("staging", previous=True)
    puts = " ".join(c for c in calls if c.startswith("cloudfront-keyvaluestore put-key"))
    assert "docs-pass-current" in puts and "docs-pass-previous" in puts
    assert not any(c.startswith("cloudfront-keyvaluestore delete-key") for c in calls)


def test_never_prints_a_key(run):
    result, _ = run("production", previous=True)
    shown = [l for l in (result.stdout + result.stderr).splitlines() if not l.startswith("::add-mask::")]
    assert not any("secret-key" in l for l in shown)


def test_refuses_an_unknown_environment_or_an_empty_site(run, tmp_path):
    assert run("qa")[0].returncode == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    result, calls = run("staging", directory=empty)
    assert result.returncode == 2 and not any(c.startswith("s3 sync") for c in calls)


def test_site_without_a_manuals_folder_is_refused(run, tmp_path):
    only_full = tmp_path / "only-full"
    only_full.mkdir()
    (only_full / "index.html").write_text("x")
    result, calls = run("staging", directory=only_full)
    assert result.returncode == 2 and calls == []


def test_only_deploy_production_publishes_to_production():
    """No other workflow or action may name `production` for the publish step."""
    workflows = REPO / ".github"
    offenders = []
    for path in list(workflows.rglob("*.yml")):
        text = path.read_text()
        for line in text.splitlines():
            if "publish.sh" in line and "production" in line and path.name != "deploy-production.yml":
                offenders.append(path.name)
    assert not offenders
    production = (workflows / "workflows" / "deploy-production.yml").read_text()
    assert "workflow_dispatch" in production and "push:" not in production
    staging = (workflows / "workflows" / "deploy-staging.yml").read_text()
    assert re.search(r"branches:\s*\[main\]", staging)
    assert "production" not in re.sub(r"#.*", "", staging)


def test_assemble_hosts_manuals_under_manuals_and_the_rest_at_the_root(tmp_path):
    out = tmp_path / "hosted"
    result = subprocess.run(["bash", str(DOCS_SH), "assemble", str(out)], capture_output=True, text=True, cwd=REPO)
    assert result.returncode == 0, result.stderr
    assert (out / "manuals" / "admin" / "index.html").is_file()
    assert (out / "RUNBOOK" / "index.html").is_file()
    assert not (out / "admin" / "index.html").exists()
    assert not (out / "manuals" / "RUNBOOK").exists()


def test_a_staging_build_carries_the_test_banner_and_production_does_not(tmp_path):
    def build(banner):
        out = tmp_path / ("banner" if banner else "plain")
        env = {**os.environ}
        env.pop("DOCS_TEST_BANNER", None)
        if banner:
            env["DOCS_TEST_BANNER"] = "1"
        r = subprocess.run(["bash", str(DOCS_SH), "build"], capture_output=True, text=True, cwd=REPO, env={**env, "DOCS_OUT": str(out)})
        assert r.returncode == 0, r.stderr
        return (out / "staff" / "index.html").read_text()

    assert "TEST" in build(True) and "no real data" in build(True)
    assert "no real data" not in build(False)
