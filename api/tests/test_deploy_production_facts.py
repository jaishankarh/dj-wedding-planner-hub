"""The production facts Deploy production gathers for the Deploy Plan (Spec 0.1, #107).

Two halves, so code that is not on main never runs where the production role can be had:
`on-main` reads GitHub's compare API in a job with no AWS role; `live` runs in the deploy
job with the workflow's own (main) tooling and asks the live stack: is the commit's
production image already in the registry, which schema revision is the database at, and
which Release is live (the deploy log's compare link starts there).
"""

import json

import pytest

from wedding_api import deploy_production_facts as facts
from wedding_api.deploy_runner import FakeCloud

CHAIN = [{"revision": "0001", "phase": "expand"}, {"revision": "0002", "phase": "contract"}]
REGISTRY = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/wedding-production-app"
URL = "https://d111.cloudfront.net"


# --- on-main -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "on_main"),
    [("identical", True), ("behind", True), ("ahead", False), ("diverged", False)],
)
def test_a_commit_is_on_main_when_main_contains_it(status, on_main):
    # compare/main...<commit>: "behind" means the commit is an ancestor of main's tip.
    assert facts.commit_on_main({"status": status}) == {"commit_on_main": on_main}


def test_on_main_reads_the_compare_api_from_a_file(tmp_path, capsys):
    compare = tmp_path / "compare.json"
    compare.write_text(json.dumps({"status": "diverged", "ahead_by": 1, "behind_by": 3}))

    assert facts.main(["on-main", str(compare)]) == 0
    assert json.loads(capsys.readouterr().out) == {"commit_on_main": False}


def test_on_main_refuses_input_that_is_not_the_compare_api(tmp_path, capsys):
    compare = tmp_path / "compare.json"
    compare.write_text(json.dumps({"message": "Not Found"}))

    assert facts.main(["on-main", str(compare)]) == 2
    assert "compare" in json.loads(capsys.readouterr().err)["error"]


# --- live --------------------------------------------------------------------------


def health(revision="0001", release="0ld0001", database="ok", status=200):
    body = {"environment": "production", "release": release, "schema_revision": revision, "database": database}
    return lambda url: (status, body) if url == f"{URL}/api/health" else (404, None)


def test_the_first_deploy_finds_no_stack_so_every_migration_is_pending():
    cloud = FakeCloud()

    live = facts.live_facts(CHAIN, "abc1234", cloud=cloud, outputs={}, fetch=health())

    assert live == {
        "production_image_exists": False,
        "pending_migrations": CHAIN,
        "database_revision_known": True,
        "database_revision": None,
        "previous_release": None,
    }


def test_a_live_stack_gives_its_revision_and_release():
    cloud = FakeCloud(registries={"wedding-production-app": REGISTRY})

    live = facts.live_facts(CHAIN, "abc1234", cloud=cloud, outputs={"url": URL}, fetch=health("0001", "0ld0001"))

    assert live["pending_migrations"] == [{"revision": "0002", "phase": "contract"}]
    assert live["database_revision_known"] is True
    assert live["previous_release"] == "0ld0001"
    assert live["production_image_exists"] is False
    # Spec 0.3 #122: the plan backs up a database with a revision before migrating it.
    assert live["database_revision"] == "0001"


def test_a_revision_the_target_does_not_know_is_a_rollback():
    live = facts.live_facts(CHAIN, "abc1234", cloud=FakeCloud(), outputs={"url": URL}, fetch=health("0009"))

    assert live["database_revision_known"] is False
    assert live["pending_migrations"] == []


def test_an_existing_production_image_for_the_commit_is_found():
    cloud = FakeCloud(registries={"wedding-production-app": REGISTRY}, images={("wedding-production-app", "abc1234")})

    live = facts.live_facts(CHAIN, "abc1234", cloud=cloud, outputs={"url": URL}, fetch=health())

    assert live["production_image_exists"] is True


def test_only_the_production_registry_is_asked_never_staging():
    cloud = FakeCloud(registries={"wedding-staging-app": "x/wedding-staging-app"}, images={("wedding-staging-app", "abc1234")})

    live = facts.live_facts(CHAIN, "abc1234", cloud=cloud, outputs={"url": URL}, fetch=health())

    assert live["production_image_exists"] is False
    assert all("wedding-staging-app" not in call for call in cloud.calls)


def test_a_reachable_database_that_was_never_migrated_is_empty_so_every_migration_is_pending():
    # The stack exists (e.g. infra applied, then the first deploy failed before `migrate`).
    live = facts.live_facts(CHAIN, "abc1234", cloud=FakeCloud(), outputs={"url": URL}, fetch=health(revision=None))

    assert live["pending_migrations"] == CHAIN
    assert live["database_revision_known"] is True
    assert live["previous_release"] == "0ld0001"
    assert live["database_revision"] is None  # nothing to back up


@pytest.mark.parametrize(
    "fetch",
    [
        health(revision=None, database="unreachable", status=503),
        lambda url: (None, None),  # nothing answered
        lambda url: (200, None),  # not JSON
        health(revision=None, database="unreachable"),  # says 200, but not that the database answered
        lambda url: (200, {"environment": "production", "release": "0ld0001", "schema_revision": None}),
    ],
    ids=["database down", "no answer", "not json", "database not ok", "database not said"],
)
def test_a_live_stack_that_cannot_say_its_revision_stops_the_facts(fetch):
    # Guessing would skip migrations, or miss a contract migration in the Change Freeze.
    with pytest.raises(facts.FactsError, match="schema revision"):
        facts.live_facts(CHAIN, "abc1234", cloud=FakeCloud(), outputs={"url": URL}, fetch=fetch)


def test_stack_outputs_come_from_tofu_in_the_production_root(tmp_path):
    calls = []

    def commands(argv, cwd, *, stdin=None, capture=False):
        calls.append(argv)
        return json.dumps({"stack": {"value": {"url": URL}}}) if capture else None

    outputs = facts.stack_outputs(tmp_path / "infra", "state-bucket", commands)

    assert outputs == {"url": URL}
    assert calls == [
        ["tofu", f"-chdir={tmp_path / 'infra' / 'production'}", "init", "-input=false", "-backend-config=bucket=state-bucket"],
        ["tofu", f"-chdir={tmp_path / 'infra' / 'production'}", "output", "-json"],
    ]


def test_an_empty_state_has_no_outputs(tmp_path):
    def commands(argv, cwd, *, stdin=None, capture=False):
        return "{}" if capture else None

    assert facts.stack_outputs(tmp_path, "state-bucket", commands) == {}


def test_live_needs_the_state_bucket(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("TOFU_STATE_BUCKET", raising=False)
    chain = tmp_path / "chain.json"
    chain.write_text(json.dumps({"migrations": CHAIN}))

    assert facts.main(["live", "--migrations", str(chain), "--commit", "abc1234"]) == 2
    assert "state bucket" in json.loads(capsys.readouterr().err)["error"]
