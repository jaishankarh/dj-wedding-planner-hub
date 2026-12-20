"""Deploy production (.github/workflows/deploy-production.yml) keeps its promises.

Spec 0.1, #107; ADR-017, ADR-020. Started by hand (or on the builder's command to an
agent), it gathers facts, asks for the Deploy Plan (`production`) and runs it with the
deploy runner, then comments on the Production deploy log. Every rule is in tested
Python; these offline tests pin the file name and jobs the OIDC trust expects, the
production role only where it is needed, that code not on main never runs where that
role can be had, the queue, the log on every run, and that no rule creeps into the YAML.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
WORKFLOW = WORKFLOWS / "deploy-production.yml"  # the name infra/bootstrap/locals.tf trusts on main
ROLE = "vars.AWS_ROLE_DEPLOY_PRODUCTION"


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def jobs(workflow):
    return workflow["jobs"]


def commands(job):
    return "\n".join(step.get("run", "") for step in job["steps"])


def assumes_role(job):
    return any("configure-aws-credentials" in s.get("uses", "") or s.get("uses") == "./.github/actions/publish-docs" for s in job["steps"])


def test_it_is_started_by_hand_with_commit_requested_by_and_reason(workflow):
    triggers = workflow.get(True, workflow.get("on"))  # YAML reads a bare `on` as True

    assert set(triggers) == {"workflow_dispatch"}
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert set(inputs) == {"commit", "requested_by", "reason", "force"}
    assert inputs["commit"].get("default") == ""
    assert inputs["force"]["type"] == "boolean" and inputs["force"]["default"] is False, "never forced unless asked (#108)"


def test_production_runs_never_overlap_and_are_never_cancelled(workflow):
    assert workflow["concurrency"] == {"group": "deploy-production", "cancel-in-progress": False}


def test_it_uses_the_production_role_and_no_other():
    text = WORKFLOW.read_text()

    assert ROLE in text
    for other in ("AWS_ROLE_DEPLOY_STAGING", "AWS_ROLE_PLAN", "secrets."):
        assert other not in text


def test_the_jobs_that_assume_the_role_live_in_this_file(jobs):
    # The OIDC subject names this file on main (job_workflow_ref); a reusable workflow would change it.
    assert all("uses" not in job for job in jobs.values())


def test_only_the_jobs_that_need_aws_can_ask_for_a_token(workflow, jobs):
    assert workflow["permissions"] == {"contents": "read"}
    for name, job in jobs.items():
        token = job.get("permissions", {}).get("id-token")
        assert (token == "write") == assumes_role(job), name


def test_the_facts_about_the_target_are_gathered_where_no_role_can_be_had(jobs):
    # The target's migrations are Python: if the commit isn't on main, they must not run
    # where the production role could be assumed. The plan then refuses it.
    facts = jobs["facts"]
    script = commands(facts)

    assert facts["permissions"] == {"contents": "read", "checks": "read"}
    assert "compare/main..." in script and "wedding-deploy-production-facts on-main" in script
    assert "check-runs" in script and "wedding-deploy-checks" in script
    assert "wedding-deploy-facts --chain" in script and "target/api" in script
    assert "GITHUB_REF" in script, "the plan checks the run is from main"
    assert "CHANGE_FREEZE_FROM" in str(facts)


def test_the_deploy_job_runs_only_main_tooling_until_the_plan_says_go(jobs):
    steps = jobs["deploy"]["steps"]
    names = [s.get("name", "") for s in steps]
    before_run = "\n".join(s.get("run", "") for s in steps[: names.index("Run the plan")])

    assert "wedding-deploy-production-facts live" in before_run
    assert "target/" not in before_run, "the target is only built by the runner, after a go"
    assert "target/" in steps[names.index("Run the plan")]["run"]


def test_it_deploys_through_the_plan_and_the_runner_with_no_rules_in_the_yaml(jobs):
    script = "\n".join(commands(job) for job in jobs.values())

    for command in ("wedding-deploy-plan", "wedding-deploy-run", "wedding-deploy-log"):
        assert command in script
    assert '"production"' in script
    assert "force: $force" in script and "--argjson force" in script, "the input goes to the plan as a boolean"
    for word in ("tofu ", "docker ", "aws ", "npm ", "migrate", "decision", "failed_checks", "refs/heads/main"):
        assert word not in script, f"{word!r} in the workflow: put it in the plan, the facts or the runner"
    assert not re.search(r"\bif\b|\bcase\b|&&|\|\|", script), "no branching in the YAML's scripts"


def test_production_builds_its_own_image_and_web_bundle(jobs):
    # Nothing a staging run built: the runner builds into the production registry,
    # tagged with the commit, unless the plan reuses production's own image.
    run = next(s for s in jobs["deploy"]["steps"] if s.get("name") == "Run the plan")
    assert "--web-dir target/web --api-dir target/api --infra-dir target/infra" in run["run"]
    assert "staging" not in commands(jobs["deploy"])


def test_the_plan_is_in_the_summary_before_anything_is_deployed(jobs):
    names = [s.get("name", "") for s in jobs["deploy"]["steps"]]
    assert names.index("Deploy Plan") < names.index("Run the plan")
    assert "--summary" in jobs["deploy"]["steps"][names.index("Deploy Plan")]["run"]


def test_every_run_comments_on_the_deploy_log_mentioning_the_tech_deputies(jobs):
    log = jobs["log"]
    text = str(log)

    assert log["if"] == "always()", "go, stop or failed, every run is logged"
    assert set(log["needs"]) == {"facts", "deploy"}
    assert log["permissions"] == {"contents": "read", "issues": "write"}
    for var in ("vars.DEPLOY_LOG_ISSUE", "vars.TECH_DEPUTIES", "inputs.requested_by", "inputs.reason"):
        assert var in text
    assert "needs.deploy.outputs.plan" in text and "needs.deploy.result" in text and "needs.facts.result" in text
    assert "/comments" in commands(log)


def test_a_missing_deploy_log_issue_fails_loudly(jobs):
    assert "${DEPLOY_LOG_ISSUE:?" in commands(jobs["log"])


def test_the_docs_publish_only_after_a_deploy_went_out(jobs):
    docs = jobs["docs"]

    assert "deploy" in docs["needs"]
    assert "if" not in docs
    step = next(s for s in docs["steps"] if s.get("uses") == "./.github/actions/publish-docs")
    assert step["with"] == {"environment": "production", "role": "${{ vars.AWS_ROLE_DEPLOY_PRODUCTION }}"}


def test_a_failed_command_in_a_pipe_fails_its_step(workflow, jobs):
    default = workflow.get("defaults", {}).get("run", {}).get("shell")
    piped = [s for job in jobs.values() for s in job["steps"] if re.search(r"(?<!\|)\|(?!\|)", s.get("run", ""))]

    assert piped
    for step in piped:
        assert step.get("shell", default) == "bash", f"{step.get('name')!r} pipes without pipefail"


@pytest.mark.parametrize("name", ["deploy-production.yml", "deploy-staging.yml", "deploy-branch-staging.yml"])
def test_the_runner_summary_never_fails_when_the_runner_never_ran(name):
    # The summary step runs always(); if the plan stopped before "Run the plan", run.txt was
    # never written and `cat` failed the step, hiding the real failure. It is created first.
    workflow = yaml.safe_load((WORKFLOWS / name).read_text())
    steps = workflow["jobs"]["deploy"]["steps"]
    names = [s.get("name", "") for s in steps]
    # The first step, so nothing that can fail comes before it.
    assert names[0] == "Start the runner log"
    assert ': > "$RUNNER_TEMP/run.txt"' in steps[0]["run"]
    assert names.index("Run the plan") < names.index("Add the run to the summary")


def test_the_force_input_reaches_the_plan_and_nothing_else_decides_on_it(jobs):
    step = next(s for s in jobs["deploy"]["steps"] if s.get("name") == "Gather facts (the live production stack)")

    assert step["env"]["FORCE"] == "${{ inputs.force }}"
    assert "inputs.force" not in str({k: v for k, v in jobs.items() if k != "deploy"})


def test_the_log_job_opens_the_forced_deploy_issue_from_the_plan(jobs):
    script = commands(jobs["log"])

    assert "wedding-deploy-forced open --plan" in script
    assert "TZ=Asia/Kolkata" in script, "the issue's date is the date in India"
    assert "--tech-deputies" in script.split("wedding-deploy-forced open")[1]


def test_the_forced_deploy_issue_opens_even_when_the_log_comment_failed(jobs):
    step = next(s for s in jobs["log"]["steps"] if s.get("name") == "Open the forced-deploy issue")

    assert step["if"] == "${{ !cancelled() }}"


# #109: rolling back is running this workflow with an earlier commit; a failed step after
# the API switched gets a roll back suggestion in the log, decided in deploy_log.py.


def test_a_tech_deputy_can_run_it_with_only_the_commit_input(workflow):
    inputs = workflow.get(True, workflow.get("on"))["workflow_dispatch"]["inputs"]

    assert all(spec.get("required") is not True for spec in inputs.values())
    assert "roll back" in inputs["commit"]["description"]


def test_the_runners_failed_step_reaches_the_deploy_log(jobs):
    deploy, log = jobs["deploy"], jobs["log"]
    steps = deploy["steps"]
    run = next(s for s in steps if s.get("name") == "Run the plan")

    assert ': > "$RUNNER_TEMP/failed-step.txt"' in steps[0]["run"], "exists even when the runner never ran"
    assert '--failed-step-file "$RUNNER_TEMP/failed-step.txt"' in run["run"]
    summary = next(s for s in steps if s.get("name") == "Add the run to the summary")
    assert summary["if"] == "always()" and "failed_step=" in summary["run"]
    assert deploy["outputs"]["failed_step"] == f"${{{{ steps.{summary['id']}.outputs.failed_step }}}}"
    comment = next(s for s in log["steps"] if s.get("name") == "Comment on the Production deploy log")
    assert comment["env"]["FAILED_STEP"] == "${{ needs.deploy.outputs.failed_step }}"
    assert '--failed-step "$FAILED_STEP"' in comment["run"]
    assert "smoke" not in commands(log), "which steps get a suggestion is decided in deploy_log.py"


def test_the_backup_image_is_built_from_the_target_and_its_key_reaches_the_deploy_log(jobs):
    """Spec 0.3 #122: the runner builds ops/db-backup of the target commit, and the key of the
    backup taken before migrating is named in the Production deploy log."""
    deploy, log = jobs["deploy"], jobs["log"]
    steps = deploy["steps"]
    run = next(s for s in steps if s.get("name") == "Run the plan")

    assert "--backup-dir target/ops/db-backup" in run["run"]
    assert ': > "$RUNNER_TEMP/backup-key.txt"' in steps[0]["run"], "exists even when the runner never ran"
    assert '--backup-key-file "$RUNNER_TEMP/backup-key.txt"' in run["run"]
    summary = next(s for s in steps if s.get("name") == "Add the run to the summary")
    assert "backup_key=" in summary["run"]
    assert deploy["outputs"]["backup_key"] == f"${{{{ steps.{summary['id']}.outputs.backup_key }}}}"
    comment = next(s for s in log["steps"] if s.get("name") == "Comment on the Production deploy log")
    assert comment["env"]["BACKUP_KEY"] == "${{ needs.deploy.outputs.backup_key }}"
    assert '--backup-key "$BACKUP_KEY"' in comment["run"]
