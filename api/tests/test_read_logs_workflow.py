"""Read logs (.github/workflows/read-logs.yml) keeps its promises (ticket #159).

The workflow only signs in with the chosen Environment's read-only logs role and runs
`wedding-read-logs`; every rule (window, presets, cap, redaction) is tested Python in
test_read_logs.py. These tests pin what the IAM trust and the run log depend on: the
file name, the inputs, the logs roles and no other, and the clear message when the role
doesn't exist yet.
"""

import re
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "read-logs.yml"  # trusted by infra/bootstrap


@pytest.fixture(scope="module")
def workflow():
    return yaml.safe_load(WORKFLOW.read_text())


@pytest.fixture(scope="module")
def job(workflow):
    (only,) = workflow["jobs"].values()
    return only


def step_named(job, name):
    (found,) = [step for step in job["steps"] if step.get("name") == name]
    return found


def test_it_is_started_by_hand_with_environment_window_filters_and_preset(workflow):
    triggers = workflow.get(True, workflow.get("on"))
    assert set(triggers) == {"workflow_dispatch"}
    inputs = triggers["workflow_dispatch"]["inputs"]

    assert inputs["environment"]["type"] == "choice"
    assert inputs["environment"]["options"] == ["staging", "production"]
    assert inputs["preset"]["options"] == ["errors", "request", "function-start", "job"]
    assert inputs["preset"]["default"] == "errors"
    assert str(inputs["minutes"]["default"]) == "60"
    for optional in ("request_id", "text", "job"):
        assert inputs[optional]["required"] is False


def test_it_signs_in_with_the_chosen_environments_logs_role_and_nothing_else(job):
    text = WORKFLOW.read_text()

    role = step_named(job, "Logs role")["run"]
    assert "wedding-read-logs role-arn" in role and "inputs.environment" in text
    sign_in = [step for step in job["steps"] if "configure-aws-credentials" in step.get("uses", "")]
    assert len(sign_in) == 1 and sign_in[0]["with"]["aws-region"] == "ap-south-1"
    assert "steps.role.outputs.arn" in sign_in[0]["with"]["role-to-assume"]
    assert "secrets." not in text
    assert "wedding-deploy-run" not in text and "tofu" not in text


def test_the_trusted_subject_is_this_file_on_main(job):
    subject = step_named(job, "Show the OIDC subject")["env"]["TRUSTED_SUBJECT"]
    assert subject.endswith(":ref:refs/heads/main:job_workflow_ref:${{ github.repository }}/.github/workflows/read-logs.yml@refs/heads/main")


def test_a_refused_sign_in_says_to_reapply_the_bootstrap_in_cloudshell(job):
    names = [step.get("name", step.get("uses", "")) for step in job["steps"]]
    sign_in = next(i for i, step in enumerate(job["steps"]) if "configure-aws-credentials" in step.get("uses", ""))
    explain = step_named(job, "Explain a refused sign-in")

    assert job["steps"][sign_in]["id"] == "aws"
    assert names.index("Explain a refused sign-in") > sign_in
    assert "steps.aws.outcome == 'failure'" in explain["if"]
    assert "::error" in explain["run"] and "CloudShell" in explain["run"] and "bootstrap" in explain["run"]


def test_the_lines_go_to_the_run_log_and_an_artifact(job):
    read = step_named(job, "Read the logs")
    for flag in ("--environment", "--preset", "--minutes", "--request-id", "--text", "--job", "--out"):
        assert flag in read["run"], flag
    # Inputs reach the command through env, never pasted into the script (no injection).
    assert "${{" not in read["run"]
    upload = [step for step in job["steps"] if step.get("uses", "").startswith("actions/upload-artifact")]
    assert len(upload) == 1 and upload[0]["if"] == "always()"


def test_it_needs_only_to_read_the_repo_and_sign_in(workflow, job):
    assert workflow["permissions"] == {"contents": "read", "id-token": "write"}
    assert "uses" not in job, "the job that assumes the role lives in this file (the OIDC subject names it)"
    assert not re.search(r"\$\{\{\s*inputs\.", "\n".join(s.get("run", "") for s in job["steps"]))
