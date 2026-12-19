"""Migration facts for the Deploy Plan (Spec 0.1, #70).

A deploy runner has no database credentials (ADR-020), so it learns the deployed
stack's schema revision from the stack itself (/api/health) and works out the two
migration facts the Deploy Plan needs from the migration scripts of the code it is
about to deploy: which migrations are pending, and whether the stack's revision is
one this code knows (if not, the deploy is a rollback and skips migrations).
"""

import json
import textwrap

from wedding_api import deploy_facts
from wedding_api.db import MIGRATIONS_DIR


def scripts(tmp_path, *phases):
    """A migration chain 0001 -> 0002 -> ... with the given phase (None = no phase)."""
    (tmp_path / "versions").mkdir()
    (tmp_path / "script.py.mako").write_text((MIGRATIONS_DIR / "script.py.mako").read_text())
    (tmp_path / "env.py").write_text("")
    for i, phase in enumerate(phases, start=1):
        down = repr(f"{i - 1:04d}") if i > 1 else "None"
        body = f'revision = "{i:04d}"\ndown_revision = {down}\n'
        if phase:
            body += f'phase = "{phase}"\n'
        body += textwrap.dedent("def upgrade(app_env): pass\n")
        (tmp_path / "versions" / f"{i:04d}_x.py").write_text(body)
    return tmp_path


def test_an_up_to_date_database_has_nothing_pending(tmp_path):
    chain = scripts(tmp_path, "expand", "expand")

    assert deploy_facts.migration_facts("0002", chain) == {
        "pending_migrations": [],
        "database_revision_known": True,
    }


def test_pending_migrations_are_listed_oldest_first_with_their_phase(tmp_path):
    chain = scripts(tmp_path, "expand", "expand", "contract")

    facts = deploy_facts.migration_facts("0001", chain)

    assert facts["pending_migrations"] == [
        {"revision": "0002", "phase": "expand"},
        {"revision": "0003", "phase": "contract"},
    ]
    assert facts["database_revision_known"] is True


def test_an_empty_database_has_every_migration_pending(tmp_path):
    chain = scripts(tmp_path, "expand", "expand")

    for empty in (None, "", "none"):
        facts = deploy_facts.migration_facts(empty, chain)
        assert [m["revision"] for m in facts["pending_migrations"]] == ["0001", "0002"]
        assert facts["database_revision_known"] is True


def test_a_revision_the_code_does_not_know_is_a_rollback_with_nothing_pending(tmp_path):
    chain = scripts(tmp_path, "expand")

    assert deploy_facts.migration_facts("0007", chain) == {
        "pending_migrations": [],
        "database_revision_known": False,
    }


def test_a_pending_migration_without_a_phase_is_reported_with_no_phase(tmp_path):
    # The Deploy Plan treats anything but "expand" as contract during a Change Freeze.
    chain = scripts(tmp_path, "expand", None)

    facts = deploy_facts.migration_facts("0001", chain)

    assert facts["pending_migrations"] == [{"revision": "0002", "phase": None}]


def test_the_repos_own_migrations_work_with_the_real_script_location():
    facts = deploy_facts.migration_facts(None)

    assert facts["database_revision_known"] is True
    assert facts["pending_migrations"][0] == {"revision": "0001", "phase": "expand"}


def test_the_command_prints_the_facts_as_json(tmp_path, capsys):
    chain = scripts(tmp_path, "expand", "contract")

    code = deploy_facts.main(["--current-revision", "0001", "--script-location", str(chain)])

    assert code == 0
    assert json.loads(capsys.readouterr().out) == {
        "pending_migrations": [{"revision": "0002", "phase": "contract"}],
        "database_revision_known": True,
    }


def test_the_command_treats_a_missing_revision_as_an_empty_database(tmp_path, capsys):
    chain = scripts(tmp_path, "expand")

    assert deploy_facts.main(["--script-location", str(chain)]) == 0
    assert json.loads(capsys.readouterr().out)["pending_migrations"] == [{"revision": "0001", "phase": "expand"}]


# #107: Deploy production reads the target's chain in a job that holds no AWS role, then
# works out the facts beside the live revision in the job that does.


def test_the_chain_lists_every_migration_oldest_first_with_its_phase(tmp_path, capsys):
    chain = scripts(tmp_path, "expand", None, "contract")

    assert deploy_facts.main(["--chain", "--script-location", str(chain)]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "migrations": [
            {"revision": "0001", "phase": "expand"},
            {"revision": "0002", "phase": None},
            {"revision": "0003", "phase": "contract"},
        ]
    }


def test_facts_from_a_chain_match_the_facts_from_the_scripts(tmp_path):
    location = scripts(tmp_path, "expand", "expand", "contract")
    chain = deploy_facts.migration_chain(location)

    for current in (None, "", "none", "base", "0001", "0003", "0007"):
        assert deploy_facts.facts_from_chain(chain, current) == deploy_facts.migration_facts(current, location), current


def test_facts_from_a_chain_name_the_pending_ones():
    chain = [{"revision": "0001", "phase": "expand"}, {"revision": "0002", "phase": "contract"}]

    assert deploy_facts.facts_from_chain(chain, "0001") == {
        "pending_migrations": [{"revision": "0002", "phase": "contract"}],
        "database_revision_known": True,
    }
    assert deploy_facts.facts_from_chain(chain, "0009") == {"pending_migrations": [], "database_revision_known": False}
