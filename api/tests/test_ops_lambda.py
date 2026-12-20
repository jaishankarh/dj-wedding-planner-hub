"""The ops function's Lambda handler (Spec 0.1, #70): how a deploy workflow runs
`migrate` or `reset-and-seed` inside AWS, so no database owner credential reaches a
runner. The workflow invokes the function with {"command": "..."} and reads the report.

Also pins the credential split the stacks rely on (#66): the migrator URL lives under
/wedding/<env>/ops/, the ops function reads only that path (SSM_PREFIX), and the API's
own path never returns it.
"""

import json

import pytest

from wedding_api import ops_lambda
from wedding_api.settings import load_settings

from conftest import query, role_url
from wedding_api.db import script_directory  # noqa: E402

HEAD = script_directory().get_current_head()


@pytest.fixture
def staging_ops(empty_db, app_env, ssm):
    """Staging as deployed: the migrator URL under the ops path, the function pointed at it."""
    ssm.put_parameter(Name="/wedding/staging/ops/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    app_env(app_env="staging", ssm_prefix="/wedding/staging/ops/")
    return empty_db


def test_migrate_runs_and_returns_the_report(staging_ops):
    report = ops_lambda.handler({"command": "migrate"}, None)

    assert report == {"command": "migrate", "result": "upgraded", "from": None, "to": HEAD}
    assert query(staging_ops, "SELECT environment FROM environment_marker") == [("staging",)]


def test_reset_and_seed_rebuilds_staging(staging_ops, monkeypatch):
    monkeypatch.setenv("FAMILY_MAILBOX", "family@example.org")
    monkeypatch.setenv("EMAIL_ALLOW_LIST", "family@example.org")
    ops_lambda.handler({"command": "migrate"}, None)
    query(staging_ops, "CREATE TABLE leftover (id int)")

    report = ops_lambda.handler({"command": "reset-and-seed"}, None)

    assert report["result"] == "seeded"
    assert query(staging_ops, "SELECT to_regclass('public.leftover')") == [(None,)]


def test_a_refusal_fails_the_invocation_with_the_reason(empty_db, app_env, ssm):
    ssm.put_parameter(Name="/wedding/production/ops/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    app_env(app_env="production", ssm_prefix="/wedding/production/ops/")
    ops_lambda.handler({"command": "migrate"}, None)
    query(empty_db, "CREATE TABLE precious (id int)")

    with pytest.raises(ops_lambda.OpsFailed) as failure:
        ops_lambda.handler({"command": "reset-and-seed"}, None)

    # A raised error makes Lambda set FunctionError, so the workflow step fails
    # without parsing the payload; the message is the report (no URLs, no personal data).
    assert json.loads(str(failure.value))["result"] == "refused"
    assert query(empty_db, "SELECT to_regclass('public.precious')::text") == [("precious",)]


@pytest.mark.parametrize("event", [{}, {"command": "drop-everything"}, None, {"command": ["migrate"]}])
def test_only_the_three_ops_commands_are_accepted(event, staging_ops):
    with pytest.raises(ops_lambda.OpsFailed) as failure:
        ops_lambda.handler(event, None)

    assert json.loads(str(failure.value))["result"] == "unknown-command"


def test_the_api_path_never_returns_the_migrator_credential(empty_db, app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/ops/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    ssm.put_parameter(Name="/wedding/staging/database-url", Value=role_url(empty_db, "wedding_app"), Type="SecureString")
    app_env(app_env="staging")  # the API: default prefix /wedding/staging/

    settings = load_settings()

    assert settings.database_url == role_url(empty_db, "wedding_app")
    assert settings.migrator_database_url is None


def test_a_missing_migrator_credential_is_a_clean_failure_not_a_crash(app_env, ssm):
    app_env(app_env="staging", ssm_prefix="/wedding/staging/ops/")  # nothing entered in SSM yet (#68)

    with pytest.raises(ops_lambda.OpsFailed) as failure:
        ops_lambda.handler({"command": "migrate"}, None)

    report = json.loads(str(failure.value))
    assert report["result"] == "not-configured"
    assert "postgres" not in str(failure.value).lower(), "never echo a connection URL"


# --- Log lines (ticket #148) ------------------------------------------------------------

RUN_ID = "7d1c2b3a-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


def test_the_ops_lines_carry_the_request_id_the_deploy_step_passed(staging_ops):
    from wedding_api import logs

    with logs.capture() as lines:
        ops_lambda.handler({"command": "migrate", "request_id": RUN_ID}, None)

    [line] = [line for line in lines if line["event"] == "ops command"]
    assert (line["component"], line["environment"], line["request_id"]) == ("ops", "staging", RUN_ID)
    assert (line["command"], line["result"]) == ("migrate", "upgraded")
    assert all(line["request_id"] == RUN_ID for line in lines)
    assert logs.current_request_id() is None  # nothing leaks into the next invocation


@pytest.mark.parametrize("given", [None, "not-a-uuid"])
def test_an_invocation_without_a_valid_request_id_gets_one(staging_ops, given):
    from wedding_api import logs

    with logs.capture() as lines:
        ops_lambda.handler({"command": "migrate", "request_id": given}, None)

    ids = {line["request_id"] for line in lines}
    assert len(ids) == 1 and None not in ids and "not-a-uuid" not in ids


def test_a_refused_command_is_logged_as_a_warning_without_its_reason(empty_db, app_env, ssm):
    from wedding_api import logs

    ssm.put_parameter(Name="/wedding/production/ops/migrator-database-url", Value=empty_db, Type="SecureString")
    app_env(app_env="production", ssm_prefix="/wedding/production/ops/")
    with logs.capture() as lines, pytest.raises(ops_lambda.OpsFailed):
        ops_lambda.handler({"command": "reset-and-seed", "request_id": RUN_ID}, None)

    [line] = [line for line in lines if line["event"] == "ops command"]
    assert (line["level"], line["result"], line["environment"]) == ("warning", "refused", "production")
    assert "reason" not in line
