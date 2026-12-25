"""RSVP status for staff and attendance recorded on a Household's behalf (Spec 4.3, #199):
`GET /api/households/{id}/rsvp`, `PUT /api/households/{id}/rsvp/attendance`, `GET /api/rsvp/summary`."""

import json
import uuid

import pytest

from conftest import query
from staff_harness import clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import logs
from wedding_api.permissions import REGISTRY
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast()
PROPOSERS = household_proposers(CAST)
FIRST = CAST.households[14]  # five Guests; Muhurtham and Reception; no seeded answers
SEVENTH = CAST.households[6]  # its last Guest is Excluded from the Muhurtham
MUHURTHAM, RECEPTION = str(ceremony_id("muhurtham")), str(ceremony_id("reception"))
MINE = next(h for h in CAST.households if PROPOSERS[h.key] == "inviter-1" and h is not CAST.households[0])
NOT_MINE = next(h for h in CAST.households if PROPOSERS[h.key] == "inviter-2")


def person(make_client, key):
    c = make_client()
    sign_in_as(c, key)
    return c


def pid(key):
    return str(staff_id(key))


def full_name(c, household):
    return c.get(f"/api/households/{household.id}").json()["name"]


def panel(c, household):
    return c.get(f"/api/households/{household.id}/rsvp")


def record(c, household, how, *answers):
    body = {"answers": [{"guest_id": str(g), "ceremony_id": str(cer), "answer": a} for g, cer, a in answers]}
    if how is not None:
        body["how"] = how
    return c.put(f"/api/households/{household.id}/rsvp/attendance", json=body)


def by_pair(response):
    assert response.status_code == 200, response.text
    return {(a["guest_id"], a["ceremony_id"]): a for a in response.json()["answers"]}


def rows(db):
    return query(db, "SELECT count(*) FROM attendance")[0][0]


def remove_enter_rsvps_default(make_client):
    """The Super Admin takes Enter RSVPs out of every Role's default."""
    boss = person(make_client, "super-admin")
    assert boss.put("/api/rsvp-access/rules", json={"default_roles": []}).status_code == 200


# --- Permissions ----------------------------------------------------------------------------------


def test_record_attendance_is_a_household_scoped_default_of_admins_and_inviters_only():
    entry = REGISTRY["record_attendance"]

    assert entry.household_scoped and entry.default_roles == frozenset({"admin", "inviter"})
    assert REGISTRY["enter_rsvps"].household_scoped


def test_admins_and_inviters_hold_enter_rsvps_and_record_attendance_from_the_start_and_coordinators_neither(make_client):
    for key in ("admin-1", "inviter-1"):
        held = set(person(make_client, key).get("/api/my-access").json()["permissions"])
        assert {"enter_rsvps", "record_attendance"} <= held, key
    coordinator = set(person(make_client, "coordinator-1").get("/api/my-access").json()["permissions"])
    assert not coordinator & {"enter_rsvps", "record_attendance"}


def test_the_enter_rsvps_rules_start_with_admins_and_inviters_holding_it(make_client):
    rules = person(make_client, "super-admin").get("/api/rsvp-access/rules").json()

    assert rules == {"default_roles": ["admin", "inviter"], "requester_roles": ["admin", "inviter"], "requester_people": []}


# --- The panel ------------------------------------------------------------------------------------


def test_the_panel_shows_who_is_invited_to_what_and_who_has_not_answered(make_client):
    admin = person(make_client, "admin-1")

    found = panel(admin, SEVENTH)

    assert found.status_code == 200, found.text
    body = found.json()
    assert body["household"] == {"id": str(SEVENTH.id), "name": full_name(admin, SEVENTH)}
    assert [c["id"] for c in body["ceremonies"]] == [MUHURTHAM, RECEPTION]
    last = next(g for g in body["guests"] if g["id"] == str(SEVENTH.guests[-1].id))
    assert last["name"] == SEVENTH.guests[-1].name and last["ceremonies"] == [RECEPTION]  # Excluded from the Muhurtham
    assert body["answers"] == []  # nobody has answered
    assert set(body) == {"household", "guests", "ceremonies", "answers", "stays", "travel", "transfers"}
    assert body["stays"] == body["travel"] == body["transfers"] == []
    assert all(set(g) == {"id", "name", "age_group", "ceremonies"} for g in body["guests"])


@pytest.mark.parametrize("how", ["phone", "in_person", "message"])
def test_attendance_is_recorded_on_behalf_with_how_it_was_heard(make_client, clock, dev_db, how):
    inviter = person(make_client, "inviter-1")
    guest = MINE.guests[0]

    saved = by_pair(record(inviter, MINE, how, (guest.id, RECEPTION, "attending")))

    assert saved[(str(guest.id), RECEPTION)] == {
        "guest_id": str(guest.id), "ceremony_id": RECEPTION, "answer": "attending",
        "by": {"kind": "staff", "name": "Nikhil Fakename"}, "at": clock.now.isoformat(), "on_behalf": True,
        "how": how, "overridden": False, "override": None,
    }
    assert by_pair(panel(inviter, MINE)) == saved
    [history] = query(
        dev_db,
        f"SELECT actor_id::text, how, link_id FROM household_history WHERE household_id = '{MINE.id}' AND action = 'attendance_answered' AND actor_id = '{pid('inviter-1')}'",
    )
    assert history == (pid("inviter-1"), how, None)


def test_the_household_link_shows_the_staff_persons_name_on_what_was_recorded(make_client, client):
    admin = person(make_client, "admin-1")
    record(admin, FIRST, "phone", (FIRST.guests[0].id, MUHURTHAM, "attending"))
    token = client.app.state.links.issue(household=FIRST.id)

    [answer] = client.get("/api/link/rsvp", headers={"X-Link-Token": token}).json()["answers"]

    assert answer["by"] == {"kind": "staff", "name": "Arvind Seedwell"} and answer["on_behalf"]
    assert "how" not in answer  # the families don't need it


@pytest.mark.parametrize("how, code", [(None, "required"), ("app", "invalid_how"), ("family_list", "invalid_how"), (7, "invalid_how")])
def test_recording_needs_how_it_was_heard(make_client, dev_db, how, code):
    before = rows(dev_db)

    refused = record(person(make_client, "admin-1"), FIRST, how, (FIRST.guests[0].id, MUHURTHAM, "attending"))

    assert (refused.status_code, refused.json()) == (422, {"error": "invalid_request", "fields": {"how": code}})
    assert rows(dev_db) == before


def test_a_bad_answer_is_refused_without_echoing_it(make_client, dev_db):
    refused = record(person(make_client, "admin-1"), FIRST, "phone", (FIRST.guests[0].id, MUHURTHAM, "maybe-so"))

    assert (refused.status_code, refused.json()) == (422, {"error": "invalid_request", "fields": {"answers": "unknown_answer"}})


@pytest.mark.parametrize("guest, ceremony", [
    (NOT_MINE.guests[0].id, RECEPTION),  # another Household's Guest
    (uuid.uuid4(), RECEPTION),
    (MINE.guests[0].id, str(ceremony_id("haldi"))),  # not invited
])
def test_a_guest_or_ceremony_outside_the_household_is_not_found_and_nothing_is_written(make_client, dev_db, guest, ceremony):
    before = rows(dev_db)

    refused = record(person(make_client, "admin-1"), MINE, "phone", (MINE.guests[0].id, RECEPTION, "attending"), (guest, ceremony, "attending"))

    assert (refused.status_code, refused.json()) == (404, {"error": "not_found"})
    assert rows(dev_db) == before


# --- Who may, and where ---------------------------------------------------------------------------


def test_an_inviter_without_enter_rsvps_sees_and_records_attendance_only(make_client):
    remove_enter_rsvps_default(make_client)
    inviter = person(make_client, "inviter-1")
    held = set(inviter.get("/api/my-access").json()["permissions"])
    assert "enter_rsvps" not in held and "record_attendance" in held

    saved = record(inviter, MINE, "in_person", (MINE.guests[0].id, RECEPTION, "not_attending"))

    assert saved.status_code == 200
    assert set(panel(inviter, MINE).json()) == {"household", "guests", "ceremonies", "answers"}  # no needs, requests, bookings or costs
    assert inviter.get("/api/rsvp/summary").status_code == 200


def test_a_holder_of_enter_rsvps_alone_may_see_and_record_in_their_reach(make_client, dev_db):
    boss = person(make_client, "super-admin")
    for permission in ("enter_rsvps", "reach_every_household"):
        made = boss.post(f"/api/access/people/{pid('coordinator-1')}/grants", json={"permission": permission})
        assert made.status_code in (200, 201), made.text
    coordinator = person(make_client, "coordinator-1")

    assert panel(coordinator, FIRST).status_code == 200
    assert record(coordinator, FIRST, "phone", (FIRST.guests[0].id, MUHURTHAM, "attending")).status_code == 200
    assert coordinator.get("/api/rsvp/summary").status_code == 200


@pytest.mark.parametrize("call", [
    lambda c, h: panel(c, h),
    lambda c, h: record(c, h, "phone", (h.guests[0].id, RECEPTION, "attending")),
])
def test_outside_the_circle_is_404_a_coordinator_403_and_a_stranger_401(make_client, dev_db, call):
    before = rows(dev_db)

    outside = call(person(make_client, "inviter-1"), NOT_MINE)
    coordinator = call(person(make_client, "coordinator-1"), NOT_MINE)
    stranger = call(make_client(), NOT_MINE)

    assert (outside.status_code, outside.json()) == (404, {"error": "not_found"})
    assert coordinator.status_code == 403 and stranger.status_code == 401
    assert NOT_MINE.family_name not in outside.text + coordinator.text + stranger.text
    assert rows(dev_db) == before


def test_a_removed_household_is_not_found(make_client):
    admin = person(make_client, "admin-1")
    assert admin.post(f"/api/households/{FIRST.id}/remove", json={}).status_code == 200

    assert panel(admin, FIRST).status_code == 404
    assert record(admin, FIRST, "phone", (FIRST.guests[0].id, RECEPTION, "attending")).status_code == 404
    assert str(FIRST.id) not in admin.get("/api/rsvp/summary").text


def test_an_overridden_answer_is_read_only_to_all_but_the_super_admin(make_client):
    boss, admin = person(make_client, "super-admin"), person(make_client, "admin-1")
    guest = FIRST.guests[0]
    target = f"{guest.id}:{MUHURTHAM}"
    made = boss.post("/api/overrides", json={"kind": "attendance", "target": target, "value": {"answer": "attending"}})
    assert made.status_code in (200, 201), made.text

    marked = by_pair(panel(admin, FIRST))[(str(guest.id), MUHURTHAM)]
    assert marked["overridden"] and marked["override"]["since"]
    refused = record(admin, FIRST, "phone", (guest.id, MUHURTHAM, "not_attending"))
    assert refused.status_code == 409 and refused.json()["error"] == "overridden"
    assert record(boss, FIRST, "phone", (guest.id, MUHURTHAM, "not_attending")).status_code == 200


# --- The summary ----------------------------------------------------------------------------------


def test_the_summary_counts_each_ceremony_and_gives_each_households_status(make_client):
    admin = person(make_client, "admin-1")

    body = admin.get("/api/rsvp/summary").json()

    assert set(body) == {"ceremonies", "households"}
    status = {h["id"]: h["status"] for h in body["households"]}
    assert status[str(CAST.households[10].id)] == "answered"  # seed: everyone, every Ceremony
    assert status[str(CAST.households[9].id)] == "partly"
    assert status[str(FIRST.id)] == "not_answered"
    for counts in body["ceremonies"]:
        assert set(counts) == {"id", "name", "date", "date_tba", "attending", "not_attending", "unanswered"}
    assert [c["id"] for c in body["ceremonies"]][-2:] == [MUHURTHAM, RECEPTION]


def test_the_summary_agrees_with_each_households_own_panel(make_client):
    inviter = person(make_client, "inviter-1")
    record(inviter, MINE, "phone", (MINE.guests[0].id, RECEPTION, "attending"))

    body = inviter.get("/api/rsvp/summary").json()

    assert {h["id"] for h in body["households"]} == {str(h.id) for h in CAST.households if PROPOSERS[h.key] == "inviter-1"}
    totals: dict = {}
    for row in body["households"]:
        one = inviter.get(f"/api/households/{row['id']}/rsvp").json()
        assert row["name"] == one["household"]["name"]
        invited = [(g["id"], c) for g in one["guests"] for c in g["ceremonies"]]
        answers = {(a["guest_id"], a["ceremony_id"]): a["answer"] for a in one["answers"]}
        assert (row["invited"], row["answered"]) == (len(invited), len(answers))
        for _, ceremony in invited:
            totals.setdefault(ceremony, {"attending": 0, "not_attending": 0, "unanswered": 0})
        for pair in invited:
            totals[pair[1]][answers.get(pair, "unanswered")] += 1
    assert totals == {
        c["id"]: {k: c[k] for k in ("attending", "not_attending", "unanswered")} for c in body["ceremonies"]
    }


def test_the_summary_is_refused_to_a_coordinator_and_a_stranger(make_client):
    assert person(make_client, "coordinator-1").get("/api/rsvp/summary").status_code == 403
    assert make_client().get("/api/rsvp/summary").status_code == 401


# --- Logs -----------------------------------------------------------------------------------------


def test_no_name_or_token_in_a_log_line(make_client, client):
    admin = person(make_client, "admin-1")
    known = CAST.households[0]
    token = client.app.state.links.issue(household=known.id)

    with logs.capture() as lines:
        record(admin, known, "message", (known.guests[0].id, RECEPTION, "attending"))
        panel(admin, known)
        admin.get("/api/rsvp/summary")

    text = json.dumps(lines, ensure_ascii=False)
    assert any(line["event"] == "attendance answered" for line in lines)
    assert KNOWN_SEED_GUEST["name"] not in text and token not in text and "[masked]" not in text


def test_request_assistance_alone_sees_no_attendance_answers(client, make_client):
    record(person(make_client, "admin-1"), FIRST, "phone", (FIRST.guests[0].id, MUHURTHAM, "attending"))
    boss = person(make_client, "super-admin")
    for permission in ("request_assistance", "reach_every_household"):
        made = boss.post(f"/api/access/people/{pid('coordinator-1')}/grants", json={"permission": permission})
        assert made.status_code in (200, 201), made.text

    response = panel(person(make_client, "coordinator-1"), FIRST)

    assert response.status_code == 200, response.text
    assert "answers" not in response.json() and "stays" in response.json()
