"""Travel Leg derivation (Spec 4.3, #201): home city and the attended Ceremonies' cities, in date
order, with Gateways, give the ordered legs. A pure function: no database."""

import pytest

from wedding_api.travel_legs import Leg, derive

HOME, PUDU, CHENNAI = "Bengaluru", "Puducherry", "Chennai"


def journeys(legs):
    return [(leg.direction, leg.origin, leg.destination) for leg in legs]


@pytest.mark.parametrize("home, cities, gateways, expected", [
    # one city
    (HOME, [PUDU], {}, [("outbound", HOME, PUDU), ("return", PUDU, HOME)]),
    # two cities
    (HOME, [PUDU, CHENNAI], {}, [("outbound", HOME, PUDU), ("between", PUDU, CHENNAI), ("return", CHENNAI, HOME)]),
    # the same city twice, however it is typed
    (HOME, [PUDU, "puducherry "], {}, [("outbound", HOME, PUDU), ("return", PUDU, HOME)]),
    # back to a city after another one
    (HOME, [PUDU, CHENNAI, PUDU], {}, [
        ("outbound", HOME, PUDU), ("between", PUDU, CHENNAI), ("between", CHENNAI, PUDU), ("return", PUDU, HOME)]),
    # living in the Ceremony's city: no journey to it
    ("puducherry", [PUDU], {}, []),
    (CHENNAI, [PUDU, CHENNAI], {}, [("outbound", CHENNAI, PUDU), ("between", PUDU, CHENNAI)]),
    # no home city: only the journeys between Ceremonies are known
    (None, [PUDU], {}, []),
    ("  ", [PUDU, CHENNAI], {}, [("between", PUDU, CHENNAI)]),
    # no Ceremony
    (HOME, [], {}, []),
    # a Gateway for the destination city splits the way there, and the way back the same way
    (HOME, [PUDU], {PUDU: ["Chennai airport"]}, [
        ("outbound", HOME, "Chennai airport"), ("outbound", "Chennai airport", PUDU),
        ("return", PUDU, "Chennai airport"), ("return", "Chennai airport", HOME)]),
    # between cities, the destination's Gateway
    (None, [PUDU, "Mysuru"], {"Mysuru": ["Mysuru Junction"]}, [
        ("between", PUDU, "Mysuru Junction"), ("between", "Mysuru Junction", "Mysuru")]),
    # a Gateway that is one end of the journey splits nothing
    (CHENNAI, [PUDU], {PUDU: ["Chennai"]}, [("outbound", CHENNAI, PUDU), ("return", PUDU, CHENNAI)]),
])
def test_the_legs_of_a_journey(home, cities, gateways, expected):
    assert journeys(derive(home, cities, lambda city: gateways.get(city, []))) == expected


def test_a_split_part_remembers_the_whole_leg_it_came_from():
    legs = derive(HOME, [PUDU], lambda city: ["Chennai airport"])

    assert [(leg.whole, leg.destination) for leg in legs] == [
        ((HOME, PUDU), "Chennai airport"), ((HOME, PUDU), PUDU), ((PUDU, HOME), "Chennai airport"), ((PUDU, HOME), HOME)]


def test_a_leg_is_the_same_leg_however_its_cities_are_typed():
    assert Leg("outbound", "Bengaluru", "Puducherry").key == Leg("outbound", "bengaluru", " PUDUCHERRY").key
    assert Leg("outbound", "Bengaluru", "Puducherry").key != Leg("return", "Bengaluru", "Puducherry").key


def test_a_schedule_change_moving_a_city_moves_the_legs():
    before = derive(HOME, [PUDU], lambda city: [])
    after = derive(HOME, ["Mahabalipuram"], lambda city: [])

    assert not {leg.key for leg in before} & {leg.key for leg in after}
