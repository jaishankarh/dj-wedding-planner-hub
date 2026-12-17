"""Migration rules (ADR-020): forward-only, each revision labelled expand or contract,
and the chain upgrades cleanly from an empty database."""

import textwrap

from wedding_api import ops
from wedding_api.db import MIGRATIONS_DIR
from wedding_api.migration_rules import check_revisions

from conftest import query


def test_every_revision_in_the_repo_follows_the_rules():
    assert check_revisions(MIGRATIONS_DIR) == []


def _scripts(tmp_path, *bodies):
    (tmp_path / "versions").mkdir()
    (tmp_path / "script.py.mako").write_text((MIGRATIONS_DIR / "script.py.mako").read_text())
    (tmp_path / "env.py").write_text("")
    for i, body in enumerate(bodies, start=1):
        down = repr(f"{i - 1:04d}") if i > 1 else "None"
        header = f'revision = "{i:04d}"\ndown_revision = {down}\n'
        (tmp_path / "versions" / f"{i:04d}_x.py").write_text(header + textwrap.dedent(body))
    return tmp_path


def test_a_revision_that_defines_a_downgrade_is_reported(tmp_path):
    scripts = _scripts(
        tmp_path,
        """
        phase = "expand"
        def upgrade(app_env): pass
        def downgrade(): pass
        """,
    )
    assert check_revisions(scripts) == ["0001: defines downgrade(); migrations are forward-only"]


def test_a_revision_without_an_expand_or_contract_phase_is_reported(tmp_path):
    scripts = _scripts(
        tmp_path,
        """
        phase = "expand"
        def upgrade(app_env): pass
        """,
        """
        def upgrade(app_env): pass
        """,
        """
        phase = "migrate"
        def upgrade(app_env): pass
        """,
    )
    assert check_revisions(scripts) == [
        "0002: phase must be 'expand' or 'contract'",
        "0003: phase must be 'expand' or 'contract'",
    ]


def test_upgrade_from_empty_reaches_head_and_writes_the_environment_marker(empty_db, app_env):
    app_env(app_env="dev", database_url=empty_db)

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT version_num FROM alembic_version") == [("0001",)]
    assert query(empty_db, "SELECT environment FROM environment_marker") == [("dev",)]
