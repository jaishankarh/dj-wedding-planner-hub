"""The ops entrypoint: migrate, seed and reset-and-seed, with their refusals."""

import json

import pytest

from wedding_api import ops

from conftest import query
from wedding_api.db import script_directory

HEAD = script_directory().get_current_head()

REFUSED = 2


def run(capsys, *argv):
    code = ops.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


@pytest.fixture
def dev_db(empty_db, app_env):
    app_env(app_env="dev", database_url=empty_db)
    assert ops.main(["migrate"]) == 0
    return empty_db


def test_migrate_at_head_changes_nothing(dev_db, capsys):
    code, report = run(capsys, "migrate")
    assert code == 0
    assert report == {"command": "migrate", "result": "up-to-date", "from": HEAD, "to": HEAD}


def test_migrate_skips_and_reports_a_revision_the_code_does_not_know(dev_db, capsys):
    # A rollback: the database was migrated by a newer Release.
    query(dev_db, "UPDATE alembic_version SET version_num = '9999'")

    code, report = run(capsys, "migrate")

    assert code == 0
    assert report == {"command": "migrate", "result": "skipped-unknown-revision", "database_revision": "9999"}
    assert query(dev_db, "SELECT version_num FROM alembic_version") == [("9999",)]


def test_seed_is_idempotent(dev_db, capsys):
    assert run(capsys, "seed") == (0, {"command": "seed", "result": "seeded", "environment": "dev"})
    assert run(capsys, "seed") == (0, {"command": "seed", "result": "already-seeded", "environment": "dev"})
    assert query(dev_db, "SELECT environment FROM environment_marker") == [("dev",)]


def _ssm_database(ssm, env, url):
    ssm.put_parameter(Name=f"/wedding/{env}/migrator-database-url", Value=url, Type="SecureString")


def test_seed_refuses_in_production(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "production", empty_db)
    app_env(app_env="production")
    assert run(capsys, "migrate")[0] == 0

    code, report = run(capsys, "seed")

    assert code == REFUSED
    assert report["result"] == "refused"
    assert query(empty_db, "SELECT seeded_at FROM environment_marker") == [(None,)]


def test_seed_refuses_when_the_marker_names_another_environment(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "production", empty_db)
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="production")
    assert run(capsys, "migrate")[0] == 0
    app_env(app_env="staging")

    code, report = run(capsys, "seed")

    assert code == REFUSED
    assert report["result"] == "refused"


def test_reset_and_seed_rebuilds_a_dev_database(dev_db, capsys):
    query(dev_db, "CREATE TABLE leftover (id int)")

    code, report = run(capsys, "reset-and-seed")

    assert code == 0
    assert report == {"command": "reset-and-seed", "result": "seeded", "environment": "dev", "schema_revision": HEAD}
    assert query(dev_db, "SELECT to_regclass('public.leftover')") == [(None,)]
    assert query(dev_db, "SELECT environment, seeded_at IS NOT NULL FROM environment_marker") == [("dev", True)]


def test_reset_and_seed_works_on_staging(empty_db, app_env, ssm, capsys, monkeypatch):
    monkeypatch.setenv("FAMILY_MAILBOX", "family@example.org")
    monkeypatch.setenv("EMAIL_ALLOW_LIST", "family@example.org")
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="staging")
    assert run(capsys, "migrate")[0] == 0

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["environment"]) == (0, "staging")


def test_reset_and_seed_sets_up_a_brand_new_staging_database(empty_db, app_env, ssm, capsys, monkeypatch):
    # The first staging deploy meets a new Supabase database: no tables, so no marker yet.
    # Nothing there can be lost, so it migrates (writing the staging marker) and seeds.
    monkeypatch.setenv("FAMILY_MAILBOX", "family@example.org")
    monkeypatch.setenv("EMAIL_ALLOW_LIST", "family@example.org")
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="staging")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"], report["environment"]) == (0, "seeded", "staging")
    assert query(empty_db, "SELECT environment, seeded_at IS NOT NULL FROM environment_marker") == [("staging", True)]


def test_reset_and_seed_refuses_a_database_with_anything_but_no_marker(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="staging")
    query(empty_db, "CREATE FUNCTION precious() RETURNS int LANGUAGE sql AS 'SELECT 1'")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(empty_db, "SELECT count(*) FROM pg_proc WHERE proname = 'precious'") == [(1,)]


def test_reset_and_seed_never_sets_up_a_brand_new_production_database(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "production", empty_db)
    app_env(app_env="production")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(empty_db, "SELECT to_regclass('public.environment_marker')::text") == [(None,)]


def test_reset_and_seed_refuses_when_app_env_is_production(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "production", empty_db)
    app_env(app_env="production")
    assert run(capsys, "migrate")[0] == 0
    query(empty_db, "CREATE TABLE precious (id int)")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(empty_db, "SELECT to_regclass('public.precious')::text") == [("precious",)]


def test_reset_and_seed_refuses_when_the_marker_says_production(empty_db, app_env, ssm, capsys):
    # e.g. staging's ops function pointed at the production database by mistake
    _ssm_database(ssm, "production", empty_db)
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="production")
    assert run(capsys, "migrate")[0] == 0
    app_env(app_env="staging")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(empty_db, "SELECT environment FROM environment_marker") == [("production",)]


def test_reset_and_seed_refuses_when_there_is_no_marker(empty_db, app_env, capsys):
    app_env(app_env="dev", database_url=empty_db)
    query(empty_db, "CREATE TABLE precious (id int)")

    code, report = run(capsys, "reset-and-seed")

    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(empty_db, "SELECT to_regclass('public.precious')::text") == [("precious",)]


def test_unknown_command_is_rejected(app_env, capsys):
    app_env(app_env="dev", database_url="postgresql://postgres@127.0.0.1:1/x")
    with pytest.raises(SystemExit):
        ops.main(["drop-everything"])


def test_dev_seed_creates_the_known_super_admin_once(dev_db, capsys):
    from wedding_api.seed_data import KNOWN_SEED_STAFF, staff_id

    run(capsys, "seed")
    run(capsys, "seed")

    assert query(
        dev_db, "SELECT id::text, name, email, role, active FROM users WHERE role = 'super_admin'"
    ) == [(str(staff_id("super-admin")), KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], "super_admin", True)]
    assert KNOWN_SEED_STAFF["email"].endswith(".invalid")
