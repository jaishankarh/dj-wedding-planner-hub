"""Transfer Needs (Spec 4.3, #202): `PUT /api/link/rsvp/guests/{guest_id}/transfers`, the transfer
Assistance Requests, and what the link and the staff panel show."""

import json

import pytest

from conftest import query
from staff_harness import clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from test_rsvp_stay import CAST, FIRST, HALDI, MUHURTHAM, NOT_FOUND, RECEPTION, SECOND, attend, links, person, read, stay  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, household_proposers

ONE = FIRST.guests[0]
KINDS = ["arrival", "to_ceremony", "from_ceremony", "departure"]
PICKUP = {"place": "Fakepur Junction, main gate", "city": "Bengaluru", "time": "06:45"}


def ride(ceremony, kind, need="needed", **over):
    details = {**PICKUP, **over} if need == "needed" else over
    return {"ceremony_id": ceremony, "kind": kind, "need": need, **details}


def transfers(client, token, guest, *rides):
    guest_id = getattr(guest, "id", guest)
    return client.put(f"/api/link/rsvp/guests/{guest_id}/transfers", headers={"X-Link-Token": token}, json={"transfers": list(rides)})


def rides(response, guest=ONE):
    """{(Ceremony id, kind): the ride} of one Guest."""
    assert response.status_code == 200, response.text
    found = next(t for t in response.json()["transfers"] if t["guest_id"] == str(guest.id))
    return {(r["ceremony_id"], r["kind"]): r for r in found["rides"]}


def requests(db, guest=ONE):
    return sorted(
        (r[0], r[1])
        for r in query(db, f"SELECT source, state FROM assistance_requests WHERE guest_id = '{guest.id}' AND kind = 'transfer'")
    )


def source(ceremony, kind):
    return f"{ceremony}:{kind}"


def coming(client, links, *ceremonies, guest=ONE):
    token = links.issue(household=FIRST.id)
    attend(client, token, guest, *(ceremonies or (MUHURTHAM, RECEPTION)))
    return token


def test_each_attending_guest_is_asked_the_four_rides_of_each_dated_ceremony(client, links, dev_db):
    token = links.issue(household=FIRST.id)
    query(dev_db, f"UPDATE household_invitations SET ceremony_id = '{HALDI}' WHERE household_id = '{FIRST.id}' AND ceremony_id = '{RECEPTION}'")
    assert read(client, token).json()["transfers"] == []
    attend(client, token, ONE, MUHURTHAM, HALDI)  # the Haldi is Date to be announced

    found = rides(read(client, token))

    assert list(found) == [(MUHURTHAM, kind) for kind in KINDS]
    assert found[(MUHURTHAM, "arrival")] == {
        "ceremony_id": MUHURTHAM, "kind": "arrival", "city": "Bengaluru", "need": None, "request": None}


def test_a_needed_ride_is_saved_with_its_place_and_time_and_makes_one_request(client, links, clock, dev_db):
    token = coming(client, links)

    saved = transfers(client, token, ONE, ride(MUHURTHAM, "arrival", place="  Fakepur Junction, main gate "),
                      ride(MUHURTHAM, "to_ceremony", need="not_needed"))

    found = rides(saved)
    assert found[(MUHURTHAM, "arrival")]["need"] == {
        "value": "needed", **PICKUP, "by": {"kind": "household_link"}, "at": clock.now.isoformat(), "on_behalf": False}
    assert found[(MUHURTHAM, "arrival")]["request"] == "requested"
    assert found[(MUHURTHAM, "to_ceremony")]["need"]["value"] == "not_needed"
    assert found[(MUHURTHAM, "to_ceremony")]["need"]["place"] is None
    assert found[(MUHURTHAM, "from_ceremony")]["need"] is None  # not yet answered is kept apart
    assert rides(read(client, token)) == found

    clock.advance(days=1)  # a new time is the same request
    changed = transfers(client, token, ONE, ride(MUHURTHAM, "arrival", time="07:15"))
    assert rides(changed)[(MUHURTHAM, "arrival")]["need"]["time"] == "07:15"
    assert requests(dev_db) == [(source(MUHURTHAM, "arrival"), "requested")]


def test_not_needed_withdraws_the_request_and_forgets_the_place(client, links, clock, dev_db):
    token = coming(client, links)
    transfers(client, token, ONE, ride(RECEPTION, "departure"))
    clock.advance(days=1)

    saved = transfers(client, token, ONE, ride(RECEPTION, "departure", need="not_needed"))

    assert rides(saved)[(RECEPTION, "departure")]["request"] == "withdrawn"
    assert requests(dev_db) == [(source(RECEPTION, "departure"), "withdrawn")]
    assert [tuple(r) for r in query(dev_db, f"SELECT need, place, city, pickup_time FROM transfer_needs WHERE guest_id = '{ONE.id}'")] == [
        ("not_needed", None, None, None)]


def test_each_change_has_a_history_entry_without_the_place_and_an_unchanged_answer_writes_nothing(client, links, clock, dev_db):
    token = coming(client, links)
    transfers(client, token, ONE, ride(MUHURTHAM, "arrival"))
    clock.advance(days=1)
    transfers(client, token, ONE, ride(MUHURTHAM, "arrival"))
    clock.advance(days=1)
    transfers(client, token, ONE, ride(MUHURTHAM, "arrival", place="Fakepur bus stand"))

    history = [h[0] for h in query(
        dev_db, f"SELECT changes FROM household_history WHERE household_id = '{FIRST.id}' AND action = 'transfer_answered' ORDER BY at")]

    assert [(h["transfer"]["new"], h.get("transfer_need"), h.get("transfer_details")) for h in history] == [
        ("arrival", {"old": None, "new": "needed"}, None),
        ("arrival", None, {"old": None, "new": "changed"}),
    ]
    assert "Fakepur" not in json.dumps(history)


def test_not_attending_withdraws_the_request_and_coming_again_asks_again(client, links, make_client, clock, dev_db):
    token = coming(client, links)
    transfers(client, token, ONE, ride(MUHURTHAM, "arrival"))
    clock.advance(days=1)

    saved = attend(client, token, ONE, MUHURTHAM, answer="not_attending")

    assert (MUHURTHAM, "arrival") not in rides(saved)
    assert requests(dev_db) == [(source(MUHURTHAM, "arrival"), "withdrawn")]
    admin = person(make_client, "admin-1")
    mine = admin.get(f"/api/households/{FIRST.id}/rsvp").json()["transfers"]
    assert [(s["kind"], s["need"]["place"], s["request"]) for s in mine[0]["stale"]] == [("arrival", PICKUP["place"], "withdrawn")]

    clock.advance(days=1)
    again = attend(client, token, ONE, MUHURTHAM)
    assert rides(again)[(MUHURTHAM, "arrival")]["request"] == "requested"


def test_a_guest_link_answers_for_any_guest_of_its_household(client, links, dev_db):
    other = FIRST.guests[1]
    token = links.issue(household=FIRST.id, guest=ONE.id)
    attend(client, token, other, MUHURTHAM)

    saved = transfers(client, token, other, ride(MUHURTHAM, "from_ceremony"))

    assert rides(saved, other)[(MUHURTHAM, "from_ceremony")]["request"] == "requested"


@pytest.mark.parametrize("ceremonies, asked", [((), MUHURTHAM), ((RECEPTION,), MUHURTHAM), ((RECEPTION,), HALDI)])
def test_a_ride_for_a_ceremony_they_are_not_asked_about_refuses_the_whole_save(client, links, dev_db, ceremonies, asked):
    token = links.issue(household=FIRST.id)
    if ceremonies:
        attend(client, token, ONE, *ceremonies)

    response = transfers(client, token, ONE, ride(RECEPTION, "arrival"), ride(asked, "arrival"))

    assert (response.status_code, response.json()) == (409, {"error": "transfer_not_open"})
    assert requests(dev_db) == []


SECRET = "Fakepur-SECRET"


@pytest.mark.parametrize("over, code", [
    ({"place": None}, "place_required"),
    ({"place": "   "}, "place_required"),
    ({"city": ""}, "city_required"),
    ({"time": None}, "time_required"),
    ({"time": "25:00"}, "invalid_time"),
    ({"time": SECRET}, "invalid_time"),
    ({"place": SECRET * 30}, "place_too_long"),
    ({"city": SECRET * 30}, "city_too_long"),
    ({"place": "a\x00b"}, "invalid_body"),
    ({"place": 7}, "invalid_body"),
    ({"need": SECRET}, "unknown_need"),
    ({"kind": SECRET}, "unknown_kind"),
    ({"ceremony_id": SECRET}, "invalid_body"),
    ({"extra": SECRET}, "invalid_body"),
])
def test_a_wrong_ride_is_refused_without_echoing_it(client, links, dev_db, over, code):
    token = coming(client, links)
    body = {k: v for k, v in {**ride(MUHURTHAM, "arrival"), **over}.items() if v is not None}

    response = transfers(client, token, ONE, body)

    assert (response.status_code, response.json()) == (422, {"error": code})
    assert requests(dev_db) == []


def test_not_needed_takes_no_place_and_the_same_ride_twice_is_refused(client, links):
    token = coming(client, links)

    with_place = transfers(client, token, ONE, ride(MUHURTHAM, "arrival", need="not_needed", place="x"))
    twice = transfers(client, token, ONE, ride(MUHURTHAM, "arrival"), ride(MUHURTHAM, "arrival"))
    empty = transfers(client, token, ONE)

    assert [r.json() for r in (with_place, twice, empty)] == [
        {"error": "invalid_body"}, {"error": "duplicate_answer"}, {"error": "invalid_body"}]


@pytest.mark.parametrize("guest", [SECOND.guests[0].id, "00000000-0000-0000-0000-000000000000", "nonsense"])
def test_a_guest_outside_the_household_is_like_an_unknown_link(client, links, dev_db, guest):
    attend(client, links.issue(household=SECOND.id), SECOND.guests[0], RECEPTION)

    response = transfers(client, links.issue(household=FIRST.id), guest, ride(RECEPTION, "arrival"))

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert requests(dev_db, SECOND.guests[0]) == []


def test_logs_carry_no_name_typed_place_or_link_token(client, links, make_client):
    household = next(h for h in CAST.households if any(g.key == KNOWN_SEED_GUEST["key"] for g in h.guests))
    guest = next(g for g in household.guests if g.key == KNOWN_SEED_GUEST["key"])
    token = links.issue(household=household.id)
    admin = person(make_client, "admin-1")

    with logs.capture() as lines:
        attend(client, token, guest, RECEPTION)
        assert transfers(client, token, guest, ride(RECEPTION, "arrival")).status_code == 200
        assert admin.get(f"/api/households/{household.id}/rsvp").status_code == 200

    text = json.dumps(lines, ensure_ascii=False)
    assert {"transfer answered", "assistance requested"} <= {line["event"] for line in lines}
    for secret in (KNOWN_SEED_GUEST["name"], token, "Fakepur", "06:45", "[masked]"):
        assert secret not in text


def test_the_staff_panel_shows_transfers_only_to_enter_rsvps_or_request_assistance(client, links, make_client):
    household = next(h for h in CAST.households[1:] if household_proposers(CAST)[h.key] == "inviter-1")
    token = links.issue(household=household.id)
    one = household.guests[0]
    attend(client, token, one, RECEPTION)
    transfers(client, token, one, ride(RECEPTION, "arrival"))
    path = f"/api/households/{household.id}/rsvp"

    admin = person(make_client, "admin-1")
    mine = next(t for t in admin.get(path).json()["transfers"] if t["guest_id"] == str(one.id))
    first = mine["rides"][0]
    assert (first["need"]["place"], first["need"]["how"], first["request"], first["ceremony"]) == (
        PICKUP["place"], "app", "requested", "Reception")
    inviter = person(make_client, "inviter-1")
    assert "transfers" in inviter.get(path).json()  # Enter RSVPs, an Inviter default

    boss = person(make_client, "super-admin")
    assert boss.put("/api/rsvp-access/rules", json={"default_roles": []}).status_code == 200
    hidden = inviter.get(path).json()  # Record Attendance only
    assert "transfers" not in hidden and "Fakepur" not in json.dumps(hidden)
