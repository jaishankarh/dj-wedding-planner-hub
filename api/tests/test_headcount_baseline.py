"""The rules baseline behind Expected (Spec 6c.1, #304): pure functions over `InvitedGuest`s, so each rule, the
blend threshold and the rounding are table-driven here. Chances are worked out by hand in each case."""

import uuid
from fractions import Fraction

import pytest

from wedding_api.headcounts import InvitedGuest, Rates, baseline, tally

CITY = "Bengaluru"
INVITER = uuid.UUID(int=901)
OTHER = uuid.UUID(int=902)
RATES = Rates()  # answered elsewhere 90, local silent 60, out-of-town silent 35
_next = iter(range(1, 10_000))


def guest(household, answer=None, *, side="bride", home_city=None, elsewhere=(), proposer=INVITER, circles=None, age="adult", diet="veg", needs=()):
    return InvitedGuest(
        guest_id=uuid.UUID(int=next(_next)), household_id=uuid.UUID(int=household), side=side, diet=diet,
        food_needs=tuple(needs), age_group=age, answer=answer, household_side=side, home_city=home_city,
        elsewhere=frozenset(elsewhere), proposer_id=proposer,
        circles=frozenset([proposer] if circles is None else circles),
    )


def answered_households(attending, declined, start=100, **kwargs):
    """One single-Guest Household per answer."""
    answers = ["attending"] * attending + ["not_attending"] * declined
    return [guest(start + n, a, **kwargs) for n, a in enumerate(answers)]


@pytest.mark.parametrize(
    "about, rule, chance",
    [
        ({"elsewhere": {"attending"}}, "answered_elsewhere", "0.9"),
        ({"elsewhere": {"attending"}, "home_city": "Bengaluru"}, "answered_elsewhere", "0.9"),  # beats local
        ({"elsewhere": {"attending", "not_attending"}}, "answered_elsewhere", "0.9"),
        ({"elsewhere": {"not_attending"}}, "out_of_town_silent", "0.35"),  # only an attending answer counts
        ({"elsewhere": {"not_attending"}, "home_city": "bengaluru"}, "local_silent", "0.6"),
        ({"home_city": "Bengaluru"}, "local_silent", "0.6"),
        ({"home_city": "  BENGALURU "}, "local_silent", "0.6"),  # case-insensitive
        ({"home_city": "Mysuru"}, "out_of_town_silent", "0.35"),
        ({"home_city": None}, "out_of_town_silent", "0.35"),
        ({"home_city": ""}, "out_of_town_silent", "0.35"),
    ],
)
def test_each_unanswered_guest_gets_the_rate_of_their_households_rule(about, rule, chance):
    someone = guest(1, **about)
    found = baseline([someone], RATES, CITY)[someone.guest_id]
    assert (found.rule, found.chance, found.blended) == (rule, Fraction(chance), False)


def test_the_rates_are_the_ones_given():
    someone = guest(1, home_city=CITY)
    assert baseline([someone], Rates(local_silent=15), CITY)[someone.guest_id].chance == Fraction("0.15")


def test_only_unanswered_guests_get_a_chance():
    guests = [guest(1, "attending"), guest(2, "not_attending"), guest(3)]
    assert list(baseline(guests, RATES, CITY)) == [guests[2].guest_id]


@pytest.mark.parametrize(
    "others, chance, blended",
    [
        # 4 answered Households: below the threshold, so the rate alone
        (answered_households(4, 0), "0.35", False),
        # 5: the average of 35% and the turnout of 4 in 5
        (answered_households(4, 1), "0.575", True),
        # turnout is over Guests of those Households: 8 of 10 here
        (answered_households(3, 2) + [guest(100 + n, "attending") for n in range(5)], "0.575", True),
        # of another Side, or not in the Proposer's Circle: they don't count
        (answered_households(5, 0, side="groom"), "0.35", False),
        (answered_households(5, 0, proposer=OTHER), "0.35", False),
        # someone else's Household added to the Proposer's Circle does count
        (answered_households(5, 0, proposer=OTHER, circles=[OTHER, INVITER]), "0.675", True),
        # a Household with any Guest still unanswered has not answered
        (answered_households(5, 0) + [guest(100)], "0.35", False),
    ],
)
def test_turnout_blends_in_once_five_households_of_the_side_and_circle_have_answered(others, chance, blended):
    someone = guest(1)
    found = baseline([someone, *others], RATES, CITY)[someone.guest_id]
    assert (found.chance, found.blended) == (Fraction(chance), blended)


def test_a_household_with_no_proposer_is_never_blended():
    someone = guest(1, proposer=None, circles=[])
    found = baseline([someone, *answered_households(5, 0)], RATES, CITY)[someone.guest_id]
    assert (found.chance, found.blended) == (Fraction("0.35"), False)


@pytest.mark.parametrize(
    "unanswered, rate, confirmed, expected",
    [
        (1, 35, 0, 1),  # 0.35 rounds up
        (10, 60, 0, 6),  # exactly 6: not 7 from binary arithmetic
        (20, 35, 2, 9),  # 2 + 7.0
        (3, 90, 1, 4),  # 1 + 2.7
        (3, 0, 1, 1),
        (3, 100, 1, 4),
    ],
)
def test_expected_is_confirmed_plus_the_chances_rounded_up(unanswered, rate, confirmed, expected):
    guests = [guest(1, "attending") for _ in range(confirmed)] + [guest(2) for _ in range(unanswered)]
    assert tally(guests, "seats", False, CITY, Rates(out_of_town_silent=rate))["expected"] == expected


def test_a_tie_goes_to_the_first_part_and_infants_are_apart():
    guests = [
        guest(1, "attending", diet="jain"),
        guest(2, diet="veg", needs=["vegan"]),
        guest(2, diet="non_veg", side="groom", age="child"),
        guest(3, age="infant"),
    ]
    found = tally(guests, "meals", False, CITY, RATES)
    assert found["expected"] == 2  # 1 + 0.35 + 0.35
    assert {k: v["expected"] for k, v in found["by_diet"].items()} == {"veg": 1, "non_veg": 0, "jain": 1}
    assert found["by_food_need"]["vegan"]["expected"] == 1
    assert {k: v["expected"] for k, v in found["by_side"].items()} == {"bride": 2, "groom": 0}
    assert {k: v["expected"] for k, v in found["plates"].items()} == {"adult": 2, "child": 0, "infant": 1}


def test_the_explanation_lists_each_groups_households_guests_rate_and_contribution():
    guests = [
        guest(1, "attending"),
        guest(2, elsewhere={"attending"}), guest(2, elsewhere={"attending"}),
        guest(3, home_city=CITY),
        guest(4), guest(5),
        guest(5, age="infant"),  # no plate, so not in a Meals explanation
        # five answered Groom's Side Households, 3 of 5 attending: blends the Groom's local Household
        *answered_households(3, 2, side="groom"),
        guest(6, side="groom", home_city=CITY),
    ]
    assert tally(guests, "meals", False, CITY, RATES)["explanation"] == {
        "added": 4,  # 1.8 + 1.2 + 0.7 = 3.7, on top of 4 confirmed
        "unanswered": 6,
        "groups": [
            {"rule": "answered_elsewhere", "households": 1, "guests": 2, "rate": 90, "blended_households": 0, "likely": 1.8},
            # 0.6 for Household 3; (0.6 + 0.6) / 2 = 0.6 for Household 6
            {"rule": "local_silent", "households": 2, "guests": 2, "rate": 60, "blended_households": 1, "likely": 1.2},
            {"rule": "out_of_town_silent", "households": 2, "guests": 2, "rate": 35, "blended_households": 0, "likely": 0.7},
        ],
    }


def test_the_explanation_with_nobody_unanswered_is_empty():
    assert tally([guest(1, "attending")], "seats", False, CITY, RATES)["explanation"] == {"added": 0, "unanswered": 0, "groups": []}


def test_the_diet_side_and_plate_parts_each_add_up_to_expected():
    # Four local silent Guests (60% each) who differ in everything: 2.4, so 3 Expected. Rounding each
    # part up alone would give 4.
    guests = [
        guest(1, home_city=CITY, diet="veg", side="bride", age="adult", needs=("vegan",)),
        guest(2, home_city=CITY, diet="veg", side="groom", age="child", needs=("vegan",)),
        guest(3, home_city=CITY, diet="non_veg", side="bride", age="teen"),
        guest(4, home_city=CITY, diet="jain", side="groom", age="adult"),
        guest(5, "attending", diet="jain", side="bride"),
    ]
    found = tally(guests, "meals", False, CITY, RATES)

    assert found["expected"] == 4
    assert {k: v["expected"] for k, v in found["by_diet"].items()} == {"veg": 1, "non_veg": 1, "jain": 2}
    assert {k: v["expected"] for k, v in found["by_side"].items()} == {"bride": 3, "groom": 1}
    assert {k: v["expected"] for k, v in found["plates"].items()} == {"adult": 3, "child": 1, "infant": 0}
    assert found["by_food_need"]["vegan"]["expected"] == 2  # a need isn't a part: rounded up on its own


def test_parts_never_exceed_what_could_come():
    guests = [guest(n, home_city=CITY, diet=diet) for n, diet in enumerate(["veg"] * 3 + ["jain"], start=1)]
    for percent in range(101):
        found = tally(guests, "seats", False, CITY, Rates(local_silent=percent))
        parts = found["by_diet"].values()
        assert sum(p["expected"] for p in parts) == found["expected"], percent
        assert all(p["confirmed"] <= p["expected"] <= p["maximum"] for p in parts), percent
