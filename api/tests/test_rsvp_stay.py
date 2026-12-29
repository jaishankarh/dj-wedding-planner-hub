"""Stay Window, Stay Need and stay Assistance Requests (Spec 4.3, #200):
`PUT /api/link/rsvp/guests/{guest_id}/stay`, and what the link and the staff panel show of them."""

import json

import pytest

from conftest import query
from staff_harness import clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import logs
from wedding_api.permissions import REGISTRY
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers

CAST = build_cast()
FIRST = CAST.households[14]  # five Guests; Muhurtham (14 Feb) and Reception (16 Feb); no seeded answers
SECOND = CAST.households[1]
MUHURTHAM, RECEPTION, HALDI = (str(ceremony_id(k)) for k in ("muhurtham", "reception", "haldi"))
NOT_FOUND = {"error": "link_not_found"}
BOTH = {"arrival": "2027-02-13", "departure": "2027-02-16"}


@pytest.fixture
def links(client):
    return client.app.state.links


def read(client, token):
    return client.get("/api/link/rsvp", headers={"X-Link-Token": token})


def attend(client, token, guest, *ceremonies, answer="attending"):
    body = {"answers": [{"guest_id": str(guest.id), "ceremony_id": c, "answer": answer} for c in ceremonies]}
    response = client.put("/api/link/rsvp/attendance", headers={"X-Link-Token": token}, json=body)
    assert response.status_code == 200, response.text
    return response


def stay(client, token, guest, body):
    guest_id = getattr(guest, "id", guest)
    return client.put(f"/api/link/rsvp/guests/{guest_id}/stay", headers={"X-Link-Token": token}, json=body)


def stays(response):
    assert response.status_code == 200, response.text
    return {s["guest_id"]: s for s in response.json()["stays"]}


def requests(db, guest):
    return [
        tuple(r) for r in query(
            db, f"SELECT kind, state, actor_kind, how FROM assistance_requests WHERE guest_id = '{guest.id}' ORDER BY requested_at, state"
        )
    ]


def counts(db):
    return tuple(query(db, f"SELECT count(*) FROM {t}")[0][0] for t in ("stay_windows", "stay_needs", "assistance_requests"))


def test_stay_questions_open_for_a_guest_attending_a_dated_ceremony_only(client, links, dev_db):
    token = links.issue(household=FIRST.id)
    one, two, three = FIRST.guests[:3]
    query(dev_db, f"UPDATE household_invitations SET ceremony_id = '{HALDI}' WHERE household_id = '{FIRST.id}' AND ceremony_id = '{RECEPTION}'")
    assert stays(read(client, token)) == {}

    attend(client, token, one, MUHURTHAM)
    attend(client, token, two, HALDI)  # Date to be announced
    attend(client, token, three, MUHURTHAM, answer="not_attending")

    found = stays(read(client, token))
    assert found == {
        str(one.id): {"guest_id": str(one.id), "open": True, "first_date": "2027-02-14", "last_date": "2027-02-14",
                      "window": None, "need": None, "request": None, "misses_ceremony": False},
        str(two.id): {"guest_id": str(two.id), "open": False, "first_date": None, "last_date": None,
                      "window": None, "need": None, "request": None, "misses_ceremony": False},
    }
    before = counts(dev_db)
    for guest in (two, three, FIRST.guests[3]):
        response = stay(client, token, guest, {"need": "host_arranged"})
        assert (response.status_code, response.json()) == (409, {"error": "stay_not_open"})
    assert counts(dev_db) == before


def test_a_stay_window_is_saved_with_who_gave_it_and_a_history_entry(client, links, clock, dev_db):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM, RECEPTION)

    saved = stays(stay(client, token, one, {"window": BOTH}))[str(one.id)]

    assert saved["window"] == {**BOTH, "by": {"kind": "household_link"}, "at": clock.now.isoformat(), "on_behalf": False}
    assert saved["need"] is None
    history = query(dev_db, f"SELECT changes FROM household_history WHERE household_id = '{FIRST.id}' AND action = 'stay_answered'")
    assert len(history) == 1
    assert history[0][0]["arrival"] == {"old": None, "new": "2027-02-13"}


def test_arriving_and_leaving_the_same_day_is_one_date(client, links):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM)

    saved = stays(stay(client, token, one, {"window": {"arrival": "2027-02-14", "departure": "2027-02-14"}}))

    assert saved[str(one.id)]["window"]["departure"] == "2027-02-14"


@pytest.mark.parametrize("window", [
    {"arrival": "2027-02-15", "departure": "2027-02-17"},  # after the Muhurtham
    {"arrival": "2027-02-13", "departure": "2027-02-15"},  # before the Reception
])
def test_a_stay_window_must_cover_the_dated_ceremonies_the_guest_attends(client, links, dev_db, window):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM, RECEPTION)
    before = counts(dev_db)

    response = stay(client, token, one, {"window": window, "need": "host_arranged"})

    assert (response.status_code, response.json()) == (422, {"error": "stay_window_misses_ceremony"})
    assert counts(dev_db) == before


@pytest.mark.parametrize("body, code", [
    ([], "invalid_body"),
    ({}, "invalid_body"),
    ({"need": "hotel-SECRET"}, "unknown_need"),
    ({"need": "host_arranged", "extra": 1}, "invalid_body"),
    ({"window": {"arrival": "2027-02-13"}}, "invalid_body"),
    ({"window": {"arrival": "soon", "departure": "2027-02-16"}}, "invalid_dates"),
    ({"window": {"arrival": "2027-02-17", "departure": "2027-02-13"}}, "invalid_dates"),
    ({"window": {"arrival": "2007-02-13", "departure": "2027-02-16"}}, "invalid_dates"),
])
def test_a_wrong_stay_body_is_refused_without_echoing_it(client, links, dev_db, body, code):
    token = links.issue(household=FIRST.id)
    attend(client, token, FIRST.guests[0], MUHURTHAM)
    before = counts(dev_db)

    response = stay(client, token, FIRST.guests[0], body)

    assert (response.status_code, response.json()) == (422, {"error": code})
    assert counts(dev_db) == before


def test_host_arranged_makes_one_request_and_changing_away_withdraws_it(client, links, clock, dev_db):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM)

    saved = stays(stay(client, token, one, {"need": "host_arranged"}))[str(one.id)]
    assert (saved["need"]["value"], saved["request"]) == ("host_arranged", "requested")
    clock.advance(days=1)
    stay(client, token, one, {"need": "host_arranged"})
    assert requests(dev_db, one) == [("stay", "requested", "household_link", "app")]

    clock.advance(days=1)
    saved = stays(stay(client, token, one, {"need": "self_arranged"}))[str(one.id)]
    assert saved["request"] == "withdrawn"
    assert requests(dev_db, one) == [("stay", "withdrawn", "household_link", "app")]

    clock.advance(days=1)
    saved = stays(stay(client, token, one, {"need": "host_arranged"}))[str(one.id)]
    assert saved["request"] == "requested"
    assert [r[1] for r in requests(dev_db, one)] == ["withdrawn", "requested"]


def test_not_attending_any_dated_ceremony_withdraws_the_request_and_attending_again_restores_it(client, links, clock, dev_db):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM)
    stay(client, token, one, {"need": "host_arranged"})

    clock.advance(days=1)
    assert stays(attend(client, token, one, MUHURTHAM, answer="not_attending")) == {}
    assert [r[1] for r in requests(dev_db, one)] == ["withdrawn"]

    clock.advance(days=1)
    assert stays(attend(client, token, one, MUHURTHAM))[str(one.id)]["request"] == "requested"
    assert [r[1] for r in requests(dev_db, one)] == ["withdrawn", "requested"]


def test_a_guest_link_sets_both_for_any_guest_of_its_household(client, links):
    own, other = FIRST.guests[0], FIRST.guests[1]
    token = links.issue(household=FIRST.id, guest=own.id)
    attend(client, token, other, MUHURTHAM)

    saved = stays(stay(client, token, other, {"window": BOTH, "need": "host_arranged"}))[str(other.id)]

    assert saved["need"]["by"] == {"kind": "guest_link", "name": own.name}
    assert saved["request"] == "requested"


@pytest.mark.parametrize("guest", [SECOND.guests[0].id, "00000000-0000-0000-0000-000000000000", "nonsense"])
def test_a_guest_outside_the_household_is_like_an_unknown_link(client, links, dev_db, guest):
    attend(client, links.issue(household=SECOND.id), SECOND.guests[0], RECEPTION)
    before = counts(dev_db)

    response = stay(client, links.issue(household=FIRST.id), guest, {"need": "host_arranged"})

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert counts(dev_db) == before


def test_logs_carry_no_name_and_no_link_token(client, links):
    household = next(h for h in CAST.households if any(g.key == KNOWN_SEED_GUEST["key"] for g in h.guests))
    guest = next(g for g in household.guests if g.key == KNOWN_SEED_GUEST["key"])
    token = links.issue(household=household.id)

    with logs.capture() as lines:
        attend(client, token, guest, RECEPTION)
        assert stay(client, token, guest, {"window": BOTH, "need": "host_arranged"}).status_code == 200

    text = json.dumps(lines, ensure_ascii=False)
    assert {"stay answered", "assistance requested"} <= {line["event"] for line in lines}
    assert KNOWN_SEED_GUEST["name"] not in text and token not in text and "[masked]" not in text


# --- Staff -----------------------------------------------------------------------------------------


def person(make_client, key):
    c = make_client()
    sign_in_as(c, key)
    return c


def test_request_assistance_is_a_household_scoped_admin_default():
    entry = REGISTRY["request_assistance"]

    assert entry.household_scoped and entry.default_roles == frozenset({"admin"})
    # It opens the needs to read; no screen or route lets staff enter them yet (#203).
    assert entry.description.startswith("See travel, stay and transfer answers")


def test_enter_rsvps_does_not_promise_that_staff_enter_travel_stay_or_transfers():
    description = REGISTRY["enter_rsvps"].description

    assert "whole RSVP" not in description
    assert "see its travel, stay and transfer answers" in description  # to read only, until #203


def test_the_staff_panel_shows_stays_only_to_enter_rsvps_or_request_assistance(client, links, make_client):
    household = next(h for h in CAST.households[1:] if household_proposers(CAST)[h.key] == "inviter-1")
    token = links.issue(household=household.id)
    one = household.guests[0]
    attend(client, token, one, RECEPTION)
    stay(client, token, one, {"window": BOTH, "need": "host_arranged"})
    path = f"/api/households/{household.id}/rsvp"

    shown = stays(person(make_client, "admin-1").get(path))[str(one.id)]
    assert (shown["need"]["value"], shown["need"]["how"], shown["request"]) == ("host_arranged", "app", "requested")
    inviter = person(make_client, "inviter-1")
    assert "stays" in inviter.get(path).json()  # Enter RSVPs, an Inviter default

    boss = person(make_client, "super-admin")
    assert boss.put("/api/rsvp-access/rules", json={"default_roles": []}).status_code == 200
    assert "stays" not in inviter.get(path).json()  # Record Attendance only
    recorded = inviter.put(f"{path}/attendance", json={"how": "phone", "answers": [
        {"guest_id": str(one.id), "ceremony_id": RECEPTION, "answer": "attending"}]})
    assert recorded.status_code == 200 and "stays" not in recorded.json()
    assert "stays" in person(make_client, "admin-1").get(path).json()  # an Admin still has Request Assistance


# --- Removal, re-sync and a window that no longer covers ------------------------------------------


@pytest.mark.parametrize("what", ["guest", "household"])
def test_removing_a_guest_or_the_household_withdraws_their_requests(client, links, make_client, dev_db, what):
    token = links.issue(household=FIRST.id)
    one, two = FIRST.guests[:2]
    attend(client, token, one, MUHURTHAM)
    attend(client, token, two, MUHURTHAM)
    stay(client, token, one, {"need": "host_arranged"})
    stay(client, token, two, {"need": "host_arranged"})
    path = f"/api/households/{FIRST.id}" + (f"/guests/{one.id}" if what == "guest" else "")

    removed = person(make_client, "admin-1").post(f"{path}/remove", json={})

    assert removed.status_code == 200, removed.text
    assert [r[1] for r in requests(dev_db, one)] == ["withdrawn"]
    assert [r[1] for r in requests(dev_db, two)] == (["requested"] if what == "guest" else ["withdrawn"])


def test_any_attendance_save_naming_a_guest_withdraws_their_stale_requests(client, links, dev_db):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM, RECEPTION)
    ride = {"ceremony_id": MUHURTHAM, "kind": "to_ceremony", "need": "needed",
            "place": "Station", "city": "Bengaluru", "time": "07:00"}
    client.put(f"/api/link/rsvp/guests/{one.id}/transfers", headers={"X-Link-Token": token}, json={"transfers": [ride]})
    assert [r[:2] for r in requests(dev_db, one)] == [("transfer", "requested")]
    query(dev_db, f"UPDATE household_invitations SET ceremony_id = '{HALDI}' WHERE household_id = '{FIRST.id}' AND ceremony_id = '{MUHURTHAM}'")

    attend(client, token, one, RECEPTION)  # the same answer again

    assert [r[:2] for r in requests(dev_db, one)] == [("transfer", "withdrawn")]


def test_a_window_that_stops_covering_is_flagged_and_blocks_nothing(client, links, make_client):
    token = links.issue(household=FIRST.id)
    one = FIRST.guests[0]
    attend(client, token, one, MUHURTHAM)
    assert stays(stay(client, token, one, {"window": {"arrival": "2027-02-13", "departure": "2027-02-14"}}))[str(one.id)]["misses_ceremony"] is False

    saved = stays(attend(client, token, one, RECEPTION))[str(one.id)]

    assert saved["misses_ceremony"] is True
    assert stays(stay(client, token, one, {"need": "host_arranged"}))[str(one.id)]["misses_ceremony"] is True
    shown = stays(person(make_client, "admin-1").get(f"/api/households/{FIRST.id}/rsvp"))[str(one.id)]
    assert shown["misses_ceremony"] is True
