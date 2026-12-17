"""The ops entrypoint: migrate, seed and reset-and-seed, with their refusals."""

import json

import pytest

from wedding_api import ops

from conftest import query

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
    assert report == {"command": "migrate", "result": "upgraded", "from": "0001", "to": "0001"}


def test_migrate_skips_and_reports_a_revision_the_code_does_not_know(dev_db, capsys):
    # A rollback: the database was migrated by a newer Release.
    query(dev_db, "UPDATE alembic_version SET version_num = '9999'")

    code, report = run(capsys, "migrate")

    assert code == 0
    assert report == {"command": "migrate", "result": "skipped-unknown-revision", "database_revision": "9999"}
    assert query(dev_db, "SELECT version_num FROM alembic_version") == [("9999",)]
