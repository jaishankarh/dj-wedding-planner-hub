"""The ops entrypoint: migrate, seed and reset-and-seed, with their refusals."""

import json

import pytest

from wedding_api import ops

from conftest import HEAD, query, role_url, roles_env

REFUSED = 2


def run(capsys, *argv):
    code = ops.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


@pytest.fixture
def dev_db(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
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
    ssm.put_parameter(Name=f"/wedding/{env}/migrator-database-url", Value=role_url(url, "wedding_migrator"), Type="SecureString")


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
    app_env(app_env="dev", **roles_env(empty_db))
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


# --- issue-link (Spec 0.2, #155): a working Magic Link for a seed Household, dev only ---------


def _get_link(token):
    from fastapi.testclient import TestClient

    from wedding_api.app import create_app

    with TestClient(create_app(), base_url="https://testserver") as client:
        return client.get("/api/link", headers={"X-Link-Token": token})


def test_issue_link_prints_a_working_household_link_in_dev(dev_db, capsys, tmp_path, monkeypatch):
    import re

    from wedding_api import logs

    monkeypatch.setenv("FAKE_PROVIDER_DIR", str(tmp_path))
    with logs.capture() as lines:
        code, report = run(capsys, "issue-link", "--household", "household-001")

    assert code == 0
    assert report["command"] == "issue-link" and report["result"] == "issued" and report["kind"] == "household"
    match = re.fullmatch(r"http://127\.0\.0\.1:5173/h#([A-Za-z0-9_-]{22})", report["link"])
    assert match, report["link"]
    token = match.group(1)
    assert _get_link(token).json() == {"kind": "household"}
    assert token not in json.dumps(lines)  # only standard output carries it, never a log line


def test_issue_link_for_a_guest_gives_a_guest_link_and_running_it_again_replaces_the_link(dev_db, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_PROVIDER_DIR", str(tmp_path))
    first = run(capsys, "issue-link", "--household", "household-002", "--guest", "guest-002-1")[1]
    second = run(capsys, "issue-link", "--household", "household-002", "--guest", "guest-002-1")[1]

    assert second["kind"] == "guest" and "/g#" in second["link"]
    assert _get_link(second["link"].split("#")[1]).json() == {"kind": "guest"}
    assert _get_link(first["link"].split("#")[1]).status_code == 404


def test_issue_link_uses_the_app_origin_when_set(dev_db, capsys, monkeypatch):
    monkeypatch.setenv("APP_ORIGIN", "http://127.0.0.1:5179/")

    assert run(capsys, "issue-link", "--household", "household-001")[1]["link"].startswith("http://127.0.0.1:5179/h#")


@pytest.mark.parametrize(
    "args",
    [["--household", "household-999"], ["--household", "household-001", "--guest", "guest-002-1"], ["--household", "no-such"]],
)
def test_issue_link_refuses_an_unknown_household_or_a_guest_of_another_household(dev_db, capsys, args):
    code, report = run(capsys, "issue-link", *args)

    assert code == REFUSED and report["result"] == "refused"
    assert query(dev_db, "SELECT count(*) FROM magic_links") == [(0,)]


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_issue_link_refuses_outside_dev(empty_db, app_env, ssm, capsys, environment):
    _ssm_database(ssm, environment, empty_db)
    app_env(app_env=environment)
    assert run(capsys, "migrate")[0] == 0

    code, report = run(capsys, "issue-link", "--household", "household-001")

    assert code == REFUSED and report["result"] == "refused" and "link" not in report
    assert query(empty_db, "SELECT count(*) FROM magic_links") == [(0,)]


def test_issue_link_refuses_when_the_marker_is_not_dev(empty_db, app_env, ssm, capsys):
    _ssm_database(ssm, "staging", empty_db)
    app_env(app_env="staging")
    assert run(capsys, "migrate")[0] == 0
    app_env(app_env="dev", **roles_env(empty_db))

    code, report = run(capsys, "issue-link", "--household", "household-001")

    assert code == REFUSED and "link" not in report


def test_the_ops_function_does_not_offer_issue_link(app_env):
    from wedding_api import ops_lambda

    app_env(app_env="dev", database_url="postgresql://postgres@127.0.0.1:1/x")
    with pytest.raises(ops_lambda.OpsFailed, match="unknown-command"):
        ops_lambda.handler({"command": "issue-link", "household": "household-001"})


def test_expire_imports_sweeps_old_previews_on_its_own_and_reports_a_count_only(dev_db, capsys):
    assert run(capsys, "seed")[0] == 0
    user = query(dev_db, "SELECT id FROM users LIMIT 1")[0][0]
    for name, expires in (("old", "now() - interval '1 hour'"), ("fresh", "now() + interval '1 hour'")):
        query(
            dev_db,
            "INSERT INTO import_batches (id, uploaded_by, file_kind, status, summary, mapped, created_at, expires_at)"
            f" VALUES (gen_random_uuid(), '{user}', 'csv', 'previewed', '{{}}', '{{\"numbers\": [2], \"rows\": [{{\"guest_name\": \"{name}\"}}]}}', now(), {expires})",
        )
    query(dev_db, "INSERT INTO import_batch_rows (batch_id, seq, action, payload) SELECT id, 0, 'create', '{}' FROM import_batches")

    code, report = run(capsys, "expire-imports")

    assert (code, report) == (0, {"command": "expire-imports", "result": "swept", "expired": 1})
    assert query(dev_db, "SELECT status, mapped IS NULL FROM import_batches ORDER BY status") == [("expired", True), ("previewed", False)]
    assert query(dev_db, "SELECT count(*) FROM import_batch_rows") == [(1,)]
    assert run(capsys, "expire-imports")[1]["expired"] == 0  # safe to run again
