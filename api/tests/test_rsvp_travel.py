"""Travel Need per Travel Leg (Spec 4.3, #201): `PUT /api/link/rsvp/guests/{guest_id}/travel`, the
leg Assistance Requests, and what the link and the staff panel show. The derivation is table-tested
in test_travel_legs.py."""

import json

import pytest

from conftest import query
from staff_harness import clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from test_rsvp_stay import BOTH, CAST, FIRST, MUHURTHAM, NOT_FOUND, RECEPTION, SECOND, attend, links, person, read, stay  # noqa: F401
from wedding_api import logs, travel_legs
from wedding_api.seed_data import KNOWN_SEED_GUEST, household_proposers

# FIRST lives in Chennai; the Muhurtham is in Bengaluru and the Reception in Puducherry.
THERE = ("outbound", "Chennai", "Bengaluru")
ON = ("between", "Bengaluru", "Puducherry")
BACK = ("return", "Puducherry", "Chennai")
ONE = FIRST.guests[0]


@pytest.fixture
def gateway():
    """Bengaluru gets a Gateway, as Spec 6.1 will add one."""
    def add():
        travel_legs.set_gateway_provider(lambda conn, city: ["Bengaluru airport"] if city == "Bengaluru" else [])

    yield add
    travel_legs.set_gateway_provider(travel_legs.no_gateways)


def travel(client, token, guest, *answers):
    body = {"legs": [{"direction": d, "from": a, "to": b, "need": need} for (d, a, b), need in answers]}
    return client.put(f"/api/link/rsvp/guests/{getattr(guest, 'id', guest)}/travel", headers={"X-Link-Token": token}, json=body)


def legs(response, guest=ONE):
    """{(direction, from, to): (need, request)} of one Guest."""
    assert response.status_code == 200, response.text
    found = next(t for t in response.json()["travel"] if t["guest_id"] == str(guest.id))
    return {(x["direction"], x["from"], x["to"]): (x["need"] and x["need"]["value"], x["request"]) for x in found["legs"]}


def requests(db, guest=ONE):
    return sorted(
        (tuple(json.loads(r[0])), r[1])
        for r in query(db, f"SELECT source, state FROM assistance_requests WHERE guest_id = '{guest.id}' AND kind = 'leg'")
    )


def key(leg):
    return (leg[0], leg[1].lower(), leg[2].lower())


def coming(client, links, *ceremonies, guest=ONE):
    token = links.issue(household=FIRST.id)
    attend(client, token, guest, *(ceremonies or (MUHURTHAM, RECEPTION)))
    return token


def test_each_attending_guest_is_asked_about_each_leg_of_their_dated_ceremonies(client, links, dev_db):
    token = coming(client, links)
    other = FIRST.guests[1]
    attend(client, token, other, RECEPTION)

    body = read(client, token)

    assert legs(body) == {THERE: (None, None), ON: (None, None), BACK: (None, None)}
    assert legs(body, other) == {("outbound", "Chennai", "Puducherry"): (None, None), BACK: (None, None)}
    assert [t["guest_id"] for t in body.json()["travel"]] == sorted(
        [str(ONE.id), str(other.id)], key=lambda i: next(g.name for g in FIRST.guests if str(g.id) == i).lower() + i)
    assert body.json()["travel"][0]["home_known"] is True


def test_without_a_home_city_only_the_journeys_between_ceremonies_are_asked(client, links, dev_db):
    token = coming(client, links)
    query(dev_db, f"UPDATE households SET home_city = NULL WHERE id = '{FIRST.id}'")

    body = read(client, token)

    assert legs(body) == {ON: (None, None)}
    assert body.json()["travel"][0]["home_known"] is False


def test_a_leg_answer_is_saved_with_who_gave_it_and_a_history_entry(client, links, clock, dev_db):
    token = coming(client, links)

    saved = travel(client, token, ONE, (THERE, "self_arranged"), (ON, "host_arranged"))

    assert legs(saved) == {THERE: ("self_arranged", None), ON: ("host_arranged", "requested"), BACK: (None, None)}
    need = saved.json()["travel"][0]["legs"][0]["need"]
    assert need == {"value": "self_arranged", "by": {"kind": "household_link"}, "at": clock.now.isoformat(), "on_behalf": False}
    history = query(dev_db, f"SELECT changes FROM household_history WHERE household_id = '{FIRST.id}' AND action = 'travel_answered'")
    assert sorted((h[0]["travel_leg"]["new"], h[0]["travel_need"]["new"]) for h in history) == [
        ("Bengaluru to Puducherry", "host_arranged"), ("Chennai to Bengaluru", "self_arranged")]
    assert legs(read(client, token)) == legs(saved)


def test_host_arranged_makes_one_request_and_changing_away_withdraws_it(client, links, clock, dev_db):
    token = coming(client, links)
    travel(client, token, ONE, (ON, "host_arranged"))
    clock.advance(days=1)
    travel(client, token, ONE, (ON, "host_arranged"))
    assert requests(dev_db) == [(key(ON), "requested")]

    clock.advance(days=1)
    saved = travel(client, token, ONE, (ON, "not_needed"))

    assert legs(saved)[ON] == ("not_needed", "withdrawn")
    assert requests(dev_db) == [(key(ON), "withdrawn")]
    clock.advance(days=1)
    travel(client, token, ONE, (ON, "host_arranged"))
    assert requests(dev_db) == [(key(ON), "requested"), (key(ON), "withdrawn")]


def test_a_stale_answer_is_hidden_from_the_link_and_its_request_withdrawn(client, links, make_client, clock, dev_db):
    token = coming(client, links)
    travel(client, token, ONE, (ON, "host_arranged"), (BACK, "self_arranged"))
    clock.advance(days=1)

    saved = attend(client, token, ONE, MUHURTHAM, answer="not_attending")

    assert legs(saved) == {("outbound", "Chennai", "Puducherry"): (None, None), BACK: ("self_arranged", None)}
    assert requests(dev_db) == [(key(ON), "withdrawn")]
    admin = person(make_client, "admin-1")
    mine = admin.get(f"/api/households/{FIRST.id}/rsvp").json()["travel"]
    assert [(s["from"], s["to"], s["need"]["value"], s["request"]) for s in mine[0]["stale"]] == [
        ("Bengaluru", "Puducherry", "host_arranged", "withdrawn")]

    clock.advance(days=1)  # coming again: the leg and its request are back
    assert legs(attend(client, token, ONE, MUHURTHAM))[ON] == ("host_arranged", "requested")


def test_a_schedule_change_moving_a_city_hides_the_answer_and_the_next_save_withdraws_its_request(client, links, clock, dev_db):
    token = coming(client, links)
    travel(client, token, ONE, (ON, "host_arranged"))
    query(dev_db, f"UPDATE ceremonies SET city = 'Mysuru' WHERE id = '{MUHURTHAM}'")
    clock.advance(days=1)

    moved = read(client, token)

    assert legs(moved) == {("outbound", "Chennai", "Mysuru"): (None, None), ("between", "Mysuru", "Puducherry"): (None, None), BACK: (None, None)}
    assert requests(dev_db) == [(key(ON), "requested")]  # until the next save for this Guest
    assert stay(client, token, ONE, {"window": BOTH}).status_code == 200
    assert requests(dev_db) == [(key(ON), "withdrawn")]


def test_a_gateway_splits_an_answered_leg_and_both_parts_take_its_answer(client, links, clock, dev_db, gateway, make_client):
    token = coming(client, links)
    travel(client, token, ONE, (THERE, "host_arranged"))
    gateway()
    first = ("outbound", "Chennai", "Bengaluru airport")
    second = ("outbound", "Bengaluru airport", "Bengaluru")

    body = read(client, token)

    found = legs(body)
    assert (found[first], found[second]) == (("host_arranged", "requested"), ("host_arranged", "requested"))
    assert THERE not in found
    parts = {(x["from"], x["to"]): x["split_from"] for x in body.json()["travel"][0]["legs"]}
    assert parts[first[1:]] == parts[second[1:]] == {"from": "Chennai", "to": "Bengaluru"}
    assert person(make_client, "admin-1").get(f"/api/households/{FIRST.id}/rsvp").json()["travel"][0]["stale"] == []

    clock.advance(days=1)  # the next save gives each part its own request
    saved = travel(client, token, ONE, (first, "self_arranged"))
    assert (legs(saved)[first], legs(saved)[second]) == (("self_arranged", None), ("host_arranged", "requested"))
    assert requests(dev_db) == [(key(second), "requested"), (key(THERE), "withdrawn")]
    split = {(x["from"], x["to"]): x["split_from"] for x in saved.json()["travel"][0]["legs"]}
    assert split[first[1:]] is None and split[second[1:]] == {"from": "Chennai", "to": "Bengaluru"}  # still to check


def test_a_guest_link_answers_for_any_guest_of_its_household(client, links):
    own, other = FIRST.guests[0], FIRST.guests[1]
    token = links.issue(household=FIRST.id, guest=own.id)
    attend(client, token, other, MUHURTHAM)

    saved = travel(client, token, other, (("return", "Bengaluru", "Chennai"), "host_arranged"))

    assert legs(saved, other)[("return", "Bengaluru", "Chennai")] == ("host_arranged", "requested")


def test_legs_are_asked_only_of_a_guest_attending_a_dated_ceremony(client, links, dev_db):
    token = links.issue(household=FIRST.id)
    response = travel(client, token, ONE, (THERE, "host_arranged"))
    assert (response.status_code, response.json()) == (409, {"error": "travel_not_open"})
    assert read(client, token).json()["travel"] == []


def test_a_leg_that_is_not_theirs_refuses_the_whole_save(client, links, dev_db):
    token = coming(client, links, RECEPTION)

    response = travel(client, token, ONE, (BACK, "host_arranged"), (ON, "host_arranged"))

    assert (response.status_code, response.json()) == (409, {"error": "travel_leg_changed"})
    assert query(dev_db, "SELECT count(*) FROM travel_needs WHERE how = 'app'")[0][0] == 0
    assert requests(dev_db) == []


@pytest.mark.parametrize("body, code", [
    ([], "invalid_body"),
    ({}, "invalid_body"),
    ({"legs": []}, "invalid_body"),
    ({"legs": [{"direction": "return", "from": "Puducherry", "to": "Chennai"}]}, "invalid_body"),
    ({"legs": [{"direction": "sideways", "from": "Puducherry", "to": "Chennai", "need": "not_needed"}]}, "invalid_body"),
    ({"legs": [{"direction": "return", "from": 1, "to": "Chennai", "need": "not_needed"}]}, "invalid_body"),
    ({"legs": [{"direction": "return", "from": "Puducherry", "to": "Chennai", "need": "jet-SECRET"}]}, "unknown_need"),
    ({"legs": [{"direction": "return", "from": "Puducherry", "to": "Chennai", "need": "not_needed"}] * 2}, "duplicate_answer"),
])
def test_a_wrong_travel_body_is_refused_without_echoing_it(client, links, body, code):
    token = coming(client, links)

    response = client.put(f"/api/link/rsvp/guests/{ONE.id}/travel", headers={"X-Link-Token": token}, json=body)

    assert (response.status_code, response.json()) == (422, {"error": code})


@pytest.mark.parametrize("guest", [SECOND.guests[0].id, "00000000-0000-0000-0000-000000000000", "nonsense"])
def test_a_guest_outside_the_household_is_like_an_unknown_link(client, links, dev_db, guest):
    attend(client, links.issue(household=SECOND.id), SECOND.guests[0], RECEPTION)

    response = travel(client, links.issue(household=FIRST.id), guest, (BACK, "host_arranged"))

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert requests(dev_db, SECOND.guests[0]) == []


def test_logs_carry_no_name_city_or_link_token(client, links):
    household = next(h for h in CAST.households if any(g.key == KNOWN_SEED_GUEST["key"] for g in h.guests))
    guest = next(g for g in household.guests if g.key == KNOWN_SEED_GUEST["key"])
    token = links.issue(household=household.id)

    with logs.capture() as lines:
        attend(client, token, guest, RECEPTION)
        asked = next(t for t in read(client, token).json()["travel"] if t["guest_id"] == str(guest.id))["legs"]
        leg = asked[0]
        assert travel(client, token, guest, ((leg["direction"], leg["from"], leg["to"]), "host_arranged")).status_code == 200

    text = json.dumps(lines, ensure_ascii=False)
    assert {"travel answered", "assistance requested"} <= {line["event"] for line in lines}
    for secret in (KNOWN_SEED_GUEST["name"], token, "Puducherry", "[masked]"):
        assert secret not in text


def test_the_staff_panel_shows_travel_only_to_enter_rsvps_or_request_assistance(client, links, make_client):
    household = next(h for h in CAST.households[1:] if household_proposers(CAST)[h.key] == "inviter-1")
    token = links.issue(household=household.id)
    one = household.guests[0]
    attend(client, token, one, RECEPTION)
    path = f"/api/households/{household.id}/rsvp"

    admin = person(make_client, "admin-1")
    mine = next(t for t in admin.get(path).json()["travel"] if t["guest_id"] == str(one.id))
    assert mine["legs"] and mine["stale"] == []
    inviter = person(make_client, "inviter-1")
    assert "travel" in inviter.get(path).json()  # Enter RSVPs, an Inviter default

    boss = person(make_client, "super-admin")
    assert boss.put("/api/rsvp-access/rules", json={"default_roles": []}).status_code == 200
    assert "travel" not in inviter.get(path).json()  # Record Attendance only
