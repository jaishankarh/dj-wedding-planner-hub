"""The Production deploy log comment (Spec 0.1, #107; ADR-017, ADR-020).

Every Deploy production run, go or stop, comments on the Production deploy log issue with
who asked, why, the commit, a compare link from the previous Release and the result,
mentioning the Tech Deputies. The workflow only posts what this renders.
"""

import json

import pytest

from wedding_api import deploy_log

REPO = "https://github.com/owner/wedding"
RUN = f"{REPO}/actions/runs/42"
COMMIT = "abc1234def5678"


def go_plan(**changes):
    plan = {
        "decision": "go",
        "reasons": [],
        "forced": False,
        "failed_checks": [],
        "environment": "production",
        "rollback": False,
        "steps": ["build-image", "smoke"],
        "notifications": ["deploy-log-comment", "mention-tech-deputies"],
        "previous_release": "0ld0001",
        "request": {
            "kind": "production",
            "commit": COMMIT,
            "force": False,
            "requested_by": "Jaishankar in chat via Claude",
            "reason": "Fix the RSVP button",
            "actor": "jaishankarh",
        },
    }
    plan.update(changes)
    return plan


def render(plan=None, **changes):
    args = {
        "plan": plan,
        "commit": "main",
        "requested_by": "",
        "reason": "",
        "actor": "jaishankarh",
        "facts_result": "success",
        "deploy_result": "success",
        "run_url": RUN,
        "repo_url": REPO,
        "tech_deputies": "deputy-one, @deputy-two",
    }
    args.update(changes)
    return deploy_log.comment(**args)


def test_a_deploy_that_went_out_says_who_why_what_and_the_result():
    text = render(go_plan())

    assert "Deployed to production" in text
    assert "Jaishankar in chat via Claude" in text
    assert "Fix the RSVP button" in text
    assert f"[`abc1234`]({REPO}/commit/{COMMIT})" in text
    assert f"{REPO}/compare/0ld0001...{COMMIT}" in text
    assert RUN in text


def test_it_mentions_every_tech_deputy_once():
    text = render(go_plan(), tech_deputies="deputy-one, @deputy-two deputy-one")

    assert text.count("@deputy-one") == 1
    assert text.count("@deputy-two") == 1


def test_no_tech_deputies_set_is_said_not_hidden():
    assert "TECH_DEPUTIES" in render(go_plan(), tech_deputies="  ")


def test_a_stop_gives_the_plans_reasons():
    plan = go_plan(decision="stop", reasons=["production deploys only from a commit on main"], steps=[])

    text = render(plan, deploy_result="failure")

    assert "Stopped" in text
    assert "production deploys only from a commit on main" in text
    assert "Deployed" not in text
    assert "@deputy-one" in text


@pytest.mark.parametrize(("result", "says"), [("failure", "Failed while deploying"), ("cancelled", "Cancelled while deploying")])
def test_a_go_plan_that_did_not_finish_says_so(result, says):
    assert says in render(go_plan(), deploy_result=result)


@pytest.mark.parametrize(
    ("facts_result", "deploy_result", "says"),
    [
        ("failure", "skipped", "Failed before a Deploy Plan was made"),
        ("success", "failure", "Failed before a Deploy Plan was made"),
        ("cancelled", "skipped", "Cancelled before a Deploy Plan was made"),
    ],
)
def test_a_run_that_failed_before_the_plan_is_still_logged(facts_result, deploy_result, says):
    text = render(None, commit="badc0de", requested_by="Tech Deputy", reason="hotfix", facts_result=facts_result, deploy_result=deploy_result)

    assert says in text
    assert "`badc0de`" in text and "Tech Deputy" in text and "hotfix" in text
    assert "@deputy-one" in text and RUN in text


def test_the_first_release_has_no_compare_link():
    text = render(go_plan(previous_release=None))

    assert "/compare/" not in text
    assert "first Release" in text


def test_redeploying_the_live_release_has_no_compare_link():
    text = render(go_plan(previous_release=COMMIT))

    assert "/compare/" not in text
    assert "already live" in text


def test_who_asked_defaults_to_who_started_the_run():
    plan = go_plan()
    plan["request"]["requested_by"] = ""

    assert "Requested by:** jaishankarh" in render(plan)


def test_the_command_reads_the_plan_file_and_prints_markdown(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(go_plan()))

    code = deploy_log.main(
        ["--plan", str(plan), "--commit", "main", "--actor", "jaishankarh", "--facts-result", "success",
         "--deploy-result", "success", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", "deputy-one"]
    )

    assert code == 0
    assert "Deployed to production" in capsys.readouterr().out


@pytest.mark.parametrize("content", [None, "", "not json"])
def test_the_command_logs_a_run_with_no_plan(tmp_path, capsys, content):
    plan = tmp_path / "plan.json"
    if content is not None:
        plan.write_text(content)

    code = deploy_log.main(
        ["--plan", str(plan), "--commit", "badc0de", "--actor", "x", "--facts-result", "failure",
         "--deploy-result", "skipped", "--run-url", RUN, "--repo-url", REPO, "--tech-deputies", ""]
    )

    assert code == 0
    assert "Failed before a Deploy Plan was made" in capsys.readouterr().out


# #108: a Forced Deploy is marked in the log with the checks it bypassed.


def test_a_forced_deploy_is_marked_forced_with_the_checks_it_bypassed():
    plan = go_plan(forced=True, failed_checks=["api-tests", "e2e-tests"])
    plan["request"]["force"] = True

    text = render(plan)

    assert "Deploy production: Deployed to production (FORCED)" in text
    assert "required checks bypassed: api-tests, e2e-tests" in text
    assert "Jaishankar in chat via Claude" in text
    assert "@deputy-one" in text


def test_force_with_every_check_passing_is_not_marked_forced():
    plan = go_plan()
    plan["request"]["force"] = True

    assert "FORCED" not in render(plan)


def test_a_forced_request_stopped_by_the_change_freeze_is_not_marked_forced():
    plan = go_plan(decision="stop", reasons=["Change Freeze since 2027-01-08: contract migration 0004 can't ship"], steps=[])
    plan["request"]["force"] = True

    text = render(plan, deploy_result="failure")

    assert "FORCED" not in text
    assert "Change Freeze since 2027-01-08" in text
    assert "force was asked for" in text


# #109: a production smoke check that failed leaves the new Release live; the log names the
# Release that was live before and how to put it back. Nothing rolls back by itself.

PREVIOUS = "0ld0001aaaabbbbccccddddeeeeffff00001111"


def test_a_failed_smoke_check_suggests_rolling_back_to_the_previous_release():
    text = render(go_plan(previous_release=PREVIOUS), deploy_result="failure", failed_step="smoke")

    assert "Failed while deploying" in text
    assert "failed step: `smoke`" in text
    assert "Nothing has been rolled back" in text
    assert '"roll back prod"' in text, "the builder's phrase in chat"
    assert f"`{PREVIOUS}`" in text, "the full commit to enter"
    assert "Actions → **Deploy production** → **Run workflow**" in text, "the GitHub mobile steps"
    dispatch = (
        "gh api -X POST repos/owner/wedding/actions/workflows/deploy-production.yml/dispatches "
        f'-f ref=main -f "inputs[commit]={PREVIOUS}"'
    )
    assert dispatch in text
    assert "inputs[reason]=Roll back: smoke check failed on abc1234" in text


def test_a_failure_after_the_api_switched_also_suggests_rolling_back():
    text = render(go_plan(previous_release=PREVIOUS), deploy_result="failure", failed_step="publish-web")

    assert "failed step: `publish-web`" in text
    assert '"roll back prod"' in text


def test_a_failure_before_the_api_switched_suggests_no_roll_back():
    text = render(go_plan(previous_release=PREVIOUS), deploy_result="failure", failed_step="apply-infra")

    assert "failed step: `apply-infra`" in text
    assert "`0ld0001` is still live" in text
    assert "roll back prod" not in text


def test_a_failed_smoke_check_on_the_first_release_has_nothing_to_roll_back_to():
    text = render(go_plan(previous_release=None), deploy_result="failure", failed_step="smoke")

    assert "nothing to roll back to" in text
    assert "roll back prod" not in text and "dispatches" not in text


def test_a_failed_smoke_check_redeploying_the_live_release_has_nothing_earlier_to_suggest():
    text = render(go_plan(previous_release=COMMIT), deploy_result="failure", failed_step="smoke")

    assert "nothing to roll back to" in text
    assert "dispatches" not in text


def test_a_deploy_that_went_out_suggests_no_roll_back():
    assert "roll back" not in render(go_plan(previous_release=PREVIOUS), failed_step="").lower()


def test_the_command_takes_the_failed_step(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(go_plan(previous_release=PREVIOUS)))

    code = deploy_log.main(
        ["--plan", str(plan), "--commit", "main", "--actor", "jaishankarh", "--facts-result", "success",
         "--deploy-result", "failure", "--failed-step", "smoke", "--run-url", RUN, "--repo-url", REPO]
    )

    assert code == 0
    assert f'"inputs[commit]={PREVIOUS}"' in capsys.readouterr().out


# A commit already built for production (e.g. a rollback) has missing checks waived, not forced.
def test_a_deploy_with_waived_checks_names_them_and_is_not_forced():
    text = render(go_plan(failed_checks=["release-compat"], waived_checks=["release-compat"]))

    assert "FORCED" not in text
    assert "required checks waived (never ran for this commit; its production image exists): release-compat" in text


def test_a_forced_deploy_names_only_the_checks_it_bypassed_not_the_waived_ones():
    plan = go_plan(forced=True, failed_checks=["api-tests", "release-compat"], waived_checks=["release-compat"])

    text = render(plan)

    assert "required checks bypassed: api-tests" in text
    assert "bypassed: api-tests, release-compat" not in text


# --- The backup taken before migrating (Spec 0.3, #122) ---------------------------

BACKUP_KEY = "db-backups/2027/01/10/backup-20270110T093000Z.sql.gz"
WITH_BACKUP = ["build-image", "build-web", "apply-infra", "backup", "migrate", "ensure-super-admin",
               "switch-api", "publish-web", "smoke"]


def test_a_deploy_that_backed_up_before_migrating_names_the_backup():
    text = render(go_plan(steps=WITH_BACKUP), backup_key=BACKUP_KEY)

    assert f"- **Backup before migrating:** `{BACKUP_KEY}`" in text


def test_a_failed_migration_says_which_backup_to_restore():
    text = render(go_plan(steps=WITH_BACKUP, previous_release=PREVIOUS), deploy_result="failure",
                  failed_step="migrate", backup_key=BACKUP_KEY)

    assert f"`{BACKUP_KEY}`" in text
    assert "RUNBOOK" in text and "Restore" in text


def test_a_failed_backup_says_nothing_was_migrated():
    text = render(go_plan(steps=WITH_BACKUP, previous_release=PREVIOUS), deploy_result="failure",
                  failed_step="backup", backup_key="")

    assert "failed step: `backup`" in text
    assert "no migration ran" in text
    assert "Backup before migrating" not in text


def test_a_deploy_without_a_backup_step_says_nothing_about_backups():
    assert "Backup" not in render(go_plan(), backup_key="")


def test_the_command_takes_the_backup_key(tmp_path, capsys):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(go_plan(steps=WITH_BACKUP)))

    code = deploy_log.main(
        ["--plan", str(plan), "--commit", "main", "--actor", "jaishankarh", "--facts-result", "success",
         "--deploy-result", "success", "--backup-key", f" {BACKUP_KEY}\n", "--run-url", RUN, "--repo-url", REPO]
    )

    assert code == 0
    assert f"`{BACKUP_KEY}`" in capsys.readouterr().out
