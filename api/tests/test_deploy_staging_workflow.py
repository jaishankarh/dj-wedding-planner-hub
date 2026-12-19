"""Deploy to staging (.github/workflows/deploy-staging.yml) keeps its promises.

Spec 0.1, #105. Every push to main deploys to staging once CI has finished on that
commit: the workflow waits for CI (it runs on CI's completion instead of racing it),
gathers facts, asks for the Deploy Plan (main-to-staging) and runs it with the deploy
runner. The plan stops it when a required check failed and says which. Real staging runs
prove the rest; these tests pin what would otherwise drift quietly.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "deploy-staging.yml"  # the name infra/bootstrap/locals.tf trusts on main
HEAD_SHA = "${{ github.event.workflow_run.head_sha }}"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def deploy(workflow):
    return workflow["jobs"]["deploy"]


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


def test_it_runs_when_ci_has_finished_on_main_rather_than_racing_it(workflow):
    triggers = workflow.get(True, workflow.get("on"))  # YAML reads a bare `on` as True
    ci = yaml.safe_load((WORKFLOWS / "ci.yml").read_text())

    assert set(triggers) == {"workflow_run"}
    assert triggers["workflow_run"] == {"workflows": [ci["name"]], "types": ["completed"], "branches": ["main"]}


def test_only_ci_runs_for_pushes_to_this_repository_deploy(deploy):
    # `branches: [main]` also matches a pull request from a fork's branch named main.
    assert "github.event.workflow_run.event == 'push'" in deploy["if"]
    assert "github.event.workflow_run.head_repository.full_name == github.repository" in deploy["if"]


def test_every_checkout_is_the_commit_ci_ran_on(workflow):
    # github.sha is main's tip when the run starts, which may already be a newer commit.
    for job in workflow["jobs"].values():
        checkouts = [step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout")]
        assert checkouts
        assert all(step.get("with", {}).get("ref") == HEAD_SHA for step in checkouts)


def test_it_uses_the_staging_role_and_no_other():
    text = WORKFLOW.read_text()

    assert "vars.AWS_ROLE_DEPLOY_STAGING" in text
    for other in ("AWS_ROLE_DEPLOY_PRODUCTION", "AWS_ROLE_PLAN", "secrets."):
        assert other not in text


def test_the_job_that_assumes_the_role_lives_in_this_file(workflow, deploy):
    # The OIDC subject names this file (job_workflow_ref); a reusable workflow would change it.
    assert "uses" not in deploy
    assert workflow["permissions"] == {"contents": "read", "checks": "read", "id-token": "write"}
    assert any("configure-aws-credentials" in step.get("uses", "") for step in deploy["steps"])


def test_it_queues_behind_a_running_staging_deploy_and_is_never_cancelled(workflow):
    branch = yaml.safe_load((WORKFLOWS / "deploy-branch-staging.yml").read_text())

    assert workflow["concurrency"] == {"group": "deploy-staging", "cancel-in-progress": False}
    assert branch["concurrency"] == workflow["concurrency"]


def test_it_only_gathers_facts_and_calls_the_plan_and_the_runner(deploy):
    script = commands(deploy)

    for command in ("wedding-deploy-checks", "wedding-deploy-plan", "wedding-deploy-run"):
        assert command in script
    assert '"main-to-staging"' in script
    assert "check-runs" in script, "the check results of the deployed commit"
    assert "commits/main" in script, "the tip of main, so an older commit can't overwrite a newer one"
    assert "main_head" in script
    assert "GITHUB_STEP_SUMMARY" in script and "--summary" in script
    for word in ("tofu ", "docker ", "aws ", "npm ", "reset-and-seed", "migrate", "decision", "failed_checks"):
        assert word not in script, f"{word!r} in the workflow: put it in the plan or the runner"
    assert not re.search(r"\bif\b|\bcase\b|&&|\|\|", script), "no branching in the YAML's scripts"


def test_the_plan_is_in_the_summary_before_anything_is_deployed(deploy):
    # A stopped plan names the failed checks; the summary is written first so it shows them.
    names = [step.get("name", "") for step in deploy["steps"]]
    assert names.index("Deploy Plan") < names.index("Run the plan")
    assert "--summary" in deploy["steps"][names.index("Deploy Plan")]["run"]


def test_a_failed_command_in_a_pipe_fails_its_step(workflow, deploy):
    default = workflow.get("defaults", {}).get("run", {}).get("shell")
    piped = [step for step in deploy["steps"] if re.search(r"(?<!\|)\|(?!\|)", step.get("run", ""))]

    assert piped, "the runner's output is piped into tee"
    for step in piped:
        assert step.get("shell", default) == "bash", f"{step.get('name')!r} pipes without pipefail"


def test_a_cancelled_ci_run_or_an_account_not_yet_bootstrapped_deploys_nothing(deploy):
    # Rapid pushes cancel CI (ci.yml's concurrency); the newer push's run deploys instead.
    assert "github.event.workflow_run.conclusion != 'cancelled'" in deploy["if"]
    assert "vars.AWS_ROLE_DEPLOY_STAGING != ''" in deploy["if"]


def test_the_docs_are_published_only_after_the_plan_deployed_the_same_commit(workflow):
    # So a commit whose docs-build failed, or an older commit whose CI finished late,
    # never overwrites the staging docs.
    assert workflow["jobs"]["docs"]["needs"] == "deploy"


def test_it_keeps_publishing_the_docs(workflow):
    docs = workflow["jobs"]["docs"]

    assert docs["name"] == "publish-docs-staging"
    publish = [step for step in docs["steps"] if step.get("uses") == "./.github/actions/publish-docs"]
    assert publish and publish[0]["with"]["environment"] == "staging"
