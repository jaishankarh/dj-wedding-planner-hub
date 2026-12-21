"""Purging every Health Note (Spec 2.4, #156): for Spec 9.1's purge with ID Proofs after the wedding.
`wedding-ops purge-health-notes` deletes every note, marks every Consent withdrawn by purge, is safe to
run twice and refuses in production without the Super Admin's explicit confirmation."""

import pytest

from staff_harness import clock, dev_db  # noqa: F401
from wedding_api import ops
from wedding_api.db import create_engine
from wedding_api.seed import Refused

from conftest import query, role_url


def test_purge_leaves_no_notes_marks_every_consent_purged_and_is_safe_to_run_twice(dev_db):
    assert query(dev_db, "SELECT count(*) FROM health_notes") != [(0,)]  # the seed's notes
    views = query(dev_db, "SELECT count(*) FROM health_note_views")

    assert ops.main(["purge-health-notes"]) == 0
    assert ops.main(["purge-health-notes"]) == 0

    assert query(dev_db, "SELECT count(*) FROM health_notes") == [(0,)]
    assert query(dev_db, "SELECT DISTINCT withdrawn_how FROM consents WHERE kind = 'health_note'") == [("purged",)]
    assert query(dev_db, "SELECT count(*) FROM health_note_views") == views  # evidence of access is kept


def test_purge_reports_how_many_it_deleted(dev_db):
    engine = create_engine(role_url(dev_db, "wedding_migrator"))
    try:
        first = ops.purge_health_notes(engine, "dev")
        second = ops.purge_health_notes(engine, "dev")
    finally:
        engine.dispose()
    assert first["result"] == "purged" and first["count"] >= 1
    assert second["count"] == 0


def test_purge_refuses_in_production_without_the_super_admins_confirmation(dev_db):
    engine = create_engine(role_url(dev_db, "wedding_migrator"))
    try:
        with pytest.raises(Refused):
            ops.purge_health_notes(engine, "production")
        assert query(dev_db, "SELECT count(*) FROM health_notes") != [(0,)]
        assert ops.purge_health_notes(engine, "production", confirm=True)["result"] == "purged"
    finally:
        engine.dispose()
    assert query(dev_db, "SELECT count(*) FROM health_notes") == [(0,)]
