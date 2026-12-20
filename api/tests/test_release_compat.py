"""The release-compat check (#110): the Release in production keeps working on the candidate schema.

Seams: `find_release` (what to do, given the production base URL and its /api/health),
`migrate_candidate` (head's migrations onto the Release's database) and `smoke` (the
Release's own requests against its API on that database), each also through the CLI.
"""

import json

import pytest

from wedding_api import release_compat
from wedding_api.release_compat import CompatError, find_release
from wedding_api.db import script_directory

HEAD = script_directory().get_current_head()

SHA = "0123456789abcdef0123456789abcdef01234567"


def answering(status, body):
    calls = []

    def fetch(url):
        calls.append(url)
        return status, body

    fetch.calls = calls
    return fetch


def test_no_production_base_url_means_no_production_stack_yet_and_the_check_is_skipped():
    decision = find_release("", answering(None, None))

    assert decision["action"] == "skip"
    assert "no production stack yet" in decision["reason"]


def test_production_answering_with_its_release_means_check_that_release():
    fetch = answering(200, {"environment": "production", "release": SHA, "schema_revision": "0005", "database": "ok"})

    decision = find_release("https://wedding.example.org/", fetch)

    assert decision == {"action": "check", "release": SHA, "schema_revision": "0005"}
    assert fetch.calls == ["https://wedding.example.org/api/health"]


def test_a_production_whose_database_is_down_still_names_its_release():
    fetch = answering(503, {"environment": "production", "release": SHA, "schema_revision": None, "database": "unreachable"})

    assert find_release("https://wedding.example.org", fetch)["release"] == SHA


@pytest.mark.parametrize(
    ("status", "body", "why"),
    [
        (None, None, "no answer"),
        (404, None, "HTTP 404"),
        (200, {"environment": "production", "database": "ok"}, "no release"),
        (200, {"environment": "production", "release": "local"}, "not a commit"),
        (200, {"environment": "staging", "release": SHA}, "staging"),
    ],
    ids=["unreachable", "not-the-api", "no-release", "release-not-a-commit", "not-production"],
)
def test_a_production_base_url_that_does_not_name_a_production_release_fails_rather_than_guess(status, body, why):
    with pytest.raises(CompatError) as error:
        find_release("https://wedding.example.org", answering(status, body))

    assert why in str(error.value)
    assert "PRODUCTION_BASE_URL" in str(error.value)


# --- smoke: the Release's own requests, in-process, against the database it is given ---

from alembic import command  # noqa: E402

from conftest import HEAD, query, role_url  # noqa: E402
from wedding_api.db import alembic_config, create_engine, script_directory  # noqa: E402
from staff_harness import clock, dev_db  # noqa: E402,F401


def test_the_smoke_passes_on_the_schema_the_release_was_built_for(dev_db, capsys):
    code = release_compat.main(["smoke"])

    out = capsys.readouterr().out
    assert code == 0, out
    assert "ok   sign in as the Super Admin" in out
    assert "ok   GET /api/people" in out
    assert "release-compat smoke passed" in out


def test_the_smoke_fails_when_a_contract_migration_dropped_a_column_the_release_reads(dev_db, capsys):
    # What a contract migration shipped too early does: the Release still reads users.reports_to.
    query(dev_db, "ALTER TABLE users DROP COLUMN reports_to")

    code = release_compat.main(["smoke"])

    out = capsys.readouterr().out
    assert code == 1
    assert "FAIL GET /api/people: HTTP 500" in out
    assert "release-compat smoke FAILED" in out


# --- migrate: head's migrations onto the database the Release migrated and seeded ---


def test_migrate_brings_the_releases_database_up_to_the_candidate_schema(dev_db, capsys):
    previous = script_directory().get_revision(HEAD).down_revision  # as if the Release were one migration behind
    # What reset-and-seed does: a fresh `public` owned by the migrator, open to the app's role (#157)
    query(dev_db, "DROP SCHEMA public CASCADE; CREATE SCHEMA public AUTHORIZATION wedding_migrator; GRANT USAGE ON SCHEMA public TO PUBLIC")
    engine = create_engine(role_url(dev_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), previous)
    engine.dispose()

    code = release_compat.main(["migrate"])

    assert code == 0, capsys.readouterr().out
    assert query(dev_db, "SELECT version_num FROM alembic_version") == [(HEAD,)]


def test_migrate_fails_when_the_branch_does_not_contain_the_releases_migrations(dev_db, capsys):
    query(dev_db, "UPDATE alembic_version SET version_num = 'from-a-newer-main'")

    code = release_compat.main(["migrate"])

    out = capsys.readouterr().out
    assert code == 1
    assert "merge main" in out


# --- find, as the CI job calls it ---


def test_find_without_production_prints_skip_and_says_why_in_the_job_summary(tmp_path, capsys):
    summary = tmp_path / "summary.md"

    code = release_compat.main(["find", "--base-url", "", "--summary", str(summary)])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["action"] == "skip"
    assert "no production stack yet" in summary.read_text()


def test_find_with_production_prints_the_release_to_check(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(release_compat, "fetch_json", answering(200, {"environment": "production", "release": SHA}))
    summary = tmp_path / "summary.md"

    code = release_compat.main(["find", "--base-url", "https://wedding.example.org", "--summary", str(summary)])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["release"] == SHA
    assert SHA in summary.read_text()


def test_find_fails_by_name_when_production_does_not_say_its_release(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(release_compat, "fetch_json", answering(None, None))
    summary = tmp_path / "summary.md"

    code = release_compat.main(["find", "--base-url", "https://wedding.example.org", "--summary", str(summary)])

    assert code == 2
    assert "no answer" in json.loads(capsys.readouterr().err)["error"]
    assert "no answer" in summary.read_text()


# --- a Release from before #110 has no smoke: nothing to check until production runs #110 ---


def release_checkout(tmp_path, scripts):
    (tmp_path / "api").mkdir(parents=True)
    lines = "\n".join(f'{name} = "wedding_api.x:main"' for name in scripts)
    (tmp_path / "api" / "pyproject.toml").write_text(f'[project]\nname = "wedding-api"\n\n[project.scripts]\n{lines}\n')
    return tmp_path


def test_a_release_with_its_own_smoke_is_checked(tmp_path, capsys):
    release = release_checkout(tmp_path, ["wedding-ops", "wedding-release-compat"])

    code = release_compat.main(["inspect", "--release-dir", str(release), "--release", SHA])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["action"] == "check"


def test_a_release_that_predates_the_check_passes_without_checking_and_says_why(tmp_path, capsys):
    release = release_checkout(tmp_path / "release", ["wedding-ops"])
    summary = tmp_path / "summary.md"

    code = release_compat.main(["inspect", "--release-dir", str(release), "--release", SHA, "--summary", str(summary)])

    assert code == 0
    decision = json.loads(capsys.readouterr().out)
    assert decision["action"] == "skip"
    assert "predates #110" in decision["reason"]
    assert "Passed without checking" in summary.read_text()
    assert SHA[:7] in summary.read_text()


def test_a_release_dir_that_is_not_a_checkout_fails(tmp_path, capsys):
    code = release_compat.main(["inspect", "--release-dir", str(tmp_path), "--release", SHA])

    assert code == 2
    assert "pyproject" in json.loads(capsys.readouterr().err)["error"]
