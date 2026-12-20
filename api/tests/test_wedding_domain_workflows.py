"""Every workflow that plans or applies a stack hands it the wedding domain (#225).

The domain and its Route 53 zone are the WEDDING_DOMAIN and WEDDING_ZONE_ID repository
variables (set by the builder after the bootstrap makes the zone), passed to OpenTofu as
TF_VAR_domain and TF_VAR_zone_id, the same way as ALERT_EMAILS. Unset, they are empty and
the stacks answer on cloudfront.net as before.
"""

from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github" / "workflows"
EXPECTED = {
    "TF_VAR_domain": "${{ vars.WEDDING_DOMAIN }}",
    "TF_VAR_zone_id": "${{ vars.WEDDING_ZONE_ID }}",
}


def steps(name: str, marker: str) -> list[dict]:
    workflow = yaml.safe_load((WORKFLOWS / name).read_text())
    return [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if marker in step.get("run", "")
    ]


@pytest.mark.parametrize("name", ["deploy-staging.yml", "deploy-branch-staging.yml", "deploy-production.yml"])
def test_the_step_that_runs_the_plan_passes_the_domain(name):
    runs = steps(name, "wedding-deploy-run")
    assert runs, f"{name} runs no plan"
    for step in runs:
        for key, value in EXPECTED.items():
            assert step["env"][key] == value, (name, key)


def test_tofu_plan_on_pull_requests_passes_the_domain():
    runs = steps("ci.yml", "plan -input=false")
    assert runs, "ci.yml runs no tofu plan"
    for step in runs:
        for key, value in EXPECTED.items():
            assert step["env"][key] == value, key


def test_no_domain_or_zone_is_written_in_a_workflow():
    for path in WORKFLOWS.glob("*.yml"):
        text = path.read_text()
        assert "thedjwedding.com" not in text, path
        assert 'TF_VAR_domain: "' not in text and 'TF_VAR_zone_id: "' not in text, path
