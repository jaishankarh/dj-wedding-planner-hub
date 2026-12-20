"""Deploy branch to staging (.github/workflows/deploy-branch-staging.yml) keeps its promises.

Spec 0.1, #104. The workflow only gathers facts, asks for the Deploy Plan and runs it
through the deploy runner; every deploy rule lives in tested Python. Real staging runs
prove the workflow works; these tests pin what would otherwise drift quietly: the file
name and job the OIDC trust expects, the staging role only, the shared queue, and that
no deploy rule creeps into the YAML.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "deploy-branch-staging.yml"  # the name infra/bootstrap/locals.tf trusts


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def job(workflow):
    (only,) = workflow["jobs"].values()
    return only


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


def test_it_is_started_by_hand_with_a_ref_that_defaults_to_the_branch_it_runs_on(workflow):
    triggers = workflow.get(True, workflow.get("on"))  # YAML reads a bare `on` as True

    assert set(triggers) == {"workflow_dispatch"}
    ref = triggers["workflow_dispatch"]["inputs"]["ref"]
    assert ref.get("required") is False and ref.get("default") == ""


def test_it_deploys_the_requested_ref_or_else_the_run_s_own_commit(job):
    checkouts = [step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout")]

    refs = {step.get("with", {}).get("ref") for step in checkouts}
    assert "${{ inputs.ref || github.sha }}" in refs


def test_it_uses_the_staging_role_and_no_other():
    text = WORKFLOW.read_text()

    assert "vars.AWS_ROLE_DEPLOY_STAGING" in text
    for other in ("AWS_ROLE_DEPLOY_PRODUCTION", "AWS_ROLE_PLAN", "secrets."):
        assert other not in text


def test_the_job_that_assumes_the_role_lives_in_this_file(job, workflow):
    # The OIDC subject names this file (job_workflow_ref); a reusable workflow would change it.
    assert "uses" not in job
    assert workflow["permissions"] == {"contents": "read", "checks": "read", "id-token": "write"}
    assert any("configure-aws-credentials" in step.get("uses", "") for step in job["steps"])


def test_it_shares_the_staging_queue_and_is_never_cancelled(workflow):
    staging = yaml.safe_load((WORKFLOWS / "deploy-staging.yml").read_text())

    assert workflow["concurrency"] == {"group": "deploy-staging", "cancel-in-progress": False}
    assert staging["concurrency"] == workflow["concurrency"]


def test_it_only_gathers_facts_and_calls_the_plan_and_the_runner(job):
    script = commands(job)

    for command in ("wedding-deploy-checks", "wedding-deploy-plan", "wedding-deploy-run"):
        assert command in script
    assert '"branch-to-staging"' in script
    assert "check-runs" in script, "the check results of the deployed commit"
    assert "GITHUB_STEP_SUMMARY" in script and "--summary" in script
    # The rules and the work belong to the plan and the runner, not the YAML.
    for word in ("tofu ", "docker ", "aws ", "npm ", "reset-and-seed", "migrate", "decision", "failed_checks"):
        assert word not in script, f"{word!r} in the workflow: put it in the plan or the runner"
    assert not re.search(r"\bif\b|\bcase\b|&&|\|\|", script), "no branching in the YAML's scripts"


def test_the_checks_are_in_the_summary_before_anything_is_deployed(job):
    # Failed or missing checks don't stop a branch deploy (the plan decides that, tested in
    # test_deploy_plan.py); the summary is written first so a failed run still shows them.
    names = [step.get("name", "") for step in job["steps"]]
    assert names.index("Deploy Plan") < names.index("Run the plan")
    assert "--summary" in job["steps"][names.index("Deploy Plan")]["run"]


def test_a_failed_command_in_a_pipe_fails_its_step(workflow, job):
    # GitHub's default shell is `bash -e {0}` without pipefail: `wedding-deploy-run … | tee`
    # would show green after a failed step, a stopped plan or a failed smoke check. An
    # explicit `shell: bash` runs `bash --noprofile --norc -eo pipefail {0}`.
    default = workflow.get("defaults", {}).get("run", {}).get("shell") or job.get("defaults", {}).get("run", {}).get("shell")
    piped = [step for step in job["steps"] if re.search(r"(?<!\|)\|(?!\|)", step.get("run", ""))]

    assert piped, "the runner's output is piped into tee"
    for step in piped:
        shell = step.get("shell", default)
        assert shell == "bash" or "set -o pipefail" in step["run"], f"{step.get('name')!r} pipes without pipefail"


def test_every_workflow_file_is_valid_yaml():
    # GitHub refuses a workflow it can't parse, e.g. an unquoted `description: a (b: c)`.
    for path in WORKFLOWS.glob("*.yml"):
        assert isinstance(yaml.safe_load(path.read_text()), dict), path.name


def test_the_backup_image_is_built_from_the_branch():
    """Spec 0.3 #122: the runner builds ops/db-backup from the checked-out target, like the API."""
    workflow = yaml.safe_load((Path(__file__).resolve().parents[2] / ".github/workflows/deploy-branch-staging.yml").read_text())
    run = next(s for job in workflow["jobs"].values() for s in job["steps"] if s.get("name") == "Run the plan")
    assert "--backup-dir target/ops/db-backup" in run["run"]
