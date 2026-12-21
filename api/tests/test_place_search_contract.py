"""The place search contract (Spec 6.1, #301): every place search provider behaves alike.

`suggest(text, session, near_city)` answers as you type; `details(place_ref, session)` gives the chosen
place with its pin; `refresh(google_place_id)` gives a fresh pin or raises `PlaceNotFound`."""

import pytest

from wedding_api.providers import PlaceDetails, PlaceNotFound, PlacePin, PlaceSuggestion, ProviderError

SESSION = "session-token-0001"


def names(suggestions):
    return [s.name for s in suggestions]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Chennai Intern", "Chennai International Airport (MAA)"),
        ("chennai central", "Chennai Central"),
        ("PUDUCHERRY NEW BUS", "Puducherry New Bus Stand"),
        ("Kempegowda", "Kempegowda International Airport Bengaluru (BLR)"),
        ("maa", "Chennai International Airport (MAA)"),  # any word of the name, in any case
        ("KSR", "KSR Bengaluru City Junction"),
    ],
)
def test_the_seed_cities_places_are_found_by_the_start_of_a_word(place_search, text, expected):
    found = place_search.suggest(text, SESSION)

    assert expected in names(found)
    assert all(isinstance(s, PlaceSuggestion) and s.place_ref and s.name for s in found)


def test_puducherry_has_a_venue_a_hotel_and_the_bus_stand(place_search):
    found = place_search.suggest("puducherry", SESSION) + place_search.suggest("promenade", SESSION) + place_search.suggest("ocean", SESSION)

    assert {"Puducherry New Bus Stand", "Promenade Heritage Hotel", "Ocean Breeze Convention Hall"} <= set(names(found))


def test_nothing_matching_gives_nothing_and_blank_text_gives_nothing(place_search):
    assert place_search.suggest("zzzqqq", SESSION) == []
    assert place_search.suggest("   ", SESSION) == []


def test_a_near_city_puts_its_places_first(place_search):
    found = place_search.suggest("international", SESSION, near_city="chennai")

    assert "chennai" in (found[0].city or found[0].secondary).lower()


def test_details_of_a_suggestion_give_name_address_city_and_pin(place_search):
    (suggestion, *_) = place_search.suggest("Chennai Central", SESSION)

    details = place_search.details(suggestion.place_ref, SESSION)

    assert isinstance(details, PlaceDetails)
    assert details.name == "Chennai Central"
    assert details.city == "Chennai"
    assert details.address
    assert 12.5 < details.lat < 13.5 and 79.5 < details.lng < 80.5
    assert details.google_place_id


def test_a_places_google_place_id_is_stable(place_search):
    (first, *_) = place_search.suggest("Chennai Central", SESSION)
    (again, *_) = place_search.suggest("Chennai Central", "another-session-02")

    one = place_search.details(first.place_ref, SESSION)
    two = place_search.details(again.place_ref, "another-session-02")

    assert one.google_place_id == two.google_place_id


def test_refresh_gives_the_same_pin_details_gave(place_search):
    (suggestion, *_) = place_search.suggest("Chennai Central", SESSION)
    details = place_search.details(suggestion.place_ref, SESSION)

    pin = place_search.refresh(details.google_place_id)

    assert pin == PlacePin(lat=pytest.approx(details.lat), lng=pytest.approx(details.lng))


def test_an_unknown_place_is_not_found_by_details_and_by_refresh(place_search):
    with pytest.raises(PlaceNotFound):
        place_search.details("ChIJ-no-such-place", SESSION)
    with pytest.raises(PlaceNotFound):
        place_search.refresh("ChIJ-no-such-place")


@pytest.mark.parametrize("session", ["", "has spaces", "x" * 37, "semi;colon"])
def test_a_bad_session_token_is_refused(place_search, session):
    with pytest.raises(ProviderError):
        place_search.suggest("chennai", session)
