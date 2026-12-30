"""Age Group (Spec 2.1, #140): the pure function and the first Ceremony date provider."""

from datetime import date

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import dev_db  # noqa: F401
from wedding_api.age_groups import age_group, age_on, first_ceremony_date

EDGES = {"child_from": 5, "teen_from": 13, "adult_from": 18}
REF = date(2027, 3, 10)


@pytest.mark.parametrize(
    "age, group",
    [(0, "infant"), (4, "infant"), (5, "child"), (12, "child"), (13, "teen"), (17, "teen"), (18, "adult"), (120, "adult")],
)
def test_a_stated_age_is_the_age_on_the_reference_date_at_every_band_edge(age, group):
    assert age_group(EDGES, None, age, REF) == group
    assert age_group(EDGES, None, age, date(2031, 1, 1)) == group  # a stated age doesn't age with the date


@pytest.mark.parametrize(
    "birth, group",
    [
        (date(2027, 3, 10), "infant"),  # born on the reference date
        (date(2022, 3, 11), "infant"),  # turns 5 the day after
        (date(2022, 3, 10), "child"),  # turns 5 on the reference date
        (date(2014, 3, 11), "child"),
        (date(2014, 3, 10), "teen"),
        (date(2009, 3, 11), "teen"),
        (date(2009, 3, 10), "adult"),
    ],
)
def test_a_birth_date_is_aged_to_the_reference_date_at_every_band_edge(birth, group):
    assert age_group(EDGES, birth, None, REF) == group


def test_the_same_birth_date_moves_group_with_the_reference_date():
    birth = date(2014, 6, 1)  # 12 on 2027-03-10, 13 by the first Ceremony in July
    assert age_group(EDGES, birth, None, date(2027, 3, 10)) == "child"
    assert age_group(EDGES, birth, None, date(2027, 7, 1)) == "teen"


def test_a_leap_day_birthday_counts_from_the_first_of_march_in_other_years():
    assert age_on(date(2012, 2, 29), None, date(2030, 2, 28)) == 17
    assert age_on(date(2012, 2, 29), None, date(2030, 3, 1)) == 18


def test_neither_is_an_adult():
    assert age_group(EDGES, None, None, REF) == "adult"


def test_other_band_edges_change_the_groups():
    assert age_group({"child_from": 3, "teen_from": 10, "adult_from": 16}, None, 16, REF) == "adult"
    assert age_group({"child_from": 3, "teen_from": 10, "adult_from": 16}, None, 15, REF) == "teen"


TODAY = date(2027, 1, 4)


def engine_of(url):
    from wedding_api.db import create_engine

    return create_engine(url)


def test_the_reference_date_is_the_first_ceremonys_date_from_spec_3_1(dev_db):
    engine = engine_of(dev_db)
    with engine.connect() as conn:
        assert first_ceremony_date(conn, TODAY) == date(2027, 2, 13)  # the seed's C
    query(dev_db, "UPDATE ceremonies SET date = '2027-04-01' WHERE date = '2027-02-13'")
    with engine.connect() as conn:
        assert first_ceremony_date(conn, TODAY) == min(
            r[0] for r in conn.execute(sa.text("SELECT date FROM ceremonies WHERE date IS NOT NULL AND removed_at IS NULL"))
        )
    engine.dispose()


def test_a_removed_ceremony_does_not_set_the_reference_date(dev_db):
    query(dev_db, "UPDATE ceremonies SET removed_at = now(), removed_by = created_by WHERE date = '2027-02-13'")
    engine = engine_of(dev_db)
    with engine.connect() as conn:
        assert first_ceremony_date(conn, TODAY) > date(2027, 2, 13)
    engine.dispose()


def test_with_no_ceremony_or_only_date_to_be_announced_the_reference_date_is_today(dev_db):
    engine = engine_of(dev_db)
    query(dev_db, "UPDATE ceremonies SET date = NULL, start_time = NULL")  # every Ceremony Date to be announced
    with engine.connect() as conn:
        assert first_ceremony_date(conn, TODAY) == TODAY
    query(dev_db, "DELETE FROM schedule_changes")
    query(dev_db, "DELETE FROM ceremony_external_links")  # Spec 3.2 seeds rows that refer to Ceremonies
    query(dev_db, "DELETE FROM ceremony_assets")
    for table in ("invitation_exclusions", "invitation_reviews", "individual_invitations", "household_invitations"):  # Spec 3.3
        query(dev_db, f"DELETE FROM {table}")
    query(dev_db, "DELETE FROM hot_periods WHERE ceremony_id IS NOT NULL")  # Ceremony days' Hot Periods (#193)
    query(dev_db, "DELETE FROM attendance")  # Spec 4.3's seeded answers
    query(dev_db, "DELETE FROM transfer_needs")  # and seeded local rides (#202)
    query(dev_db, "DELETE FROM dispatch_ceremonies")  # Spec 4.4's seeded Dispatches
    query(dev_db, "DELETE FROM headcount_items")  # Spec 6c.1's seeded Items
    query(dev_db, "DELETE FROM vendor_ceremonies")  # Spec 6c.1's seeded Vendor links
    query(dev_db, "DELETE FROM ceremonies")
    with engine.connect() as conn:
        assert first_ceremony_date(conn, TODAY) == TODAY
    engine.dispose()


def test_a_stated_age_group_follows_the_first_ceremony_date_when_a_ceremony_moves(dev_db):
    """A birth date that is a Child on today but a Teen by the first Ceremony."""
    engine = engine_of(dev_db)
    birth = date(2014, 6, 1)  # 12 on 2027-01-04, 13 on 2027-06-01 or later
    query(dev_db, "UPDATE ceremonies SET date = '2027-07-01' WHERE date IS NOT NULL")
    with engine.connect() as conn:
        on = first_ceremony_date(conn, TODAY)
        assert on == date(2027, 7, 1)
        assert age_group(EDGES, birth, None, on) == "teen"
    query(dev_db, "UPDATE ceremonies SET date = NULL, start_time = NULL")
    with engine.connect() as conn:
        assert age_group(EDGES, birth, None, first_ceremony_date(conn, TODAY)) == "child"
    engine.dispose()
