"""Hotels, Room Types and Room Blocks (Spec 6.1, #305), through the HTTP API against a real PostgreSQL with the
seed wedding. admin-2 holds Manage Setup (no View Costs); admin-1 Manage Bookings only (reads); the Super Admin
holds everything, View Costs included."""

import json
import logging
import uuid

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import hotels, logs, places
from wedding_api.seed_data import KNOWN_SEED_GUEST

SESSION = "session-abcdef12"
FEATURES = ["ac", "accessible_bathroom", "extra_bed_allowed", "ground_floor_or_lift", "western_toilet"]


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


@pytest.fixture
def boss(make_client):
    return signed_in(make_client, "super-admin")


def new_place(person, name=None, city="Puducherry"):
    return person.post("/api/places", json={"name": name or f"Hotel place {uuid.uuid4().hex[:8]}", "city": city, "kind": "hotel"}).json()


def new_hotel(person, **extra):
    place = new_place(person)
    made = person.post("/api/hotels", json={"place_id": place["id"], **extra})
    assert made.status_code == 201, made.text
    return made.json()


def new_room_type(person, hotel, **extra):
    body = {"name": f"Room {uuid.uuid4().hex[:6]}", "sleeps": 2, "max_occupancy": 3, **extra}
    made = person.post(f"/api/hotels/{hotel['id']}/room-types", json=body)
    assert made.status_code == 201, made.text
    return made.json()


def count(db, table, where="true"):
    return query(db, f"SELECT count(*) FROM {table} WHERE {where}")[0][0]


# ---- Hotels ----------------------------------------------------------------------------------------


def test_a_hotel_is_made_from_a_place_with_id_required_times_and_a_note(setup_holder):
    place = new_place(setup_holder)
    made = setup_holder.post("/api/hotels", json={"place_id": place["id"], "id_required_at_check_in": True, "check_in_time": "14:00", "check_out_time": "11:30", "note": "Ask for Mr Rao"})

    assert made.status_code == 201
    hotel = made.json()
    assert (hotel["place_id"], hotel["name"], hotel["city"], hotel["id_required_at_check_in"]) == (place["id"], place["name"], "Puducherry", True)
    assert (hotel["check_in_time"], hotel["check_out_time"], hotel["note"]) == ("14:00", "11:30", "Ask for Mr Rao")
    assert setup_holder.get(f"/api/hotels/{hotel['id']}").json()["room_types"] == []
    assert hotel["id"] in [h["id"] for h in setup_holder.get("/api/hotels").json()["hotels"]]
    assert hotel["id"] in [h["id"] for h in setup_holder.get("/api/hotels", params={"city": "puducherry"}).json()["hotels"]]
    assert hotel["id"] not in [h["id"] for h in setup_holder.get("/api/hotels", params={"city": "Chennai"}).json()["hotels"]]


def test_id_required_defaults_to_false_and_is_readable_for_spec_9_1(setup_holder, dev_db):
    hotel = new_hotel(setup_holder)
    assert hotel["id_required_at_check_in"] is False
    setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"id_required_at_check_in": True})

    from wedding_api.db import create_engine
    import sqlalchemy as sa

    engine = create_engine(dev_db)
    with engine.connect() as conn:
        assert hotels.id_required_at_check_in(conn, uuid.UUID(hotel["id"])) is True
        assert hotels.id_required_at_check_in(conn, uuid.uuid4()) is None
    engine.dispose()


def test_one_hotel_per_place_and_bad_requests(setup_holder):
    hotel = new_hotel(setup_holder)
    again = setup_holder.post("/api/hotels", json={"place_id": hotel["place_id"]})
    assert (again.status_code, again.json()) == (409, {"error": "hotel_exists", "hotel_id": hotel["id"]})
    assert setup_holder.post("/api/hotels", json={"place_id": str(uuid.uuid4())}).status_code == 422
    assert setup_holder.post("/api/hotels", json={}).status_code == 422
    place = new_place(setup_holder)
    for bad in ({"check_in_time": "25:00"}, {"check_out_time": "noon"}, {"id_required_at_check_in": "yes"}, {"note": "x" * 1001}, {"surprise": 1}):
        assert setup_holder.post("/api/hotels", json={"place_id": place["id"], **bad}).status_code == 422, bad


def test_a_hotel_can_be_edited_and_its_times_cleared(setup_holder):
    hotel = new_hotel(setup_holder, check_in_time="14:00", note="n")
    edited = setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"check_in_time": None, "check_out_time": "10:00", "note": None, "id_required_at_check_in": True})
    assert edited.status_code == 200
    assert (edited.json()["check_in_time"], edited.json()["check_out_time"], edited.json()["note"], edited.json()["id_required_at_check_in"]) == (None, "10:00", None, True)
    assert setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"place_id": str(uuid.uuid4())}).status_code == 422
    assert setup_holder.patch(f"/api/hotels/{hotel['id']}", json={}).status_code == 422


def test_unknown_and_malformed_ids_are_404(setup_holder):
    nobody = str(uuid.uuid4())
    for call in (
        setup_holder.get(f"/api/hotels/{nobody}"),
        setup_holder.get("/api/hotels/not-a-uuid"),
        setup_holder.patch(f"/api/hotels/{nobody}", json={"note": "x"}),
        setup_holder.get(f"/api/hotels/{nobody}/room-types"),
        setup_holder.post(f"/api/hotels/{nobody}/room-types", json={"name": "A", "sleeps": 2}),
        setup_holder.patch(f"/api/room-types/{nobody}", json={"name": "A"}),
        setup_holder.get(f"/api/room-types/{nobody}/blocks"),
        setup_holder.post(f"/api/room-types/{nobody}/blocks", json={"first_night": "2027-02-12", "last_night": "2027-02-12", "rooms_held": 1, "release_date": "2027-01-01"}),
        setup_holder.patch(f"/api/room-types/{nobody}/blocks/2027-02-12", json={"rooms_held": 2}),
    ):
        assert call.status_code == 404 and call.json() == {"error": "not_found"}


def test_a_hotel_can_link_an_existing_vendor_and_clear_it(setup_holder):
    vendor = setup_holder.post("/api/vendors", json={"name": "Lotus Hotels Group", "kind": "hotel", "cities": ["Puducherry"]}).json()
    hotel = new_hotel(setup_holder, vendor_id=vendor["id"])
    assert (hotel["vendor_id"], hotel["vendor_name"]) == (vendor["id"], "Lotus Hotels Group")
    assert setup_holder.get(f"/api/hotels/{hotel['id']}").json()["vendor_id"] == vendor["id"]

    cleared = setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"vendor_id": None})
    assert (cleared.json()["vendor_id"], cleared.json()["vendor_name"]) == (None, None)
    assert setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"vendor_id": vendor["id"]}).json()["vendor_id"] == vendor["id"]
    assert new_hotel(setup_holder)["vendor_id"] is None


def test_an_unknown_or_malformed_vendor_is_422_unknown_vendor(setup_holder):
    hotel = new_hotel(setup_holder)
    place = new_place(setup_holder)
    for bad in (str(uuid.uuid4()), "not-a-uuid", 7):
        made = setup_holder.post("/api/hotels", json={"place_id": place["id"], "vendor_id": bad})
        assert (made.status_code, made.json()["error"]) == (422, "invalid_request")
        edited = setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"vendor_id": bad})
        assert (edited.status_code, edited.json()["error"]) == (422, "invalid_request")
    assert setup_holder.patch(f"/api/hotels/{hotel['id']}", json={"vendor_id": str(uuid.uuid4())}).json()["fields"] == {"vendor_id": "unknown_vendor"}


# ---- Room Types ------------------------------------------------------------------------------------


def test_a_room_type_has_sleeps_max_occupancy_and_features(setup_holder):
    hotel = new_hotel(setup_holder)
    made = setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Deluxe", "sleeps": 2, "max_occupancy": 3, "features": ["western_toilet", "ac", "ac"]})

    assert made.status_code == 201
    room = made.json()
    assert (room["name"], room["sleeps"], room["max_occupancy"], room["features"], room["active"], room["hotel_id"]) == ("Deluxe", 2, 3, ["ac", "western_toilet"], True, hotel["id"])
    assert [r["id"] for r in setup_holder.get(f"/api/hotels/{hotel['id']}/room-types").json()["room_types"]] == [room["id"]]
    assert [r["id"] for r in setup_holder.get(f"/api/hotels/{hotel['id']}").json()["room_types"]] == [room["id"]]
    changed = setup_holder.patch(f"/api/room-types/{room['id']}", json={"name": "Deluxe Twin", "sleeps": 3, "max_occupancy": 4, "features": FEATURES})
    assert changed.status_code == 200
    assert (changed.json()["name"], changed.json()["sleeps"], changed.json()["features"]) == ("Deluxe Twin", 3, FEATURES)


def test_max_occupancy_below_sleeps_is_422_max_below_sleeps(setup_holder):
    hotel = new_hotel(setup_holder)
    low = setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "A", "sleeps": 3, "max_occupancy": 2})
    assert (low.status_code, low.json()["error"]) == (422, "max_below_sleeps")
    room = new_room_type(setup_holder, hotel, sleeps=2, max_occupancy=2)
    assert setup_holder.patch(f"/api/room-types/{room['id']}", json={"sleeps": 4}).json()["error"] == "max_below_sleeps"
    assert setup_holder.patch(f"/api/room-types/{room['id']}", json={"max_occupancy": 1}).json()["error"] == "max_below_sleeps"
    assert setup_holder.get(f"/api/room-types/{room['id']}/blocks").status_code == 200


def test_room_type_validation(setup_holder):
    hotel = new_hotel(setup_holder)
    path = f"/api/hotels/{hotel['id']}/room-types"
    for bad in (
        {"name": "", "sleeps": 2}, {"name": "A"}, {"name": "A", "sleeps": 0}, {"name": "A", "sleeps": "2"},
        {"name": "A", "sleeps": 2, "features": ["jacuzzi"]}, {"name": "A", "sleeps": 2, "features": "ac"},
        {"name": "A", "sleeps": 2, "max_occupancy": 1000}, {"name": "A", "sleeps": 2, "surprise": 1},
    ):
        answer = setup_holder.post(path, json=bad)
        assert answer.status_code == 422 and answer.json()["error"] in ("invalid_request", "max_below_sleeps"), bad
    new_room_type(setup_holder, hotel, name="Twin")
    taken = setup_holder.post(path, json={"name": "twin", "sleeps": 2})
    assert (taken.status_code, taken.json()["error"]) == (409, "room_type_name_taken")


def test_max_occupancy_defaults_to_sleeps(setup_holder):
    hotel = new_hotel(setup_holder)
    made = setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Solo", "sleeps": 1})
    assert made.json()["max_occupancy"] == 1


def test_room_types_are_deactivated_never_deleted(setup_holder, dev_db):
    hotel = new_hotel(setup_holder)
    room = new_room_type(setup_holder, hotel)
    assert setup_holder.patch(f"/api/room-types/{room['id']}", json={"active": False}).json()["active"] is False
    assert count(dev_db, "room_types", f"id = '{room['id']}'") == 1
    assert setup_holder.delete(f"/api/room-types/{room['id']}").status_code in (404, 405)
    assert setup_holder.patch(f"/api/room-types/{room['id']}", json={"active": True}).json()["active"] is True


# ---- Prices (View Costs) ---------------------------------------------------------------------------


def test_prices_are_absent_from_every_read_without_view_costs_and_refused_on_write(setup_holder, boss):
    hotel = new_hotel(boss)
    made = boss.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Priced", "sleeps": 2, "usual_price_per_night": 6500, "extra_bed_price": 1200})
    assert made.status_code == 201
    room = made.json()
    assert (room["usual_price_per_night"], room["extra_bed_price"]) == (6500, 1200)

    for read in (
        setup_holder.get(f"/api/hotels/{hotel['id']}/room-types"),
        setup_holder.get(f"/api/hotels/{hotel['id']}"),
        setup_holder.get("/api/hotels"),
    ):
        assert "6500" not in read.text and "usual_price" not in read.text and "extra_bed_price" not in read.text
    assert boss.get(f"/api/hotels/{hotel['id']}").json()["room_types"][0]["usual_price_per_night"] == 6500

    refused = setup_holder.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": 7000})
    assert (refused.status_code, refused.json()) == (422, {"error": "price_needs_view_costs"})
    assert setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "P2", "sleeps": 2, "extra_bed_price": 1}).json() == {"error": "price_needs_view_costs"}
    assert boss.get(f"/api/hotels/{hotel['id']}/room-types").json()["room_types"][0]["usual_price_per_night"] == 6500
    # Without View Costs a Manage Setup holder can still change the rest, and the price stays.
    assert setup_holder.patch(f"/api/room-types/{room['id']}", json={"name": "Priced 2"}).status_code == 200
    assert boss.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": None}).json()["usual_price_per_night"] is None
    assert boss.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": -1}).status_code == 422
    assert boss.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": 1.5}).status_code == 422


# ---- Room Blocks -----------------------------------------------------------------------------------


def block_path(room):
    return f"/api/room-types/{room['id']}/blocks"


RUN = {"first_night": "2027-02-11", "last_night": "2027-02-14", "rooms_held": 10, "release_date": "2027-01-20"}


def test_a_run_of_nights_creates_one_block_row_per_night(setup_holder, dev_db):
    room = new_room_type(setup_holder, new_hotel(setup_holder))
    made = setup_holder.post(block_path(room), json=RUN)

    assert made.status_code == 201
    assert [b["night"] for b in made.json()["blocks"]] == ["2027-02-11", "2027-02-12", "2027-02-13", "2027-02-14"]
    assert {(b["rooms_held"], b["release_date"]) for b in made.json()["blocks"]} == {(10, "2027-01-20")}
    assert count(dev_db, "room_block_nights", f"room_type_id = '{room['id']}'") == 4
    assert [b["night"] for b in setup_holder.get(block_path(room)).json()["blocks"]] == ["2027-02-11", "2027-02-12", "2027-02-13", "2027-02-14"]


def test_editing_one_night_changes_only_it_and_a_second_run_upserts(setup_holder):
    room = new_room_type(setup_holder, new_hotel(setup_holder))
    setup_holder.post(block_path(room), json=RUN)

    one = setup_holder.patch(f"{block_path(room)}/2027-02-12", json={"rooms_held": 6, "release_date": "2027-01-25"})
    assert one.status_code == 200
    assert (one.json()["night"], one.json()["rooms_held"], one.json()["release_date"]) == ("2027-02-12", 6, "2027-01-25")
    blocks = {b["night"]: (b["rooms_held"], b["release_date"]) for b in setup_holder.get(block_path(room)).json()["blocks"]}
    assert blocks["2027-02-12"] == (6, "2027-01-25")
    assert {blocks[n] for n in ("2027-02-11", "2027-02-13", "2027-02-14")} == {(10, "2027-01-20")}

    again = setup_holder.post(block_path(room), json={**RUN, "first_night": "2027-02-14", "last_night": "2027-02-15", "rooms_held": 4})
    assert again.status_code == 201
    blocks = {b["night"]: b["rooms_held"] for b in setup_holder.get(block_path(room)).json()["blocks"]}
    assert blocks == {"2027-02-11": 10, "2027-02-12": 6, "2027-02-13": 10, "2027-02-14": 4, "2027-02-15": 4}
    assert setup_holder.patch(f"{block_path(room)}/2027-03-01", json={"rooms_held": 1}).status_code == 404
    assert setup_holder.patch(f"{block_path(room)}/not-a-date", json={"rooms_held": 1}).status_code == 404


def test_a_release_date_after_the_night_is_422_block_release_after_night(setup_holder, dev_db):
    room = new_room_type(setup_holder, new_hotel(setup_holder))
    late = setup_holder.post(block_path(room), json={**RUN, "release_date": "2027-02-12"})
    assert (late.status_code, late.json()["error"]) == (422, "block_release_after_night")
    assert count(dev_db, "room_block_nights", f"room_type_id = '{room['id']}'") == 0  # nothing half made
    setup_holder.post(block_path(room), json=RUN)
    late = setup_holder.patch(f"{block_path(room)}/2027-02-11", json={"release_date": "2027-02-12"})
    assert late.json()["error"] == "block_release_after_night"
    assert setup_holder.patch(f"{block_path(room)}/2027-02-11", json={"release_date": "2027-02-11"}).status_code == 200  # on the night is fine


def test_block_validation(setup_holder):
    room = new_room_type(setup_holder, new_hotel(setup_holder))
    for bad in (
        {**RUN, "last_night": "2027-02-10"}, {**RUN, "first_night": "soon"}, {**RUN, "rooms_held": -1}, {**RUN, "rooms_held": "ten"},
        {**RUN, "release_date": None}, {**RUN, "last_night": "2027-08-14"}, {"first_night": "2027-02-11"}, {**RUN, "surprise": 1},
    ):
        assert setup_holder.post(block_path(room), json=bad).status_code == 422, bad
    setup_holder.post(block_path(room), json=RUN)
    assert setup_holder.patch(f"{block_path(room)}/2027-02-11", json={"rooms_held": -2}).status_code == 422
    assert setup_holder.patch(f"{block_path(room)}/2027-02-11", json={}).status_code == 422
    zero = setup_holder.patch(f"{block_path(room)}/2027-02-11", json={"rooms_held": 0})
    assert zero.json()["rooms_held"] == 0


# ---- Access ----------------------------------------------------------------------------------------


def test_manage_bookings_holders_read_only(booker, setup_holder):
    hotel = new_hotel(setup_holder)
    room = new_room_type(setup_holder, hotel)
    setup_holder.post(block_path(room), json=RUN)

    assert booker.get("/api/hotels").status_code == 200
    assert booker.get(f"/api/hotels/{hotel['id']}").status_code == 200
    assert booker.get(f"/api/hotels/{hotel['id']}/room-types").status_code == 200
    assert booker.get(block_path(room)).status_code == 200
    forbidden = (
        booker.post("/api/hotels", json={"place_id": new_place(setup_holder)["id"]}),
        booker.patch(f"/api/hotels/{hotel['id']}", json={"note": "x"}),
        booker.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Z", "sleeps": 2}),
        booker.patch(f"/api/room-types/{room['id']}", json={"name": "Z"}),
        booker.post(block_path(room), json=RUN),
        booker.patch(f"{block_path(room)}/2027-02-11", json={"rooms_held": 1}),
    )
    assert [r.status_code for r in forbidden] == [403] * 6
    assert {json.dumps(r.json(), sort_keys=True) for r in forbidden} == {json.dumps({"error": "forbidden", "message": "You don't have permission to do this."}, sort_keys=True)}


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_are_refused_every_hotels_route(make_client, setup_holder, key):
    person = signed_in(make_client, key)
    hotel = new_hotel(setup_holder)
    room = new_room_type(setup_holder, hotel)
    some = str(uuid.uuid4())
    calls = [
        person.get("/api/hotels"), person.post("/api/hotels", json={"place_id": some}),
        person.get(f"/api/hotels/{hotel['id']}"), person.get(f"/api/hotels/{some}"), person.patch(f"/api/hotels/{hotel['id']}", json={"note": "x"}),
        person.get(f"/api/hotels/{hotel['id']}/room-types"), person.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "A", "sleeps": 1}),
        person.patch(f"/api/room-types/{room['id']}", json={"name": "A"}),
        person.get(block_path(room)), person.post(block_path(room), json=RUN), person.patch(f"{block_path(room)}/2027-02-11", json={"rooms_held": 1}),
    ]
    assert [c.status_code for c in calls] == [403] * len(calls)  # refused before the id is looked at: no 404 hint either


def test_signed_out_callers_get_401(client):
    assert client.get("/api/hotels").status_code == 401
    assert client.post(f"/api/room-types/{uuid.uuid4()}/blocks", json=RUN).status_code == 401


# ---- Merging Places --------------------------------------------------------------------------------


def test_merging_places_moves_the_hotel_to_the_surviving_place(setup_holder):
    hotel = new_hotel(setup_holder)
    keep = new_place(setup_holder)
    merged = setup_holder.post(f"/api/places/{hotel['place_id']}/merge", json={"into": keep["id"]})

    assert merged.status_code == 200
    moved = setup_holder.get(f"/api/hotels/{hotel['id']}").json()
    assert (moved["place_id"], moved["name"]) == (keep["id"], keep["name"])


def test_merging_two_places_that_both_have_hotels_is_refused_409(setup_holder):
    first, second = new_hotel(setup_holder), new_hotel(setup_holder)
    refused = setup_holder.post(f"/api/places/{first['place_id']}/merge", json={"into": second["place_id"]})

    assert (refused.status_code, refused.json()["error"]) == (409, "hotel_on_both_places")
    assert setup_holder.get(f"/api/hotels/{first['id']}").json()["place_id"] == first["place_id"]
    assert setup_holder.get(f"/api/places/{first['place_id']}").json()["merged_into"] is None


def test_a_hotel_cannot_be_made_on_a_merged_place(setup_holder):
    gone, keep = new_place(setup_holder), new_place(setup_holder)
    setup_holder.post(f"/api/places/{gone['id']}/merge", json={"into": keep["id"]})
    assert setup_holder.post("/api/hotels", json={"place_id": gone["id"]}).status_code == 422


# ---- Seed ------------------------------------------------------------------------------------------


def test_the_seed_has_hotels_in_puducherry_with_room_types_and_a_block(setup_holder):
    seeded = setup_holder.get("/api/hotels", params={"city": "Puducherry"}).json()["hotels"]
    assert len(seeded) >= 2
    promenade = next(h for h in seeded if h["name"] == "Promenade Heritage Hotel")
    detail = setup_holder.get(f"/api/hotels/{promenade['id']}").json()
    assert detail["id_required_at_check_in"] is True and len(detail["room_types"]) >= 2
    assert setup_holder.get(block_path(detail["room_types"][0])).json()["blocks"]


# ---- logs (ADR-021) --------------------------------------------------------------------------------


def test_names_notes_and_the_known_guests_name_never_reach_a_log_line(setup_holder, boss, caplog):
    caplog.set_level(logging.DEBUG)
    secrets = ["Lognothotel", "Lognotroom", "Lognotnote", KNOWN_SEED_GUEST["name"]]
    with logs.capture() as lines:
        place = setup_holder.post("/api/places", json={"name": "Lognothotel", "city": "Lognotpur", "kind": "hotel"}).json()
        hotel = setup_holder.post("/api/hotels", json={"place_id": place["id"], "note": "Lognotnote " + KNOWN_SEED_GUEST["name"]}).json()
        room = setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Lognotroom", "sleeps": 2}).json()
        setup_holder.post(f"/api/hotels/{hotel['id']}/room-types", json={"name": "Lognotroom", "sleeps": 2})
        setup_holder.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": 123456})
        boss.patch(f"/api/room-types/{room['id']}", json={"usual_price_per_night": 123457})
        setup_holder.post(block_path(room), json=RUN)
        setup_holder.post(block_path(room), json={**RUN, "release_date": "2027-03-01"})
        setup_holder.patch(f"{block_path(room)}/2027-02-11", json={"rooms_held": 3})
        setup_holder.get(f"/api/hotels/{hotel['id']}")
    written = json.dumps(lines) + "\n".join(r.getMessage() for r in caplog.records if r.name != "httpx")
    assert any("hotel" in json.dumps(line) for line in lines)
    for secret in secrets + ["123456", "123457"]:
        assert secret not in written
