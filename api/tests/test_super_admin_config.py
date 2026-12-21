"""The Super Admin from configuration (`wedding-ops ensure-super-admin`) and the
startup checks for the sign-in secrets (Spec 0.4, #91)."""

import json

import pytest
import sqlalchemy as sa

from wedding_api import ops, ops_lambda
from wedding_api.app import create_app
from wedding_api.seed_data import KNOWN_SEED_STAFF
from wedding_api.settings import SettingsError, check_sign_in_secrets, load_settings

from conftest import BILL_READER_SETTINGS, GOOGLE_SETTINGS, SCHEDULER_SETTINGS, query, role_url, roles_env
from test_provider_startup import AWS_SETTINGS

REFUSED = 2
OWNER = "owner@wedding.test"


def run(capsys, *argv):
    code = ops.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


@pytest.fixture
def staging_db(empty_db, app_env, ssm, capsys):
    ssm.put_parameter(Name="/wedding/staging/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    app_env(app_env="staging", super_admin_email=OWNER, super_admin_name="Asha Owner")
    assert ops.main(["migrate"]) == 0
    capsys.readouterr()
    return empty_db


def admins(url):
    return query(url, "SELECT name, email, role, active FROM users WHERE role = 'super_admin'")


# --- ensure-super-admin ------------------------------------------------------------------

def test_ensure_creates_the_account_from_configuration(staging_db, capsys):
    code, report = run(capsys, "ensure-super-admin")

    assert code == 0
    assert report == {"command": "ensure-super-admin", "result": "created"}
    assert admins(staging_db) == [("Asha Owner", OWNER, "super_admin", True)]


def test_ensure_is_a_no_op_the_second_time(staging_db, capsys):
    run(capsys, "ensure-super-admin")
    code, report = run(capsys, "ensure-super-admin")

    assert code == 0
    assert report == {"command": "ensure-super-admin", "result": "already-exists"}
    assert len(admins(staging_db)) == 1


def test_ensure_matches_the_email_ignoring_capitals_and_spaces(staging_db, app_env, capsys):
    run(capsys, "ensure-super-admin")
    app_env(super_admin_email="  Owner@Wedding.TEST ")

    assert run(capsys, "ensure-super-admin")[1]["result"] == "already-exists"


def test_ensure_refuses_a_different_configured_email_and_reports_no_personal_data(staging_db, app_env, capsys):
    run(capsys, "ensure-super-admin")
    app_env(super_admin_email="someone.else@wedding.test")

    code, report = run(capsys, "ensure-super-admin")

    assert code == REFUSED
    assert report["result"] == "refused"
    assert admins(staging_db) == [("Asha Owner", OWNER, "super_admin", True)]
    blob = json.dumps(report)
    for personal in (OWNER, "someone.else", "Asha", "wedding.test"):
        assert personal not in blob


def test_ensure_refuses_when_the_configured_email_already_belongs_to_someone_else(staging_db, capsys):
    query(staging_db, f"INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'Other', '{OWNER}', 'admin')")

    code, report = run(capsys, "ensure-super-admin")

    assert code == REFUSED and report["result"] == "refused"
    assert admins(staging_db) == []


@pytest.mark.parametrize("missing", ["super_admin_email", "super_admin_name"])
def test_ensure_refuses_without_configuration(staging_db, monkeypatch, capsys, missing):
    monkeypatch.delenv(missing.upper())

    code, report = run(capsys, "ensure-super-admin")

    assert code == REFUSED and report["result"] == "refused"
    assert admins(staging_db) == []


def test_ensure_refuses_a_malformed_email(staging_db, app_env, capsys):
    app_env(super_admin_email="not-an-email")

    assert run(capsys, "ensure-super-admin")[0] == REFUSED
    assert admins(staging_db) == []


def test_the_database_rejects_a_second_super_admin(staging_db, capsys):
    run(capsys, "ensure-super-admin")

    with pytest.raises(sa.exc.IntegrityError):
        query(staging_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'B', 'b@wedding.test', 'super_admin')")


def test_dev_uses_the_fixed_fake_super_admin_and_never_calls_ssm(empty_db, app_env, capsys):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0
    capsys.readouterr()

    assert run(capsys, "ensure-super-admin")[1]["result"] == "created"
    assert run(capsys, "seed")[0] == 0  # the dev seed finds the same account
    assert admins(empty_db) == [(KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "super_admin", True)]


def test_the_ops_function_handler_runs_it(staging_db):
    assert ops_lambda.handler({"command": "ensure-super-admin"}, None) == {
        "command": "ensure-super-admin", "result": "created",
    }


def test_the_ops_function_handler_fails_the_invocation_on_a_refusal(staging_db, app_env):
    ops_lambda.handler({"command": "ensure-super-admin"}, None)
    app_env(super_admin_email="someone.else@wedding.test")

    with pytest.raises(ops_lambda.OpsFailed) as failure:
        ops_lambda.handler({"command": "ensure-super-admin"}, None)

    assert json.loads(str(failure.value))["result"] == "refused"
    assert "someone.else" not in str(failure.value)


# --- startup checks ------------------------------------------------------------------------

KEY_ARNS = {"id_proofs_key_arn": "arn:aws:kms:ap-south-1:111122223333:key/a", "health_notes_key_arn": "arn:aws:kms:ap-south-1:111122223333:key/b"}

SECRET_VALUES = {
    "code_hash_key": "c" * 40, "docs_pass_key": "d" * 40, "link_hash_key": "l" * 40,
    "app_origin": "https://staging.wedding.test", "docs_origin": "https://docs.staging.wedding.test",
    "super_admin_email": OWNER, "super_admin_name": "Asha Owner",
}


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("name", sorted(SECRET_VALUES))
def test_startup_fails_when_a_sign_in_setting_is_missing(app_env, ssm, environment, name):
    app_env(app_env=environment, **{k: v for k, v in SECRET_VALUES.items() if k != name},
            private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    with pytest.raises(SettingsError) as failure:
        create_app()

    assert name.upper() in str(failure.value)
    assert not any(v in str(failure.value) for v in SECRET_VALUES.values())


@pytest.mark.parametrize("name", ["code_hash_key", "docs_pass_key", "link_hash_key"])
def test_startup_fails_when_a_key_is_too_short_without_echoing_it(app_env, ssm, name):
    app_env(app_env="production", **{**SECRET_VALUES, name: "short-secret-xyz"},
            private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    with pytest.raises(SettingsError) as failure:
        create_app()

    assert name.upper() in str(failure.value) and "32" in str(failure.value)
    assert "short-secret-xyz" not in str(failure.value)


def test_startup_fails_when_the_link_hash_key_is_the_code_hash_key(app_env, ssm):
    app_env(app_env="production", **{**SECRET_VALUES, "link_hash_key": SECRET_VALUES["code_hash_key"]},
            private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    with pytest.raises(SettingsError) as failure:
        create_app()

    assert "LINK_HASH_KEY must not be the same as CODE_HASH_KEY" in str(failure.value)
    assert SECRET_VALUES["code_hash_key"] not in str(failure.value)


def test_startup_names_every_problem_at_once(app_env, ssm):
    app_env(app_env="staging", private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    with pytest.raises(SettingsError) as failure:
        create_app()

    for name in SECRET_VALUES:
        assert name.upper() in str(failure.value)


def test_startup_reads_the_settings_from_ssm(app_env, ssm):
    for name, value in SECRET_VALUES.items():
        ssm.put_parameter(Name=f"/wedding/staging/{name.replace('_', '-')}", Value=value, Type="SecureString")
    app_env(app_env="staging", private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    assert create_app().state.settings.super_admin_email == OWNER


def test_startup_rejects_an_app_origin_that_is_not_https(app_env, ssm):
    app_env(app_env="staging", **{**SECRET_VALUES, "app_origin": "http://staging.wedding.test"},
            private_bucket="b", public_bucket="p", email_from_domain="wedding.test", email_allow_list="owner@wedding.test", **KEY_ARNS, **GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS)

    with pytest.raises(SettingsError, match="APP_ORIGIN"):
        create_app()


def test_dev_passes_with_nothing_configured_and_the_values_are_obviously_fake():
    settings = load_settings({"APP_ENV": "dev"})

    check_sign_in_secrets(settings)
    assert settings.super_admin_email == KNOWN_SEED_STAFF["email"]
    assert "dev" in settings.code_hash_key and "dev" in settings.docs_pass_key and "dev" in settings.link_hash_key


def test_dev_app_starts_without_configuration(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path))
    create_app()
