"""The Google Places adapter (Spec 6.1, #301) against a stubbed HTTP client: requests are shaped as
Places API (New) expects, answers are read as Google sends them, and every failure is the provider's own
error, saying only what failed. No key, search text or result is logged."""

import json

import pytest

from wedding_api import logs
from wedding_api.providers import PlaceNotFound, PlaceSearchUnavailable
from wedding_api.providers.google_places import GooglePlaceSearch, NotSetUpPlaceSearch, build_google_place_search
from wedding_api.seed_data import KNOWN_SEED_GUEST

from conftest import seed_details_in
from place_search_harness import KEY, StubPlaces, build

SESSION = "session-token-0001"


@pytest.fixture
def http():
    return StubPlaces()


@pytest.fixture
def google(http, tmp_path):
    return build("google", tmp_path, http)


def test_an_autocomplete_request_is_shaped_as_google_expects(google, http):
    google.suggest("Chennai Cen", SESSION)

    (request,) = http.requests
    assert request["method"] == "POST"
    assert request["url"] == "https://places.googleapis.com/v1/places:autocomplete"
    assert request["headers"]["X-Goog-Api-Key"] == KEY
    assert "suggestions.placePrediction.placeId" in request["headers"]["X-Goog-FieldMask"]
    assert request["body"] == {
        "input": "Chennai Cen", "sessionToken": SESSION, "includedRegionCodes": ["in"], "regionCode": "in", "languageCode": "en",
    }


def test_a_details_request_carries_the_session_and_only_the_fields_needed(google, http):
    google.details("ChIJchennai-central", SESSION)

    (request,) = http.requests
    assert request["method"] == "GET"
    assert request["url"] == f"https://places.googleapis.com/v1/places/ChIJchennai-central?sessionToken={SESSION}&languageCode=en"
    assert request["headers"]["X-Goog-FieldMask"] == "id,displayName,formattedAddress,location,addressComponents"
    assert request["headers"]["X-Goog-Api-Key"] == KEY


def test_a_refresh_asks_for_the_id_and_location_only_and_sends_no_session(google, http):
    google.refresh("ChIJchennai-central")

    (request,) = http.requests
    assert request["url"] == "https://places.googleapis.com/v1/places/ChIJchennai-central"
    assert request["headers"]["X-Goog-FieldMask"] == "id,location"


def test_the_city_is_the_locality_else_the_third_then_second_administrative_level():
    def city_of(components):
        answer = {"id": "x", "displayName": {"text": "N"}, "location": {"latitude": 1, "longitude": 2}, "addressComponents": components}
        return GooglePlaceSearch(KEY, StubPlaces(answer=answer)).details("x", SESSION).city

    assert city_of([{"longText": "Taluk", "types": ["administrative_area_level_3"]}, {"longText": "Town", "types": ["locality"]}]) == "Town"
    assert city_of([{"longText": "District", "types": ["administrative_area_level_2"]}, {"longText": "Taluk", "types": ["administrative_area_level_3"]}]) == "Taluk"
    assert city_of([{"longText": "District", "types": ["administrative_area_level_2"]}]) == "District"
    assert city_of([{"longText": "Road", "types": ["route"]}]) is None


def test_a_place_google_does_not_know_is_not_found(tmp_path):
    with pytest.raises(PlaceNotFound):
        build("google", tmp_path, StubPlaces(status=404)).refresh("ChIJgone")


def test_the_place_id_cannot_change_the_address_called(google):
    with pytest.raises(PlaceNotFound):
        google.details("../../other?x=1", SESSION)


@pytest.mark.parametrize("status, error_status", [(429, None), (403, "RESOURCE_EXHAUSTED")])
def test_a_quota_limit_is_a_quota_error(tmp_path, status, error_status):
    with pytest.raises(PlaceSearchUnavailable) as failure:
        build("google", tmp_path, StubPlaces(status=status, error_status=error_status)).suggest("chennai", SESSION)

    assert failure.value.code == "quota"
    assert failure.value.error == "place_search_unavailable"


def test_any_other_status_is_refused_saying_the_status_only(tmp_path):
    with pytest.raises(PlaceSearchUnavailable) as failure:
        build("google", tmp_path, StubPlaces(status=500)).suggest("secret text", SESSION)

    assert failure.value.code == "refused" and failure.value.status == 500
    assert "secret" not in str(failure.value) and KEY not in str(failure.value)


def test_a_network_failure_is_unreachable(tmp_path):
    class Unreachable:
        def request(self, *args, **kwargs):
            raise OSError("connection reset")

    with pytest.raises(PlaceSearchUnavailable) as failure:
        GooglePlaceSearch(KEY, Unreachable()).suggest("chennai", SESSION)

    assert failure.value.code == "unreachable"


@pytest.mark.parametrize("answer", [{"suggestions": "x"}, {"suggestions": [{"placePrediction": {}}]}])
def test_an_unexpected_answer_is_a_bad_answer(tmp_path, answer):
    with pytest.raises(PlaceSearchUnavailable) as failure:
        build("google", tmp_path, StubPlaces(answer=answer)).suggest("chennai", SESSION)

    assert failure.value.code == "bad_answer"


def test_a_details_answer_without_a_pin_is_a_bad_answer(tmp_path):
    with pytest.raises(PlaceSearchUnavailable) as failure:
        build("google", tmp_path, StubPlaces(answer={"id": "x", "displayName": {"text": "N"}})).details("x", SESSION)

    assert failure.value.code == "bad_answer"


def test_a_near_city_puts_matching_suggestions_first(google):
    found = google.suggest("international", SESSION, near_city="Chennai")

    assert found[0].secondary.lower().startswith("chennai") or "chennai" in found[0].secondary.lower()


def test_the_placeholder_key_fails_every_call_with_not_set_up_and_starting_never_fails():
    search = build_google_place_search("unset")

    assert isinstance(search, NotSetUpPlaceSearch)
    for call in (lambda: search.suggest("chennai", SESSION), lambda: search.details("x", SESSION), lambda: search.refresh("x")):
        with pytest.raises(PlaceSearchUnavailable) as failure:
            call()
        assert failure.value.code == "not_set_up" and failure.value.error == "place_search_unavailable"


def test_the_real_builder_makes_the_adapter_without_network():
    assert build_google_place_search(KEY).provider == "google"


def test_nothing_is_logged_with_the_key_the_text_or_the_results(google):
    texts = ["Chennai Cen", KNOWN_SEED_GUEST["name"]]
    with logs.capture() as lines:
        for text in texts:
            google.suggest(text, SESSION)
        google.details("ChIJchennai-central", SESSION)
        with pytest.raises(PlaceSearchUnavailable):
            GooglePlaceSearch(KEY, StubPlaces(status=500)).suggest(texts[0], SESSION)

    written = json.dumps(lines).lower()
    assert KEY not in written and seed_details_in(written) == []
    assert not any(text.lower() in written for text in texts)
