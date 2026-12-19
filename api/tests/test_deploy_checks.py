"""Check results of a commit, for the Deploy Plan (Spec 0.1, #104).

The deploy workflows fetch `GET /repos/{owner}/{repo}/commits/{sha}/check-runs`
(every page) and pipe it to `wedding-deploy-checks`, which maps the required
checks to pass, fail or missing. The mapping lives here, tested, so the workflow
YAML holds no rules.
"""

import io
import json

from wedding_api import deploy_checks
from wedding_api.deploy_plan import REQUIRED_CHECKS


def run(name, conclusion="success", status="completed", id=1):
    return {"id": id, "name": name, "status": status, "conclusion": conclusion}


def page(*runs):
    return {"total_count": len(runs), "check_runs": list(runs)}


def test_every_required_check_that_succeeded_passes():
    results = deploy_checks.check_results([page(*(run(name, id=i) for i, name in enumerate(REQUIRED_CHECKS)))])

    assert results == {name: "pass" for name in REQUIRED_CHECKS}


def test_a_required_check_never_reported_is_missing():
    results = deploy_checks.check_results([page(run("api-tests"))])

    assert results["api-tests"] == "pass"
    assert results["web-tests"] == "missing"


def test_a_check_still_running_is_missing():
    results = deploy_checks.check_results([page(run("e2e-tests", conclusion=None, status="in_progress"))])

    assert results["e2e-tests"] == "missing"


def test_any_other_conclusion_fails_including_skipped_and_cancelled():
    for conclusion in ("failure", "cancelled", "timed_out", "skipped", "neutral", "action_required", "stale"):
        results = deploy_checks.check_results([page(run("web-tests", conclusion=conclusion))])
        assert results["web-tests"] == "fail", conclusion


def test_the_latest_run_of_a_check_counts_so_a_rerun_that_passed_passes():
    results = deploy_checks.check_results([page(run("api-tests", "failure", id=10), run("api-tests", "success", id=11))])
    assert results["api-tests"] == "pass"

    results = deploy_checks.check_results([page(run("api-tests", "success", id=11)), page(run("api-tests", "failure", id=12))])
    assert results["api-tests"] == "fail"


def test_checks_that_are_not_required_are_left_out():
    # The deploy workflow's own job is a check run on the same commit, still in progress.
    results = deploy_checks.check_results([page(run("deploy-branch-to-staging", conclusion=None, status="in_progress"))])

    assert set(results) == set(REQUIRED_CHECKS)


def test_the_command_reads_concatenated_pages_from_stdin_and_prints_facts(capsys, monkeypatch):
    # `gh api --paginate` prints one JSON object per page, back to back.
    pages = json.dumps(page(run("api-tests", id=1))) + "\n" + json.dumps(page(run("web-tests", "failure", id=2)))
    monkeypatch.setattr("sys.stdin", io.StringIO(pages))

    assert deploy_checks.main([]) == 0
    facts = json.loads(capsys.readouterr().out)
    assert facts["checks"]["api-tests"] == "pass"
    assert facts["checks"]["web-tests"] == "fail"
    assert facts["checks"]["e2e-tests"] == "missing"


def test_the_command_accepts_a_slurped_list_of_pages(capsys, monkeypatch, tmp_path):
    file = tmp_path / "runs.json"
    file.write_text(json.dumps([page(run("api-tests")), page(run("tofu-validate"))]))

    assert deploy_checks.main([str(file)]) == 0
    checks = json.loads(capsys.readouterr().out)["checks"]
    assert checks["api-tests"] == checks["tofu-validate"] == "pass"


def test_input_that_is_not_the_check_runs_api_exits_2(capsys, monkeypatch):
    for text in ("not json", '{"message": "Not Found"}', "[1]"):
        monkeypatch.setattr("sys.stdin", io.StringIO(text))
        assert deploy_checks.main([]) == 2
        assert "error" in json.loads(capsys.readouterr().err)
