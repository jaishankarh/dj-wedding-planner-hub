"""Every deploy workflow hands the alerts topic its recipients (Spec 0.3, #121).

The addresses live in the ALERT_EMAILS repository variable, never the repository; each
workflow passes it to OpenTofu as TF_VAR_alert_emails on the step that runs the plan
(its apply-infra step), and the runner says so when it is empty.
"""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"


@pytest.mark.parametrize("name", ["deploy-staging.yml", "deploy-branch-staging.yml", "deploy-production.yml"])
def test_the_step_that_runs_the_plan_passes_alert_emails(name):
    workflow = yaml.safe_load((WORKFLOWS / name).read_text())
    runs = [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "wedding-deploy-run" in step.get("run", "")
    ]
    assert runs, f"{name} runs no plan"
    for step in runs:
        assert step["env"]["TF_VAR_alert_emails"] == "${{ vars.ALERT_EMAILS }}"


def test_no_address_is_written_in_a_workflow():
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text()
        assert "@gmail.com" not in text and "TF_VAR_alert_emails: \"" not in text, path
