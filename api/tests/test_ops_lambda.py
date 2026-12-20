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


@pytest.fixture
def staging_ops(empty_db, app_env, ssm):
    """Staging as deployed: the migrator URL under the ops path, the function pointed at it."""
    ssm.put_parameter(Name="/wedding/staging/ops/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    app_env(app_env="staging", ssm_prefix="/wedding/staging/ops/")
    return empty_db


def test_migrate_runs_and_returns_the_report(staging_ops):
    report = ops_lambda.handler({"command": "migrate"}, None)

    assert report == {"command": "migrate", "result": "upgraded", "from": None, "to": "0005"}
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
