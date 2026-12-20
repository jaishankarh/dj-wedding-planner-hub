"""Home location parsing (Spec 2.1, #136): a pasted Google Maps link or typed "lat, lng" becomes a
pin, with no network call. Table-driven: each row is what was pasted and the pin it must give."""

import pytest

from wedding_api.home_location import InvalidLocation, parse_home_location

BENGALURU = (12.971599, 77.594566)


@pytest.mark.parametrize(
    "pasted",
    [
        "12.971599, 77.594566",  # typed, as Google Maps' "copy coordinates" gives it
        "  12.971599,77.594566 ",
        "12.971599 77.594566",
        "https://www.google.com/maps/@12.971599,77.594566,15z",  # the map's centre
        "https://www.google.com/maps?q=12.971599,77.594566",
        "https://maps.google.com/?q=12.971599%2C77.594566",  # comma encoded
        "https://www.google.com/maps/search/?api=1&query=12.971599,77.594566",
        "https://www.google.co.in/maps/place/12%C2%B058'17.8%22N/@12.971599,77.594566,17z",
        "https://www.google.com/maps/dir/?api=1&destination=12.971599,77.594566",
        "www.google.com/maps/@12.971599,77.594566,15z",  # without the scheme
        # A place's pin (!3d lat !4d lng) wins over the map's centre (@…).
        "https://www.google.com/maps/place/Vidhana+Soudha/@12.97,77.5,15z/data=!3m1!4b1!4m6!3m5!1s0x0:0x0!8m2!3d12.971599!4d77.594566",
    ],
)
def test_a_maps_link_or_typed_coordinates_give_the_pin(pasted):
    assert parse_home_location(pasted) == BENGALURU


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        ("-33.8567844, 151.213108", (-33.856784, 151.213108)),  # southern and eastern, rounded to 6 places
        ("40.7128,-74.0060", (40.7128, -74.006)),
        ("90, 180", (90.0, 180.0)),
        ("-90,-180", (-90.0, -180.0)),
        ("https://www.google.com/maps/@51.5072,-0.1276,12z", (51.5072, -0.1276)),
    ],
)
def test_any_point_on_earth_is_a_pin(pasted, expected):
    assert parse_home_location(pasted) == expected


@pytest.mark.parametrize(
    "pasted",
    [
        "https://maps.app.goo.gl/AbCdEf123",
        "maps.app.goo.gl/AbCdEf123",
        "https://goo.gl/maps/AbCdEf123",
        "http://goo.gl/AbCdEf",
    ],
)
def test_a_short_link_is_refused_because_it_cant_be_read_without_fetching_it(pasted):
    with pytest.raises(InvalidLocation) as refused:
        parse_home_location(pasted)
    assert refused.value.code == "maps_short_link"


@pytest.mark.parametrize(
    "pasted",
    [
        "Vidhana Soudha, Bengaluru",
        "https://www.google.com/maps/place/Vidhana+Soudha",  # a place name with no coordinates
        "https://www.google.com/maps?q=Vidhana+Soudha",
        "12.97",
        "12.97, 77.59, 3",
        "twelve, seventy",
        "",
        "   ",
        None,
        12.97,
        "1" * 2001,
    ],
)
def test_anything_without_coordinates_is_refused(pasted):
    with pytest.raises(InvalidLocation) as refused:
        parse_home_location(pasted)
    assert refused.value.code == "invalid_location"
    assert "Vidhana" not in str(refused.value)  # never echoes the value


@pytest.mark.parametrize(
    "pasted",
    ["90.5, 77.59", "-91, 0", "12.97, 180.01", "12.97, -181", "https://www.google.com/maps/@95.1,77.59,15z"],
)
def test_coordinates_off_the_earth_are_refused(pasted):
    with pytest.raises(InvalidLocation) as refused:
        parse_home_location(pasted)
    assert refused.value.code == "location_out_of_range"


@pytest.mark.parametrize(
    ("given", "expected"),
    [({"lat": 12.971599, "lng": 77.594566}, BENGALURU), ({"lat": "12.9716", "lng": "77.5946"}, (12.9716, 77.5946))],
)
def test_a_pin_given_as_numbers_is_checked_the_same_way(given, expected):
    assert parse_home_location(given) == expected


@pytest.mark.parametrize(
    ("given", "code"),
    [
        ({"lat": 91, "lng": 0}, "location_out_of_range"),
        ({"lat": 12.97}, "invalid_location"),
        ({"lat": True, "lng": 77.59}, "invalid_location"),
        ({"lat": float("nan"), "lng": 77.59}, "invalid_location"),
    ],
)
def test_a_bad_pin_given_as_numbers_is_refused(given, code):
    with pytest.raises(InvalidLocation) as refused:
        parse_home_location(given)
    assert refused.value.code == code
