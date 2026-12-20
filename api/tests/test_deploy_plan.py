"""The Deploy Plan: one table case per deploy rule (Spec 0.1 → Deploy Plan module).

Each case starts from a request that would go and changes only what the rule is about.
"""

import copy
import json

import pytest

from wedding_api import deploy_plan

ALL_PASS = {name: "pass" for name in deploy_plan.REQUIRED_CHECKS}


def production(**changes):
    case = {
        "request": {
            "kind": "production",
            "commit": "abc1234",
            "force": False,
            "requested_by": "Jaishankar in chat via Claude",
            "reason": "Fix the RSVP button",
            "actor": "jaishankarh",
        },
        "facts": {
            "workflow_ref": "refs/heads/main",
            "commit_on_main": True,
            "checks": dict(ALL_PASS),
            "change_freeze_from": None,
            "today": "2027-01-10",
            "pending_migrations": [],
            "database_revision_known": True,
            "production_image_exists": False,
        },
    }
    return _apply(case, changes)


def staging(kind, **changes):
    case = {
        "request": {"kind": kind, "commit": "def5678", "force": False, "requested_by": "", "reason": "", "actor": "jaishankarh"},
        "facts": {
            "commit_on_main": kind == "main-to-staging",
            "checks": dict(ALL_PASS),
            "change_freeze_from": None,
            "today": "2027-01-10",
            "pending_migrations": [],
            "database_revision_known": True,
            "production_image_exists": False,
        },
    }
    return _apply(case, changes)


def _apply(case, changes):
    case = copy.deepcopy(case)
    for key, value in changes.items():
        part = "request" if key in case["request"] else "facts"
        case[part][key] = value
    return case


def plan(case):
    return deploy_plan.plan(case["request"], case["facts"])


def test_production_from_a_commit_on_main_with_passing_checks_goes():
    result = plan(production())
    assert result["decision"] == "go"
    assert result["reasons"] == []
    assert result["forced"] is False


def test_production_run_from_another_branch_stops_even_on_a_commit_on_main():
    # #107: the OIDC trust already refuses the production role there; the plan says why.
    result = plan(production(workflow_ref="refs/heads/try-something"))

    assert result["decision"] == "stop"
    assert result["reasons"] == ["Deploy production runs only from main, not refs/heads/try-something"]


def test_production_needs_the_ref_the_workflow_ran_from():
    case = production()
    del case["facts"]["workflow_ref"]

    with pytest.raises(deploy_plan.PlanInputError, match="workflow_ref"):
        plan(case)


def test_the_plan_echoes_the_previous_release_for_the_deploy_log():
    assert plan(production(previous_release="0ld0001"))["previous_release"] == "0ld0001"
    assert plan(production())["previous_release"] is None


def test_production_from_a_commit_not_on_main_stops():
    result = plan(production(commit_on_main=False))
    assert result["decision"] == "stop"
    assert result["reasons"] == ["production deploys only from a commit on main"]
    assert result["steps"] == []


FAILED = "api-tests"


@pytest.mark.parametrize(
    "checks, failed",
    [
        ({**ALL_PASS, FAILED: "fail"}, [FAILED]),
        ({**ALL_PASS, FAILED: "missing"}, [FAILED]),
        ({k: v for k, v in ALL_PASS.items() if k != FAILED}, [FAILED]),  # never reported = missing
    ],
    ids=["failed", "reported-missing", "absent"],
)
def test_a_failed_or_missing_required_check_stops_production(checks, failed):
    result = plan(production(checks=checks))
    assert result["decision"] == "stop"
    assert result["reasons"] == [f"required checks did not pass: {', '.join(failed)}"]
    assert result["forced"] is False
    assert result["failed_checks"] == failed


def test_force_deploys_past_failed_checks_and_is_marked_forced():
    checks = {**ALL_PASS, "api-tests": "fail", "e2e-tests": "missing"}
    result = plan(production(checks=checks, force=True))
    assert result["decision"] == "go"
    assert result["forced"] is True
    assert result["failed_checks"] == ["api-tests", "e2e-tests"]


def test_force_with_every_check_passing_is_not_marked_forced():
    result = plan(production(force=True))
    assert result["decision"] == "go"
    assert result["forced"] is False
    assert result["failed_checks"] == []


def test_a_failing_check_that_is_not_required_does_not_stop_production():
    result = plan(production(checks={**ALL_PASS, "lint-docs": "fail"}))
    assert result["decision"] == "go"
    assert result["checks"]["lint-docs"] == "fail"


FREEZE = {"change_freeze_from": "2027-01-08", "today": "2027-01-10"}
CONTRACT = [{"revision": "0003", "phase": "contract"}]
EXPAND = [{"revision": "0003", "phase": "expand"}]


@pytest.mark.parametrize("force", [False, True], ids=["unforced", "forced"])
def test_a_contract_migration_during_the_change_freeze_stops_production_even_when_forced(force):
    result = plan(production(**FREEZE, pending_migrations=EXPAND + [{"revision": "0004", "phase": "contract"}], force=force))
    assert result["decision"] == "stop"
    assert result["reasons"] == ["Change Freeze since 2027-01-08: contract migration 0004 can't ship"]
    assert result["forced"] is False


def test_a_contract_migration_on_the_first_day_of_the_change_freeze_stops():
    result = plan(production(change_freeze_from="2027-01-10", today="2027-01-10", pending_migrations=CONTRACT))
    assert result["decision"] == "stop"


def test_a_migration_without_a_known_phase_is_treated_as_contract_during_the_freeze():
    result = plan(production(**FREEZE, pending_migrations=[{"revision": "0003", "phase": None}]))
    assert result["decision"] == "stop"


def test_an_expand_migration_during_the_change_freeze_goes():
    result = plan(production(**FREEZE, pending_migrations=EXPAND))
    assert result["decision"] == "go"


@pytest.mark.parametrize(
    "freeze",
    [{"change_freeze_from": None}, {"change_freeze_from": ""}, {"change_freeze_from": "2027-01-11"}],
    ids=["unset", "empty", "not-yet"],
)
def test_a_contract_migration_outside_the_change_freeze_goes(freeze):
    result = plan(production(**freeze, pending_migrations=CONTRACT))
    assert result["decision"] == "go"


def test_the_change_freeze_does_not_apply_to_staging():
    result = plan(staging("main-to-staging", **FREEZE, pending_migrations=CONTRACT))
    assert result["decision"] == "go"


def test_production_steps_migrate_and_never_reset_and_seed():
    assert plan(production())["steps"] == [
        "build-image", "build-web", "apply-infra", "migrate", "ensure-super-admin", "translate-catalogue", "switch-api", "publish-web", "smoke",
    ]


@pytest.mark.parametrize("kind", ["main-to-staging", "branch-to-staging"])
def test_staging_kinds_reset_and_seed_instead_of_migrating(kind):
    result = plan(staging(kind))
    assert result["decision"] == "go"
    assert result["environment"] == "staging"
    assert result["steps"] == [
        "build-image", "build-web", "apply-infra", "reset-and-seed", "ensure-super-admin", "translate-catalogue", "switch-api", "publish-web", "smoke",
    ]


def test_production_never_resets_and_seeds_even_when_forced_or_rolling_back():
    for case in (production(force=True, checks={}), production(database_revision_known=False, production_image_exists=True)):
        assert "reset-and-seed" not in plan(case)["steps"]


def test_main_to_staging_stops_when_ci_failed():
    result = plan(staging("main-to-staging", checks={**ALL_PASS, "web-tests": "fail"}))
    assert result["decision"] == "stop"
    assert result["reasons"] == ["CI did not pass on main: web-tests"]
    assert result["steps"] == []


def test_the_docs_build_and_the_api_image_are_required_checks():
    # #105: a commit whose docs or image don't build must not reach staging or production.
    for name in ("docs-build", "api-image"):
        assert name in deploy_plan.REQUIRED_CHECKS
        result = plan(staging("main-to-staging", checks={**ALL_PASS, name: "fail"}))
        assert result["decision"] == "stop"
        assert result["reasons"] == [f"CI did not pass on main: {name}"]


def test_main_to_staging_names_a_check_ci_never_reported():
    checks = dict(ALL_PASS)
    del checks["docs-build"]
    result = plan(staging("main-to-staging", checks=checks))
    assert result["decision"] == "stop"
    assert result["reasons"] == ["CI did not pass on main: docs-build"]


def test_main_to_staging_ignores_force():
    result = plan(staging("main-to-staging", checks={**ALL_PASS, "web-tests": "fail"}, force=True))
    assert result["decision"] == "stop"


def test_branch_to_staging_goes_with_failing_checks_and_reports_them():
    result = plan(staging("branch-to-staging", checks={**ALL_PASS, "web-tests": "fail"}))
    assert result["decision"] == "go"
    assert result["forced"] is False
    assert result["failed_checks"] == ["web-tests"]
    assert result["checks"]["web-tests"] == "fail"


ROLLBACK = {"database_revision_known": False}


def test_a_production_rollback_skips_migrations():
    result = plan(production(**ROLLBACK))
    assert result["decision"] == "go"
    assert result["rollback"] is True
    assert "skip-migrations-rollback" in result["steps"]
    assert "migrate" not in result["steps"]


def test_a_rollback_during_the_change_freeze_is_not_stopped_by_migrations_it_never_runs():
    # The target code doesn't know the database's revision, so nothing is migrated.
    result = plan(production(**ROLLBACK, **FREEZE, pending_migrations=CONTRACT))
    assert result["decision"] == "go"


def test_a_production_rollback_reuses_the_existing_production_image():
    result = plan(production(**ROLLBACK, production_image_exists=True))
    assert result["image"] == "reuse"
    assert result["steps"] == [
        "build-web", "apply-infra", "skip-migrations-rollback", "switch-api", "publish-web", "smoke",
    ]


def test_a_production_rollback_builds_the_image_when_it_no_longer_exists():
    result = plan(production(**ROLLBACK, production_image_exists=False))
    assert result["image"] == "build"
    assert result["steps"][0] == "build-image"


@pytest.mark.parametrize("kind", ["main-to-staging", "branch-to-staging"])
def test_a_staging_run_never_reuses_a_production_image(kind):
    result = plan(staging(kind, production_image_exists=True, database_revision_known=False))
    assert result["image"] == "build"
    assert result["steps"][0] == "build-image"
    assert "reset-and-seed" in result["steps"]  # staging is reset, never rolled back


def test_a_rollback_to_a_commit_with_the_same_schema_also_reuses_its_production_image():
    # Image tags are immutable, so an existing production image for the commit is always reused.
    result = plan(production(production_image_exists=True))
    assert result["image"] == "reuse"
    assert result["rollback"] is False
    assert "migrate" in result["steps"]


@pytest.mark.parametrize(
    "case",
    [production(), production(commit_on_main=False), production(**ROLLBACK)],
    ids=["go", "stop", "rollback"],
)
def test_every_production_plan_logs_and_notifies_the_tech_deputies_without_a_forced_deploy_issue(case):
    assert plan(case)["notifications"] == ["deploy-log-comment", "mention-tech-deputies"]


def test_only_a_forced_production_plan_opens_a_forced_deploy_issue():
    result = plan(production(force=True, checks={**ALL_PASS, "api-tests": "fail"}))
    assert result["notifications"] == ["deploy-log-comment", "mention-tech-deputies", "open-forced-deploy-issue"]


def test_a_forced_plan_stopped_by_the_change_freeze_opens_no_forced_deploy_issue():
    case = production(force=True, checks={**ALL_PASS, "api-tests": "fail"}, **FREEZE, pending_migrations=CONTRACT)
    assert "open-forced-deploy-issue" not in plan(case)["notifications"]


@pytest.mark.parametrize("kind", ["main-to-staging", "branch-to-staging"])
def test_staging_plans_send_no_production_notifications(kind):
    assert plan(staging(kind, force=True, checks={}))["notifications"] == []


# The CLI the workflows call: facts in as JSON, the plan out as JSON.

INVALID = 2


def run_cli(monkeypatch, capsys, stdin, *argv):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = deploy_plan.main(list(argv))
    return code, json.loads(capsys.readouterr().out)


def test_cli_reads_request_and_facts_from_stdin_and_prints_the_plan(monkeypatch, capsys):
    case = production(force=True, checks={**ALL_PASS, "api-tests": "fail"})
    code, out = run_cli(monkeypatch, capsys, json.dumps(case))
    assert code == 0
    assert out["decision"] == "go"
    assert out["forced"] is True
    assert out["request"] == case["request"]  # echoed for the deploy log comment


def test_cli_reads_from_a_file(monkeypatch, capsys, tmp_path):
    path = tmp_path / "facts.json"
    path.write_text(json.dumps(production(commit_on_main=False)))
    code, out = run_cli(monkeypatch, capsys, "", str(path))
    assert code == 0  # a stop is still a plan: the workflow reads `decision`
    assert out["decision"] == "stop"


def test_cli_lists_the_required_checks(monkeypatch, capsys):
    code, out = run_cli(monkeypatch, capsys, "", "--required-checks")
    assert code == 0
    assert out == {"required_checks": list(deploy_plan.REQUIRED_CHECKS)}


@pytest.mark.parametrize(
    "stdin, error",
    [
        ("not json", "input is not JSON"),
        (json.dumps(production(kind="prod")), "request.kind must be one of main-to-staging, branch-to-staging, production"),
        (json.dumps(production(commit="")), "request.commit is required"),
        (json.dumps(production(checks={"api-tests": "ok"})), "facts.checks.api-tests must be pass, fail or missing"),
        (json.dumps(production(today="10/01/2027")), "facts.today must be a date (YYYY-MM-DD)"),
        (json.dumps(production(commit_on_main=None)), "facts.commit_on_main must be true or false"),
        (json.dumps(production(database_revision_known="yes")), "facts.database_revision_known must be true or false"),
        (json.dumps(production(pending_migrations=[{"phase": "expand"}])), "facts.pending_migrations[0].revision is required"),
    ],
    ids=["not-json", "kind", "commit", "check-status", "today", "commit-on-main", "revision-known", "migration"],
)
def test_cli_rejects_malformed_input(monkeypatch, capsys, stdin, error):
    code, out = run_cli(monkeypatch, capsys, stdin)
    assert code == INVALID
    assert out == {"error": error}


def test_staging_facts_need_not_include_production_only_facts(monkeypatch, capsys):
    case = staging("branch-to-staging")
    for key in ("commit_on_main", "change_freeze_from", "today", "pending_migrations",
                "database_revision_known", "production_image_exists"):
        del case["facts"][key]
    code, out = run_cli(monkeypatch, capsys, json.dumps(case))
    assert code == 0
    assert out["decision"] == "go"


def test_a_rollback_skips_migrations_and_the_super_admin_step():
    steps = plan(production(database_revision_known=False, production_image_exists=True))["steps"]
    assert "skip-migrations-rollback" in steps
    assert "ensure-super-admin" not in steps


def test_a_rollback_skips_the_catalogue_sync():
    # The older Release's keys were kept (retired, never deleted), so it finds its text as it is.
    steps = plan(production(database_revision_known=False, production_image_exists=True))["steps"]
    assert "translate-catalogue" not in steps


@pytest.mark.parametrize("case", ["production", "main-to-staging", "branch-to-staging", "production-backup"])
def test_the_catalogue_is_translated_after_the_database_step_and_before_the_new_api_goes_live(case):
    if case == "production":
        steps = plan(production())["steps"]
    elif case == "production-backup":
        steps = plan(production(pending_migrations=[{"revision": "0010", "phase": "expand"}], database_revision="0009"))["steps"]
    else:
        steps = plan(staging(case))["steps"]
    database = max(steps.index(s) for s in ("migrate", "reset-and-seed") if s in steps)
    assert database < steps.index("translate-catalogue") < steps.index("switch-api")


# The run summary (#104): the deploy workflows write `wedding-deploy-plan --summary plan.json`
# to $GITHUB_STEP_SUMMARY, so what a plan decided is readable on a phone.


def test_the_summary_of_a_branch_deploy_shows_every_check_and_that_it_goes_anyway():
    case = staging("branch-to-staging", checks={**ALL_PASS, "web-tests": "fail", "e2e-tests": "missing"})
    text = deploy_plan.summary(plan(case))

    assert "branch-to-staging" in text and "def5678" in text and "staging" in text
    assert "| `api-tests` | pass |" in text
    assert "| `web-tests` | **fail** |" in text
    assert "| `e2e-tests` | **missing** |" in text
    assert "Goes anyway" in text and "web-tests, e2e-tests" in text
    assert "`reset-and-seed`" in text  # the steps, in order


def test_the_summary_of_a_stopped_plan_gives_its_reasons_and_no_steps():
    text = deploy_plan.summary(plan(production(commit_on_main=False)))

    assert "**Stop**" in text
    assert "production deploys only from a commit on main" in text
    assert "`smoke`" not in text


def test_the_summary_marks_a_forced_deploy():
    text = deploy_plan.summary(plan(production(force=True, checks={**ALL_PASS, "api-tests": "fail"})))

    assert "FORCED" in text


def test_cli_prints_the_summary_of_a_plan_file(monkeypatch, capsys, tmp_path):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan(staging("branch-to-staging"))))

    assert deploy_plan.main(["--summary", str(path)]) == 0
    assert "| `tofu-validate` | pass |" in capsys.readouterr().out


# A commit whose production image exists was already built for production and let through
# its gate once (e.g. a rollback). Required checks added since then (docs-build and
# api-image in #105, release-compat in #110) never ran for it: missing, not failed.
OLD_COMMIT_CHECKS = {**ALL_PASS, "docs-build": "missing", "api-image": "missing", "release-compat": "missing"}


def test_missing_checks_are_waived_for_a_commit_already_built_for_production():
    result = plan(production(checks=OLD_COMMIT_CHECKS, production_image_exists=True, database_revision_known=False))

    assert result["decision"] == "go"
    assert result["forced"] is False
    assert result["waived_checks"] == ["docs-build", "api-image", "release-compat"]
    assert "open-forced-deploy-issue" not in result["notifications"]


def test_missing_checks_still_stop_a_commit_never_built_for_production():
    result = plan(production(checks=OLD_COMMIT_CHECKS, production_image_exists=False))

    assert result["decision"] == "stop"
    assert result["reasons"] == ["required checks did not pass: docs-build, api-image, release-compat"]
    assert result["waived_checks"] == []


def test_a_failed_check_still_stops_a_commit_already_built_for_production():
    checks = {**OLD_COMMIT_CHECKS, "api-tests": "fail"}
    result = plan(production(checks=checks, production_image_exists=True))

    assert result["decision"] == "stop"
    assert result["reasons"] == ["required checks did not pass: api-tests"]


def test_force_past_a_failed_check_on_an_existing_image_is_forced_and_names_only_the_failure():
    checks = {**OLD_COMMIT_CHECKS, "api-tests": "fail"}
    result = plan(production(checks=checks, production_image_exists=True, force=True))

    assert result["decision"] == "go"
    assert result["forced"] is True
    assert result["waived_checks"] == ["docs-build", "api-image", "release-compat"]


def test_missing_checks_are_never_waived_for_staging():
    result = plan(staging("main-to-staging", checks=OLD_COMMIT_CHECKS, production_image_exists=True))

    assert result["decision"] == "stop"
    assert result["waived_checks"] == []


def test_the_summary_names_the_waived_checks_and_is_not_forced():
    text = deploy_plan.summary(plan(production(checks=OLD_COMMIT_CHECKS, production_image_exists=True)))

    assert "**Go**" in text
    assert "FORCED" not in text
    assert "Waived" in text and "docs-build, api-image, release-compat" in text
    assert "Goes anyway" not in text


# Scans (Spec 0.2, #154): dependency-scan, image-scan and secret-scan are required checks.
SCANS = ("dependency-scan", "image-scan", "secret-scan")


@pytest.mark.parametrize("scan", SCANS)
@pytest.mark.parametrize("result_of_scan", ["fail", "missing"])
def test_a_failed_or_missing_scan_stops_production_and_is_named(scan, result_of_scan):
    result = plan(production(checks={**ALL_PASS, scan: result_of_scan}))

    assert scan in deploy_plan.REQUIRED_CHECKS
    assert result["decision"] == "stop"
    assert result["reasons"] == [f"required checks did not pass: {scan}"]


def test_a_forced_deploy_goes_past_failed_scans_marked_forced():
    checks = {**ALL_PASS, "secret-scan": "fail", "image-scan": "missing"}
    result = plan(production(checks=checks, force=True))

    assert result["decision"] == "go"
    assert result["forced"] is True
    assert result["failed_checks"] == ["image-scan", "secret-scan"]
    assert "open-forced-deploy-issue" in result["notifications"]
    assert "FORCED" in deploy_plan.summary(result)


def test_scans_missing_for_a_release_from_before_them_are_waived_on_rollback():
    # A Release built before #154 never had scans: rolling back to it needs no force.
    checks = {**ALL_PASS, **{scan: "missing" for scan in SCANS}}
    result = plan(production(checks=checks, production_image_exists=True, database_revision_known=False))

    assert result["decision"] == "go"
    assert result["forced"] is False
    assert result["waived_checks"] == list(SCANS)


def test_a_scan_that_failed_for_an_old_release_still_stops_its_rollback():
    checks = {**ALL_PASS, "dependency-scan": "fail"}
    result = plan(production(checks=checks, production_image_exists=True, database_revision_known=False))

    assert result["decision"] == "stop"
    assert result["reasons"] == ["required checks did not pass: dependency-scan"]


def test_a_failed_scan_on_main_stops_the_staging_deploy():
    result = plan(staging("main-to-staging", checks={**ALL_PASS, "image-scan": "fail"}))

    assert result["decision"] == "stop"
    assert result["reasons"] == ["CI did not pass on main: image-scan"]


# --- A backup before every production migration (Spec 0.3, #122) -------------------

PENDING = [{"revision": "0006", "phase": "expand"}]


@pytest.mark.parametrize(
    "case, backup",
    [
        # Production, migrations pending, the live database at a known revision: back it up first.
        (production(pending_migrations=PENDING, database_revision="0005"), True),
        # A Forced Deploy is about checks, not runtime steps: it still backs up.
        (production(pending_migrations=PENDING, database_revision="0005", force=True,
                    checks={**ALL_PASS, "api-tests": "fail"}), True),
        # Reusing an existing image changes nothing about the database.
        (production(pending_migrations=PENDING, database_revision="0005", production_image_exists=True), True),
        # Nothing to migrate: as fast as today.
        (production(pending_migrations=[], database_revision="0005"), False),
        # An empty or never-migrated database (the first deploy): nothing to lose.
        (production(pending_migrations=PENDING, database_revision=None), False),
        (production(pending_migrations=PENDING, database_revision=""), False),
        # A rollback runs no migrations.
        (production(pending_migrations=[], database_revision="0009", database_revision_known=False,
                    production_image_exists=True), False),
        # Staging is reset and seeded, never migrated in place.
        (staging("main-to-staging", pending_migrations=PENDING, database_revision="0005"), False),
        (staging("branch-to-staging", pending_migrations=PENDING, database_revision="0005"), False),
    ],
)
def test_production_backs_up_right_before_it_migrates_a_database_that_has_data(case, backup):
    steps = plan(case)["steps"]
    assert ("backup" in steps) is backup
    if backup:
        assert steps.index("backup") == steps.index("migrate") - 1
        assert steps.index("apply-infra") < steps.index("backup")  # the function exists by then


def test_a_production_plan_without_the_live_revision_backs_up_to_be_safe():
    # Older fact gatherers never said; a backup too many costs a minute, one too few a day.
    steps = plan(production(pending_migrations=PENDING))["steps"]
    assert steps.index("backup") == steps.index("migrate") - 1


def test_the_live_revision_must_be_text_or_null():
    with pytest.raises(deploy_plan.PlanInputError, match="database_revision"):
        plan(production(database_revision=5))


def test_a_stopped_plan_has_no_backup():
    result = plan(production(pending_migrations=PENDING, database_revision="0005", commit_on_main=False))
    assert result["decision"] == "stop" and result["steps"] == []
