"""The fake place search (Spec 6.1, #301): its own promises beyond the contract."""

import json

import pytest

from wedding_api import logs
from wedding_api.providers import PlaceNotFound, PlaceSearchUnavailable
from wedding_api.seed_data import KNOWN_SEED_GUEST

from conftest import seed_details_in
from place_search_harness import build

SESSION = "session-token-0001"


def test_ids_are_stable_fake_ids(tmp_path):
    fake = build("fake", tmp_path)

    (maa, *_) = fake.suggest("Chennai International", SESSION)

    assert maa.place_ref == "fake:maa"
    assert fake.details("fake:maa", SESSION).google_place_id == "fake:maa"


def test_a_test_can_make_a_refresh_fail_and_work_again(tmp_path):
    fake = build("fake", tmp_path)

    fake.fail_refresh("fake:maa")
    with pytest.raises(PlaceNotFound):
        fake.refresh("fake:maa")
    assert fake.refresh("fake:chennai-central")  # others are unaffected
    fake.restore_refresh("fake:maa")

    assert fake.refresh("fake:maa").lat > 0


def test_a_fake_refresh_failure_reaches_another_instance_over_the_same_directory(tmp_path):
    build("fake", tmp_path).fail_refresh("fake:maa")

    with pytest.raises(PlaceNotFound):
        build("fake", tmp_path).refresh("fake:maa")


def test_the_places_cover_every_seed_city():
    from wedding_api.providers.fake_places import PLACES

    cities = {p.city for p in PLACES}

    assert {"Bengaluru", "Chennai", "Puducherry", "Mysuru", "Hyderabad", "Mumbai", "Delhi", "Pune", "Kochi", "Coimbatore"} <= cities
    assert {"Chennai International Airport (MAA)", "Chennai Central", "Puducherry New Bus Stand"} <= {p.name for p in PLACES}


def test_search_text_results_and_seed_guests_never_reach_a_log_line(tmp_path):
    fake = build("fake", tmp_path)
    texts = ["Chennai Cen", KNOWN_SEED_GUEST["name"], "Zorblax Quay 99"]

    with logs.capture() as lines:
        for text in texts:
            fake.suggest(text, SESSION)
        (hit, *_) = fake.suggest("Chennai Central", SESSION)
        fake.details(hit.place_ref, SESSION)
        fake.refresh(hit.place_ref)

    written = json.dumps(lines).lower()
    assert lines  # it is logged, with counts and outcomes only
    assert seed_details_in(written) == []
    assert not any(text.lower() in written for text in texts)
    assert "chennai central" not in written and "fake:" not in written
