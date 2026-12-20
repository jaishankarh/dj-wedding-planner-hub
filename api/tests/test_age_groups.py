"""Age Group (Spec 2.1, #140): the pure function and the first Ceremony date provider."""

from datetime import date

import pytest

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


def test_the_first_ceremony_date_is_today_until_ceremonies_exist():
    today = date(2027, 1, 4)
    assert first_ceremony_date(None, today) == today
