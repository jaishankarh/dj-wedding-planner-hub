"""The two database roles (Spec 0.2, #157): the API reaches the database as `wedding_app`,
which reads and writes rows but can't change the schema; `wedding_migrator` owns `public`.

Seams: a connection as each role to a database the roles script (`api/sql/database-roles.sql`)
has prepared, and the app's start-up outside dev.
"""

import pytest
import sqlalchemy as sa

from wedding_api import ops
from wedding_api.app import create_app
from wedding_api.db import DatabaseRoleError, check_app_role

from conftest import apply_roles, query, role_url, roles_env
from staff_harness import client, clock, dev_db, make_client  # noqa: F401  (fixtures)
from test_provider_startup import AWS_SETTINGS


@pytest.fixture
def migrated(empty_db, app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path / "fakes"), **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0
    assert ops.main(["seed"]) == 0
    return empty_db


def as_app(url, sql):
    return query(role_url(url, "wedding_app"), sql)


def test_the_migrator_owns_every_table_and_the_schema(migrated):
    owners = query(migrated, "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'public'")
    assert owners == [("wedding_migrator",)]
    assert query(migrated, "SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname = 'public'") == [("wedding_migrator",)]


def test_the_app_role_reads_and_writes_rows(migrated):
    assert as_app(migrated, "SELECT count(*) > 0 FROM users") == [(True,)]
    as_app(migrated, "UPDATE environment_marker SET seeded_at = seeded_at")
    as_app(
        migrated,
        "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'Roles Test', 'roles@seed.invalid', 'admin')",
    )
    as_app(migrated, "DELETE FROM users WHERE email = 'roles@seed.invalid'")
    assert as_app(migrated, "SELECT count(*) FROM users WHERE email = 'roles@seed.invalid'") == [(0,)]


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE intruder (id int)",
        "ALTER TABLE users ADD COLUMN intruder text",
        "DROP TABLE environment_marker",
        "TRUNCATE users CASCADE",
        "CREATE SCHEMA intruder",
        "DROP SCHEMA public CASCADE",
    ],
)
def test_the_app_role_cannot_change_the_schema(migrated, statement):
    with pytest.raises(sa.exc.ProgrammingError, match="permission denied|must be owner"):
        as_app(migrated, statement)


def test_the_roles_survive_reset_and_seed(migrated):
    assert ops.main(["reset-and-seed"]) == 0

    assert as_app(migrated, "SELECT count(*) > 0 FROM users") == [(True,)]
    with pytest.raises(sa.exc.ProgrammingError, match="permission denied"):
        as_app(migrated, "CREATE TABLE intruder (id int)")


def test_the_roles_script_can_run_again(migrated):
    apply_roles(migrated)

    assert as_app(migrated, "SELECT count(*) > 0 FROM users") == [(True,)]


def test_the_api_tests_reach_the_database_as_the_app_role(client):
    with client.app.state.engine.connect() as conn:
        assert conn.execute(sa.text("SELECT current_user")).scalar() == "wedding_app"


# --- the start-up role check ----------------------------------------------------------------

def test_the_check_accepts_the_app_role(migrated):
    check_app_role(role_url(migrated, "wedding_app"))


@pytest.mark.parametrize("role", ["wedding_migrator", "postgres"])
def test_the_check_refuses_a_role_that_can_change_the_schema(migrated, role):
    with pytest.raises(DatabaseRoleError) as refusal:
        check_app_role(role_url(migrated, role))

    assert "schema" in str(refusal.value)
    assert "127.0.0.1" not in str(refusal.value)  # never the connection URL


def test_the_check_refuses_a_role_that_owns_a_table_even_without_create(migrated):
    query(  # roles are cluster-wide: another test run may have made it already
        migrated,
        "DO $$ BEGIN CREATE ROLE wedding_test_table_owner LOGIN;"
        " EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$",
    )
    query(migrated, "CREATE TABLE owned_elsewhere (id int)")
    query(migrated, "ALTER TABLE owned_elsewhere OWNER TO wedding_test_table_owner")

    with pytest.raises(DatabaseRoleError, match="owns"):
        check_app_role(role_url(migrated, "wedding_test_table_owner"))


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_the_api_refuses_to_start_outside_dev_as_an_owner_capable_role(migrated, app_env, ssm, environment, caplog):
    app_env(app_env=environment, **AWS_SETTINGS, database_url=role_url(migrated, "wedding_migrator"))

    with pytest.raises(DatabaseRoleError):
        create_app()

    assert any(r.levelname == "ERROR" and "schema" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_the_api_refuses_to_start_outside_dev_when_the_role_cannot_be_verified(app_env, ssm, environment, caplog):
    app_env(app_env=environment, **AWS_SETTINGS, database_url="postgresql://wedding_app@127.0.0.1:1/nowhere")

    with pytest.raises(DatabaseRoleError, match="could not be verified"):
        create_app()

    assert any(r.levelname == "ERROR" and "could not be verified" in r.getMessage() for r in caplog.records)
    assert "127.0.0.1" not in caplog.text  # never the connection URL


def test_the_check_fails_closed_when_the_database_is_unreachable():
    with pytest.raises(DatabaseRoleError):
        check_app_role("postgresql://wedding_app@127.0.0.1:1/nowhere")


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_the_api_starts_outside_dev_as_the_app_role(migrated, app_env, ssm, environment):
    app_env(app_env=environment, **AWS_SETTINGS, database_url=role_url(migrated, "wedding_app"))

    assert create_app().state.engine is not None


def test_dev_skips_the_check(migrated, app_env):
    app_env(database_url=migrated)  # the cluster's superuser: dev tools may connect as anyone

    assert create_app().state.engine is not None
