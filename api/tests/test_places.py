"""Places (Spec 6.1, #303), through the HTTP API against a real PostgreSQL with the seed wedding and the
fake place search. admin-1 holds Manage Bookings only; admin-2 also holds Manage Setup."""

import json
import logging
import uuid

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import logs, places
from wedding_api.seed_data import KNOWN_SEED_GUEST

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
SESSION = "session-abcdef12"
MAPS_LINK = "https://www.google.com/maps/@12.987654,77.612345,15z"
TYPED = {"name": "Aunty's Farmhouse", "address": "Lognot Farm Road, Hosur", "city": "Hosur", "kind": "home"}


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def setup_holder(make_client):
    return signed_in(make_client, "admin-2")


@pytest.fixture
def booker(make_client):
    return signed_in(make_client, "admin-1")


def pick(person, ref, **extra):
    return person.post("/api/places", json={"place_ref": ref, "session": SESSION, **extra})


def count(db, where="true"):
    return query(db, f"SELECT count(*) FROM places WHERE {where}")[0][0]


# ---- search ----------------------------------------------------------------------------------------


def test_search_suggests_places_and_stores_nothing(booker, dev_db):
    before = count(dev_db)
    found = booker.get("/api/places/search", params={"q": "chennai cen", "session": SESSION})

    assert found.status_code == 200
    assert [s["name"] for s in found.json()["suggestions"]] == ["Chennai Central"]
    assert found.json()["suggestions"][0]["place_ref"] == "fake:chennai-central"
    assert count(dev_db) == before


def test_a_search_with_a_bad_session_is_422(booker):
    assert booker.get("/api/places/search", params={"q": "chen", "session": "x"}).status_code == 422


def test_an_unavailable_search_is_a_clear_503(booker, monkeypatch):
    from wedding_api.providers import PlaceSearchUnavailable

    def broken(self, text, session, near_city=None):
        raise PlaceSearchUnavailable("not_set_up")

    monkeypatch.setattr("wedding_api.providers.fake.FakePlaceSearch.suggest", broken)
    answer = booker.get("/api/places/search", params={"q": "chen", "session": SESSION})

    assert answer.status_code == 503
    assert answer.json() == {"error": "place_search_unavailable", "code": "not_set_up"}


# ---- picking and typing ----------------------------------------------------------------------------


def test_picking_the_same_suggestion_twice_returns_one_place(booker, dev_db):
    first = pick(booker, "fake:mysuru-junction", kind="station")
    second = pick(booker, "fake:mysuru-junction")

    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert count(dev_db, "google_place_id = 'fake:mysuru-junction'") == 1
    body = first.json()
    assert (body["name"], body["city"], body["kind"], body["pin_source"], body["unpinned"]) == ("Mysuru Junction", "Mysuru", "station", "google", False)
    assert body["scope"] == "shared"


def test_an_unknown_place_ref_is_404_place_not_found(booker):
    answer = pick(booker, "fake:nowhere")
    assert (answer.status_code, answer.json()) == (404, {"error": "place_not_found"})


def test_a_typed_place_is_unpinned_until_pinned_from_a_link_or_coordinates(booker):
    made = booker.post("/api/places", json=TYPED)
    assert made.status_code == 201
    place = made.json()
    assert (place["unpinned"], place["pin_source"], place["lat"], place["lng"]) == (True, None, None, None)
    assert place["id"] in [p["id"] for p in booker.get("/api/places", params={"unpinned": "true"}).json()["places"]]

    pinned = booker.post(f"/api/places/{place['id']}/pin", json={"pin": MAPS_LINK})
    assert pinned.status_code == 200
    assert (pinned.json()["lat"], pinned.json()["lng"], pinned.json()["pin_source"], pinned.json()["unpinned"]) == (12.987654, 77.612345, "hand", False)
    assert place["id"] not in [p["id"] for p in booker.get("/api/places", params={"unpinned": "true"}).json()["places"]]

    other = booker.post("/api/places", json={**TYPED, "name": "Cousin's house", "pin": "13.5, 77.25"}).json()
    assert (other["lat"], other["lng"], other["pin_source"]) == (13.5, 77.25, "hand")


def test_an_unreadable_pin_is_422_pin_unreadable_and_never_echoed(booker):
    place = booker.post("/api/places", json=TYPED).json()
    for bad in ("not a pin lognot", "https://maps.app.goo.gl/lognotshort", "99.0, 77.0"):
        answer = booker.post(f"/api/places/{place['id']}/pin", json={"pin": bad})
        assert answer.status_code == 422
        assert answer.json() == {"error": "pin_unreadable"}
    assert booker.post("/api/places", json={**TYPED, "pin": "lognot"}).json() == {"error": "pin_unreadable"}


def test_typed_places_need_a_name_and_a_city_and_a_known_kind(booker):
    for body in ({"city": "Hosur"}, {"name": "X"}, {**TYPED, "kind": "spaceport"}, {**TYPED, "name": "  "}):
        answer = booker.post("/api/places", json=body)
        assert answer.status_code == 422 and answer.json()["error"] == "invalid_request"
        assert "Lognot" not in json.dumps(answer.json())


def test_pinning_from_a_search_pick_sets_source_google_and_remembers_the_place_id(booker):
    place = booker.post("/api/places", json={"name": "Pune stn", "city": "Pune", "kind": "station"}).json()

    pinned = booker.post(f"/api/places/{place['id']}/pin", json={"place_ref": "fake:pune-junction", "session": SESSION})

    assert pinned.status_code == 200
    assert (pinned.json()["pin_source"], pinned.json()["lat"], pinned.json()["google_place_id"]) == ("google", 18.5286, "fake:pune-junction")


def test_pinning_from_a_pick_already_held_by_another_place_is_409_naming_it(booker):
    held = pick(booker, "fake:chennai-egmore").json()  # the seed's own
    typed = booker.post("/api/places", json={"name": "Egmore", "city": "Chennai"}).json()

    answer = booker.post(f"/api/places/{typed['id']}/pin", json={"place_ref": "fake:chennai-egmore", "session": SESSION})

    assert (answer.status_code, answer.json()) == (409, {"error": "google_place_taken", "place_id": held["id"]})


def test_a_hand_move_of_a_google_pin_sets_source_hand(booker):
    place = pick(booker, "fake:maa").json()
    assert place["pin_source"] == "google"

    moved = booker.post(f"/api/places/{place['id']}/pin", json={"pin": "12.99, 80.17"}).json()

    assert (moved["pin_source"], moved["lat"], moved["lng"]) == ("hand", 12.99, 80.17)
    assert moved["google_place_id"] == "fake:maa"


def test_edit_renames_corrects_the_city_and_changes_the_kind(booker):
    place = booker.post("/api/places", json=TYPED).json()

    edited = booker.patch(f"/api/places/{place['id']}", json={"name": "Aunty's Farm", "city": "Krishnagiri", "kind": "other"})

    assert edited.status_code == 200
    assert (edited.json()["name"], edited.json()["city"], edited.json()["kind"]) == ("Aunty's Farm", "Krishnagiri", "other")
    assert booker.patch(f"/api/places/{place['id']}", json={"lat": 1}).status_code == 422  # pins have their own route
    assert booker.patch(f"/api/places/{place['id']}", json={"kind": "spaceport"}).status_code == 422


# ---- lists, reads ----------------------------------------------------------------------------------


def test_the_list_filters_by_city_and_unpinned_and_seed_has_pinned_places_for_its_cities(booker):
    everything = booker.get("/api/places").json()["places"]
    cities = {p["city"] for p in everything}
    assert {"Bengaluru", "Puducherry", "Chennai"} <= cities

    chennai = booker.get("/api/places", params={"city": "chennai"}).json()["places"]
    assert chennai and {p["city"] for p in chennai} == {"Chennai"}
    assert "fake:maa" in {p["google_place_id"] for p in chennai}

    unpinned = booker.get("/api/places", params={"unpinned": "true"}).json()["places"]
    assert unpinned and all(p["unpinned"] for p in unpinned)
    assert booker.get("/api/places", params={"unpinned": "maybe"}).status_code == 422


def test_get_one_place_and_unknown_or_malformed_ids_are_404(booker):
    place = booker.post("/api/places", json=TYPED).json()
    assert booker.get(f"/api/places/{place['id']}").json()["id"] == place["id"]
    for bad in (str(uuid.uuid4()), "nope"):
        assert booker.get(f"/api/places/{bad}").status_code == 404
        assert booker.patch(f"/api/places/{bad}", json={"name": "x"}).status_code == 404
        assert booker.post(f"/api/places/{bad}/pin", json={"pin": "1,1"}).status_code == 404


# ---- merge -----------------------------------------------------------------------------------------


def test_merge_hides_the_duplicate_keeps_it_as_merged_into_and_runs_the_reference_movers(setup_holder, dev_db):
    keep = setup_holder.post("/api/places", json={**TYPED, "name": "Farm", "pin": "12.5, 77.5"}).json()
    dup = setup_holder.post("/api/places", json={**TYPED, "name": "Farm (again)"}).json()
    moved = []
    places.register_reference_mover(lambda conn, from_id, into_id: moved.append((str(from_id), str(into_id))))
    try:
        merged = setup_holder.post(f"/api/places/{dup['id']}/merge", json={"into": keep["id"]})
    finally:
        places.REFERENCE_MOVERS.pop()

    assert merged.status_code == 200
    assert merged.json()["id"] == keep["id"]
    assert moved == [(dup["id"], keep["id"])]
    assert dup["id"] not in [p["id"] for p in setup_holder.get("/api/places").json()["places"]]
    assert dup["id"] not in [p["id"] for p in setup_holder.get("/api/places", params={"unpinned": "true"}).json()["places"]]
    assert setup_holder.get(f"/api/places/{dup['id']}").json()["merged_into"] == keep["id"]
    assert count(dev_db, "merged_into IS NOT NULL") == 1


def test_a_merged_google_place_resolves_to_the_place_it_was_merged_into(setup_holder):
    keep = setup_holder.post("/api/places", json={**TYPED, "name": "Farm"}).json()
    dup = pick(setup_holder, "fake:mysuru-junction").json()
    setup_holder.post(f"/api/places/{dup['id']}/merge", json={"into": keep["id"]})

    again = pick(setup_holder, "fake:mysuru-junction")

    assert again.json()["id"] == keep["id"]


def test_merge_refusals(setup_holder):
    a = setup_holder.post("/api/places", json=TYPED).json()
    b = setup_holder.post("/api/places", json={**TYPED, "name": "B"}).json()
    assert setup_holder.post(f"/api/places/{a['id']}/merge", json={"into": a["id"]}).json() == {"error": "same_place"}
    assert setup_holder.post(f"/api/places/{a['id']}/merge", json={"into": str(uuid.uuid4())}).status_code == 404
    assert setup_holder.post(f"/api/places/{a['id']}/merge", json={"into": b["id"]}).status_code == 200
    assert setup_holder.post(f"/api/places/{a['id']}/merge", json={"into": b["id"]}).status_code == 409  # already merged
    assert setup_holder.patch(f"/api/places/{a['id']}", json={"name": "x"}).status_code == 409


# ---- access ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_are_refused_every_places_route(make_client, key):
    person = signed_in(make_client, key)
    some = str(uuid.uuid4())
    calls = [
        person.get("/api/places/search", params={"q": "chen", "session": SESSION}),
        person.post("/api/places", json=TYPED),
        person.get("/api/places"),
        person.get(f"/api/places/{some}"),
        person.patch(f"/api/places/{some}", json={"name": "x"}),
        person.post(f"/api/places/{some}/pin", json={"pin": "1,1"}),
        person.post(f"/api/places/{some}/merge", json={"into": some}),
    ]
    for answer in calls:
        assert (answer.status_code, answer.json()) == (403, FORBIDDEN)


def test_signed_out_callers_get_401(client):
    assert client.get("/api/places").status_code == 401


def test_manage_bookings_holders_search_create_and_pin_but_not_merge(booker):
    place = booker.post("/api/places", json=TYPED).json()
    assert booker.post(f"/api/places/{place['id']}/pin", json={"pin": "12.5, 77.5"}).status_code == 200
    other = booker.post("/api/places", json={**TYPED, "name": "Other"}).json()

    refused = booker.post(f"/api/places/{other['id']}/merge", json={"into": place["id"]})

    assert (refused.status_code, refused.json()) == (403, FORBIDDEN)


# ---- logs (ADR-021) --------------------------------------------------------------------------------


def test_search_text_typed_addresses_and_the_known_guests_name_never_reach_a_log_line(setup_holder, caplog):
    caplog.set_level(logging.DEBUG)
    secrets = ["Lognotsearch", "Lognot Farm Road", KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["address"], "Lognotpur"]
    with logs.capture() as lines:
        setup_holder.get("/api/places/search", params={"q": "Lognotsearch", "session": SESSION})
        setup_holder.get("/api/places/search", params={"q": KNOWN_SEED_GUEST["name"], "session": SESSION})
        made = setup_holder.post("/api/places", json={**TYPED, "city": "Lognotpur", "name": KNOWN_SEED_GUEST["name"], "address": KNOWN_SEED_GUEST["address"]}).json()
        setup_holder.post(f"/api/places/{made['id']}/pin", json={"pin": "lognot " + MAPS_LINK})
        setup_holder.post(f"/api/places/{made['id']}/pin", json={"pin": MAPS_LINK})
        setup_holder.patch(f"/api/places/{made['id']}", json={"address": "Lognot Farm Road"})
        pick(setup_holder, "fake:pune-airport")
        setup_holder.get("/api/places", params={"city": "Lognotpur"})
    # The test client's own `httpx` lines are the caller's side of the wire, not the API's logs.
    written = json.dumps(lines) + "\n".join(r.getMessage() for r in caplog.records if r.name != "httpx")
    assert any("place" in json.dumps(line) for line in lines)
    for secret in secrets:
        assert secret not in written


def test_a_blank_search_answers_nothing_without_asking_the_provider(booker):
    answer = booker.get("/api/places/search")
    assert (answer.status_code, answer.json()) == (200, {"suggestions": []})
