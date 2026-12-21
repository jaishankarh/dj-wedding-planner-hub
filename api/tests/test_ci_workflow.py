"""The CI workflow (.github/workflows/ci.yml) keeps the promises other code relies on.

The Deploy Plan reads CI job names as the required checks, so a renamed or missing
job would silently turn into a "missing" check. The workflow itself is proven by
real runs; these tests pin only what would otherwise break quietly.
"""

from pathlib import Path

import pytest
import yaml

from wedding_api.deploy_plan import REQUIRED_CHECKS

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"


@pytest.fixture(scope="module")
def ci():
    return yaml.safe_load(WORKFLOW.read_text())


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


# Jobs that are not required checks. The plan job posts `tofu plan` on pull requests
# (#66); a stack that can't be planned yet must not stop a production deploy, so it
# is not in REQUIRED_CHECKS (tofu-validate is).
# docs-build and api-image became required checks in #105.
NOT_A_CHECK = {"tofu-plan"}


def test_every_required_check_is_a_ci_job_and_nothing_else_is(ci):
    names = [job.get("name", key) for key, job in ci["jobs"].items() if key not in NOT_A_CHECK]

    assert sorted(names) == sorted(REQUIRED_CHECKS)


def test_ci_runs_only_for_pull_requests_and_pushes_to_main(ci):
    # Feature-branch pushes without a pull request must not use Actions minutes.
    triggers = ci.get(True, ci.get("on"))  # YAML reads a bare `on` as True

    assert triggers["pull_request"] == {"branches": ["main"]}
    assert triggers["push"] == {"branches": ["main"]}
    assert "workflow_dispatch" in triggers


def test_ci_can_only_read_the_repository_except_the_plan_job(ci):
    assert ci["permissions"] == {"contents": "read"}
    assert all("permissions" not in job for key, job in ci["jobs"].items() if key != "tofu-plan")


def test_the_plan_job_may_only_assume_the_plan_role_and_comment(ci):
    # The plan role trusts this workflow file on pull requests (infra/bootstrap/locals.tf),
    # so the job lives here; it is the only job that may ask for an AWS token or write.
    assert ci["jobs"]["tofu-plan"]["permissions"] == {
        "contents": "read",
        "id-token": "write",
        "pull-requests": "write",
    }


def test_the_plan_job_runs_only_for_pull_requests_from_this_repository(ci):
    condition = ci["jobs"]["tofu-plan"]["if"]

    assert "github.event_name == 'pull_request'" in condition
    assert "github.event.pull_request.head.repo.full_name == github.repository" in condition, "a fork gets no AWS token"


def test_the_plan_job_plans_both_roots_without_locking_or_applying(ci):
    job = ci["jobs"]["tofu-plan"]
    script = commands(job)

    assert "vars.AWS_ROLE_PLAN" in str(job)
    for root in ("staging", "production"):
        assert root in script, f"{root} is planned"
    assert "infra/" in script and "tofu" in script and "plan" in script
    assert "-lock=false" in script, "the plan role is read-only, so it must not take the state lock"
    assert "apply" not in script


def test_the_plan_job_keeps_one_updated_comment(ci):
    steps = "\n".join(str(step) for step in ci["jobs"]["tofu-plan"]["steps"])

    assert "<!-- tofu-plan -->" in steps, "a marker so the next run finds and updates the same comment"
    assert "updateComment" in steps and "createComment" in steps


def test_api_tests_use_a_postgres_16_service_container(ci):
    job = ci["jobs"]["api-tests"]

    assert job["services"]["postgres"]["image"].startswith("postgres:16")
    assert "TEST_DATABASE_URL" in str(job)
    assert any(step.get("working-directory") == "ops/db-backup" for step in job["steps"]), "the backup tests run in CI"


def test_migration_checks_run_the_migration_tests_on_postgres_16(ci):
    job = ci["jobs"]["migration-checks"]

    assert job["services"]["postgres"]["image"].startswith("postgres:16")
    assert "test_migrations.py" in commands(job)


def test_web_and_e2e_jobs_run_the_web_checks(ci):
    web, e2e = commands(ci["jobs"]["web-tests"]), commands(ci["jobs"]["e2e-tests"])

    for step in ("npm run typecheck", "npm run lint", "npm test"):
        assert step in web
    assert "npm run e2e" in e2e
    assert "scripts/dev/setup.sh" in e2e or "playwright install" in e2e


def test_tofu_validate_installs_opentofu_and_requires_it(ci):
    job = ci["jobs"]["tofu-validate"]

    assert any("setup-opentofu" in step.get("uses", "") for step in job["steps"])
    assert "infra/check.sh" in commands(job)
    assert "CI" in str(job), "CI=1 makes infra/check.sh fail when tofu is missing"


def test_every_job_runs_on_a_pinned_runner_image(ci):
    # `ubuntu-latest` moved to a release without postgresql-16 and with a newer
    # pg_dump than our PostgreSQL 16 server accepts; pin it, change it on purpose.
    assert {job["runs-on"] for job in ci["jobs"].values()} == {"ubuntu-24.04"}


def test_ci_runs_the_docs_edge_function_tests(ci):
    assert "node --test docs-site/edge/edge.test.mjs" in commands(ci["jobs"]["docs-build"])


def test_the_api_image_job_builds_and_checks_the_image_against_postgres_16(ci):
    job = ci["jobs"]["api-image"]

    assert job["services"]["postgres"]["image"].startswith("postgres:16")
    assert "api/image-check.sh" in commands(job)
    assert "IMAGE_CHECK_DATABASE_URL" in str(job)


def test_release_compat_finds_productions_release_and_runs_its_smoke_on_this_commits_schema(ci):
    # #110: the Release in production must keep working once this commit's migrations run.
    job = ci["jobs"]["release-compat"]

    assert job["services"]["postgres"]["image"].startswith("postgres:16")
    assert "vars.PRODUCTION_BASE_URL" in str(job), "production's address is a repository variable: CI has no AWS role"
    assert "wedding-release-compat find" in commands(job)
    assert "scripts/dev/release-compat.sh" in commands(job)
    checkouts = [step for step in job["steps"] if "actions/checkout" in step.get("uses", "")]
    assert any("steps.find.outputs.release" in str(step.get("with", {})) for step in checkouts), (
        "the Release's own code is checked out to run its smoke"
    )
