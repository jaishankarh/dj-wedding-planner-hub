"""Deploy to staging (.github/workflows/deploy-staging.yml) keeps its promises.

Spec 0.1, #105. Every push to `main` deploys to staging once CI has finished on that
commit: the workflow runs on CI's `workflow_run` event, deploys the commit CI tested and
lets the Deploy Plan (`main-to-staging`) stop it when a required check failed. Like the
branch deploy, the YAML only gathers facts, asks for the plan and runs it. Real staging
runs prove the rest; these tests pin what would otherwise drift quietly.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "deploy-staging.yml"  # the name infra/bootstrap/locals.tf trusts on main


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def deploy(workflow):
    return workflow["jobs"]["deploy"]


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


def test_it_runs_when_ci_finishes_on_main_and_never_races_it(workflow):
    triggers = workflow.get(True, workflow.get("on"))  # YAML reads a bare `on` as True
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())

    assert set(triggers) == {"workflow_run"}
    run = triggers["workflow_run"]
    assert run["workflows"] == [ci["name"]], "names the CI workflow exactly, or it never fires"
    assert run["types"] == ["completed"]
    assert run["branches"] == ["main"]


@pytest.mark.parametrize("job_name", ["deploy", "docs"])
def test_only_a_push_to_main_in_this_repository_gets_the_staging_role(workflow, job_name):
    # `branches: [main]` matches a fork's pull request from its own branch called main, and
    # workflow_run runs with this repository's permissions: the event and repository guard it.
    condition = workflow["jobs"][job_name]["if"]

    assert "github.event.workflow_run.event == 'push'" in condition
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in condition
    assert "vars.AWS_ROLE_DEPLOY_STAGING != ''" in condition, "skipped until the bootstrap set the role"


def test_a_run_cancelled_by_a_newer_push_deploys_nothing(workflow):
    # CI cancels a superseded run on main; the newer commit's CI deploys instead.
    for job in workflow["jobs"].values():
        assert "github.event.workflow_run.conclusion != 'cancelled'" in job["if"]


@pytest.mark.parametrize("job_name", ["deploy", "docs"])
def test_it_deploys_the_commit_ci_tested_not_the_tip_of_main(workflow, job_name):
    checkouts = [s for s in workflow["jobs"][job_name]["steps"] if s.get("uses", "").startswith("actions/checkout")]

    assert checkouts
    assert all(s.get("with", {}).get("ref") == "${{ github.event.workflow_run.head_sha }}" for s in checkouts)


def test_it_uses_the_staging_role_and_no_other():
    text = WORKFLOW.read_text()

    assert "vars.AWS_ROLE_DEPLOY_STAGING" in text
    for other in ("AWS_ROLE_DEPLOY_PRODUCTION", "AWS_ROLE_PLAN", "secrets."):
        assert other not in text


def test_the_jobs_that_assume_the_role_live_in_this_file(workflow, deploy):
    # The OIDC subject names this file (job_workflow_ref); a reusable workflow would change it.
    assert all("uses" not in job for job in workflow["jobs"].values())
    assert workflow["permissions"] == {"contents": "read", "checks": "read", "id-token": "write"}
    assert any("configure-aws-credentials" in step.get("uses", "") for step in deploy["steps"])


def test_it_shares_the_staging_queue_and_is_never_cancelled(workflow):
    branch = yaml.safe_load((WORKFLOWS / "deploy-branch-staging.yml").read_text())

    assert workflow["concurrency"] == {"group": "deploy-staging", "cancel-in-progress": False}
    assert branch["concurrency"] == workflow["concurrency"]


def test_it_only_gathers_facts_and_calls_the_plan_and_the_runner(deploy):
    script = commands(deploy)

    for command in ("wedding-deploy-checks", "wedding-deploy-plan", "wedding-deploy-run"):
        assert command in script
    assert '"main-to-staging"' in script
    assert "check-runs" in script, "the check results of the deployed commit"
    assert "GITHUB_STEP_SUMMARY" in script and "--summary" in script
    for word in ("tofu ", "docker ", "aws ", "npm ", "reset-and-seed", "migrate", "decision", "failed_checks"):
        assert word not in script, f"{word!r} in the workflow: put it in the plan or the runner"
    assert not re.search(r"\bif\b|\bcase\b|&&|\|\|", script), "no branching in the YAML's scripts"


def test_the_checks_are_in_the_summary_before_anything_is_deployed(deploy):
    # A red check stops the plan; the summary is written first so the run says which.
    names = [step.get("name", "") for step in deploy["steps"]]
    assert names.index("Deploy Plan") < names.index("Run the plan")
    assert "--summary" in deploy["steps"][names.index("Deploy Plan")]["run"]


def test_a_failed_command_in_a_pipe_fails_its_step(workflow, deploy):
    default = workflow.get("defaults", {}).get("run", {}).get("shell")
    piped = [step for step in deploy["steps"] if re.search(r"(?<!\|)\|(?!\|)", step.get("run", ""))]

    assert piped, "the runner's output is piped into tee"
    for step in piped:
        assert step.get("shell", default) == "bash", f"{step.get('name')!r} pipes without pipefail"


def test_it_keeps_publishing_the_docs(workflow):
    steps = workflow["jobs"]["docs"]["steps"]

    assert any(step.get("uses") == "./.github/actions/publish-docs" and step["with"]["environment"] == "staging" for step in steps)


# #108: the first fully green CI run on main closes open forced-deploy issues.


def test_a_green_ci_run_on_main_closes_open_forced_deploy_issues(workflow):
    job = workflow["jobs"]["close-forced-deploy-issues"]
    script = commands(job)

    assert job["permissions"] == {"contents": "read", "checks": "read", "issues": "write"}
    assert "github.event.workflow_run.event == 'push'" in job["if"]
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in job["if"]
    assert "AWS_ROLE" not in job["if"], "closing needs no AWS: it runs before the bootstrap too"
    assert "check-runs" in script and "wedding-deploy-checks" in script
    assert "wedding-deploy-forced close --checks" in script
    assert "github.event.workflow_run.html_url" in str(job), "the comment links the passing run"
    assert not any("configure-aws-credentials" in s.get("uses", "") for s in job["steps"])
    assert not re.search(r"\bif\b|\bcase\b|&&|\|\|", script)


def test_the_docs_publish_after_the_deploy_has_created_the_stack(workflow):
    """publish.sh reads /wedding/staging/docs/* that the stack writes: on the first deploy
    a docs job running alongside the deploy found no stack (ParameterNotFound)."""
    docs = workflow["jobs"]["docs"]
    assert docs.get("needs") == "deploy"
    # Still published whatever the deploy's result, as before, unless the run was cancelled.
    assert docs["if"].lstrip().startswith("${{ !cancelled()") or "!cancelled()" in docs["if"]
