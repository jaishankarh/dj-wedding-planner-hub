"""Attendance on the links (Spec 4.3, #196): `GET /api/link/rsvp` and `PUT /api/link/rsvp/attendance`."""

import json

import pytest

from conftest import query
from staff_harness import Clock, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import logs, rsvp
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast, staff_id

CAST = build_cast()
FIRST = CAST.households[14]  # five Guests; Muhurtham and Reception; no seeded answers
SECOND = CAST.households[1]  # Reception only; its first Guest alone to the Muhurtham; no seeded answers
SEVENTH = CAST.households[6]  # both; its last Guest Excluded from the Muhurtham; no seeded answers
MUHURTHAM, RECEPTION, HALDI = (str(ceremony_id(k)) for k in ("muhurtham", "reception", "haldi"))
NOT_FOUND = {"error": "link_not_found"}


@pytest.fixture
def links(client):
    return client.app.state.links


def read(client, token):
    return client.get("/api/link/rsvp", headers={"X-Link-Token": token})


def put(client, token, *answers):
    body = {"answers": [{"guest_id": str(g), "ceremony_id": str(c), "answer": a} for g, c, a in answers]}
    return put_body(client, token, body)


def put_body(client, token, body):
    return client.put("/api/link/rsvp/attendance", headers={"X-Link-Token": token}, json=body)


def answers(response):
    assert response.status_code == 200, response.text
    return {(a["guest_id"], a["ceremony_id"]): a for a in response.json()["answers"]}


def rows(db):
    return query(db, "SELECT count(*) FROM attendance")[0][0]


def history_count(db, household):
    return query(db, f"SELECT count(*) FROM household_history WHERE household_id = '{household.id}' AND action = 'attendance_answered'")[0][0]


def test_a_household_link_answers_any_of_its_guests_and_no_answer_stays_apart_from_not_attending(client, links, clock):
    token = links.issue(household=FIRST.id)
    one, two = FIRST.guests[0], FIRST.guests[1]
    assert answers(read(client, token)) == {}

    saved = answers(put(client, token, (one.id, MUHURTHAM, "attending"), (two.id, RECEPTION, "not_attending")))

    assert set(saved) == {(str(one.id), MUHURTHAM), (str(two.id), RECEPTION)}
    assert saved[(str(one.id), MUHURTHAM)] == {
        "guest_id": str(one.id), "ceremony_id": MUHURTHAM, "answer": "attending",
        "by": {"kind": "household_link"}, "at": clock.now.isoformat(), "on_behalf": False, "overridden": False,
    }
    assert saved[(str(two.id), RECEPTION)]["answer"] == "not_attending"
    assert answers(read(client, token)) == saved


def test_a_guest_link_answers_for_its_whole_household_and_is_named(client, links):
    own, other = FIRST.guests[0], FIRST.guests[1]  # the first Guest of a seed Household is always an adult
    token = links.issue(household=FIRST.id, guest=own.id)

    saved = answers(put(client, token, (other.id, MUHURTHAM, "attending")))

    assert saved[(str(other.id), MUHURTHAM)]["by"] == {"kind": "guest_link", "name": own.name}


def test_an_answer_can_be_changed_at_any_time_and_only_a_change_writes(client, links, clock, dev_db):
    token = links.issue(household=FIRST.id)
    guest = FIRST.guests[0]
    put(client, token, (guest.id, MUHURTHAM, "attending"))
    first_at = clock.now.isoformat()
    clock.advance(days=400)  # long after any RSVP Deadline

    again = answers(put(client, links.issue(household=FIRST.id, guest=guest.id), (guest.id, MUHURTHAM, "attending")))
    assert again[(str(guest.id), MUHURTHAM)]["at"] == first_at
    assert again[(str(guest.id), MUHURTHAM)]["by"]["kind"] == "household_link"
    assert history_count(dev_db, FIRST) == 1

    changed = answers(put(client, token, (guest.id, MUHURTHAM, "not_attending")))
    assert changed[(str(guest.id), MUHURTHAM)]["answer"] == "not_attending"
    assert history_count(dev_db, FIRST) == 2


def test_a_ceremony_still_to_be_announced_takes_answers(client, links, dev_db):
    query(dev_db, f"UPDATE household_invitations SET ceremony_id = '{HALDI}' WHERE household_id = '{FIRST.id}' AND ceremony_id = '{RECEPTION}'")

    saved = answers(put(client, links.issue(household=FIRST.id), (FIRST.guests[0].id, HALDI, "attending")))

    assert (str(FIRST.guests[0].id), HALDI) in saved


@pytest.mark.parametrize("case", ["excluded", "not_invited", "unknown_ceremony", "unknown_guest", "other_household_guest"])
def test_an_answer_outside_the_invitations_is_refused_and_nothing_is_written(client, links, dev_db, case):
    token = links.issue(household=SEVENTH.id)
    bad = {
        "excluded": (SEVENTH.guests[-1].id, MUHURTHAM),
        "not_invited": (SEVENTH.guests[0].id, HALDI),
        "unknown_ceremony": (SEVENTH.guests[0].id, "00000000-0000-0000-0000-000000000000"),
        "unknown_guest": ("00000000-0000-0000-0000-000000000000", RECEPTION),
        "other_household_guest": (FIRST.guests[0].id, RECEPTION),
    }[case]
    before = rows(dev_db)

    response = put(client, token, (SEVENTH.guests[0].id, RECEPTION, "attending"), (*bad, "attending"))

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert rows(dev_db) == before and history_count(dev_db, SEVENTH) == 0


@pytest.mark.parametrize(
    "body, code",
    [
        ([], "invalid_body"),
        ({}, "invalid_body"),
        ({"answers": []}, "invalid_body"),
        ({"answers": "all"}, "invalid_body"),
        ({"answers": [{"guest_id": "x", "ceremony_id": "y", "answer": "attending"}]}, "invalid_body"),
        ({"answers": [{"guest_id": str(FIRST.guests[0].id), "answer": "attending"}]}, "invalid_body"),
        ({"answers": [{"guest_id": str(FIRST.guests[0].id), "ceremony_id": MUHURTHAM, "answer": "perhaps-SECRET"}]}, "unknown_answer"),
        ({"answers": [{"guest_id": str(FIRST.guests[0].id), "ceremony_id": MUHURTHAM, "answer": a} for a in ("attending", "not_attending")]}, "duplicate_answer"),
    ],
)
def test_a_wrong_body_is_refused_without_echoing_it(client, links, dev_db, body, code):
    before = rows(dev_db)

    response = put_body(client, links.issue(household=FIRST.id), body)

    assert (response.status_code, response.json()) == (422, {"error": code})
    assert rows(dev_db) == before


@pytest.mark.parametrize("gone", ["household", "guest", "proposed", "minor"])
def test_a_link_whose_household_or_guest_is_gone_neither_reads_nor_writes(client, links, dev_db, gone):
    guest = FIRST.guests[0]
    token = links.issue(household=FIRST.id, guest=guest.id)
    changes = {
        "household": f"UPDATE households SET removed_at = now() WHERE id = '{FIRST.id}'",
        "guest": f"UPDATE guests SET removed_at = now() WHERE id = '{guest.id}'",
        "minor": f"UPDATE guests SET stated_age = 10, birth_date = NULL WHERE id = '{guest.id}'",  # not through the app, so not revoked
        "proposed": f"UPDATE households SET planning_status = 'proposed', accepted_at = NULL, accepted_by = NULL WHERE id = '{FIRST.id}'",
    }
    query(dev_db, changes[gone])
    before = rows(dev_db)

    for response in (read(client, token), put(client, token, (FIRST.guests[1].id, RECEPTION, "attending"))):
        assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert rows(dev_db) == before


def test_an_answer_for_a_ceremony_no_longer_invited_to_is_kept_but_not_shown(client, links, dev_db):
    token = links.issue(household=FIRST.id)
    put(client, token, (FIRST.guests[0].id, MUHURTHAM, "attending"))
    before = rows(dev_db)
    query(dev_db, f"UPDATE household_invitations SET ended_at = now() WHERE household_id = '{FIRST.id}' AND ceremony_id = '{MUHURTHAM}'")

    assert answers(read(client, token)) == {}
    assert rows(dev_db) == before


def test_a_link_revoked_while_its_answer_was_on_the_way_writes_nothing(client, links, dev_db):
    scope = links.resolve(links.issue(household=FIRST.id))
    links.revoke(scope.link_id)
    before = rows(dev_db)
    answer = {"guest_id": str(FIRST.guests[0].id), "ceremony_id": MUHURTHAM, "answer": "attending"}

    with pytest.raises(rsvp.OutOfScope), client.app.state.engine.begin() as conn:
        rsvp.answer_attendance(conn, rsvp.Actor.of_link(scope), FIRST.id, [answer])
    assert rows(dev_db) == before


def history(client, household):
    admin = client
    sign_in_as(admin, "super-admin")
    response = admin.get(f"/api/households/{household.id}/history?limit=50")
    assert response.status_code == 200, response.text
    return [e for e in response.json()["entries"] if e["action"] == "attendance_answered"]


def test_each_change_is_in_the_household_history_naming_the_link(client, links, make_client):
    own, guest = FIRST.guests[0], FIRST.guests[1]
    put(client, links.issue(household=FIRST.id), (guest.id, MUHURTHAM, "attending"))
    put(client, links.issue(household=FIRST.id, guest=own.id), (guest.id, MUHURTHAM, "not_attending"))

    newest, oldest = history(make_client(), FIRST)

    assert oldest["actor"]["name"] == "Household Link"
    assert newest["actor"]["name"] == f"{own.name}'s Guest Link"
    assert newest["guest_id"] == str(guest.id) and newest["how"] == "app"
    assert newest["changes"]["attendance"] == {"old": "attending", "new": "not_attending"}
    assert newest["changes"]["ceremony"]["new"] == "Muhurtham"


# --- Super Admin Override -------------------------------------------------------------------


@pytest.fixture
def boss(make_client):
    person = make_client()
    sign_in_as(person, "super-admin")
    return person


def override(boss, guest, ceremony, answer):
    return boss.post("/api/overrides", json={"kind": "attendance", "target": f"{guest.id}:{ceremony}", "value": {"answer": answer}})


def test_an_overridden_answer_is_read_only_to_the_link_but_doesnt_block_the_others(client, links, boss, dev_db):
    token = links.issue(household=FIRST.id)
    guest, other = FIRST.guests[0], FIRST.guests[1]
    assert override(boss, guest, MUHURTHAM, "not_attending").status_code == 201

    shown = answers(read(client, token))[(str(guest.id), MUHURTHAM)]
    assert shown["overridden"] is True and shown["answer"] == "not_attending" and shown["on_behalf"] is True
    assert shown["by"]["kind"] == "staff" and shown["by"]["name"]

    refused = put(client, token, (other.id, MUHURTHAM, "attending"), (guest.id, MUHURTHAM, "attending"))
    assert refused.status_code == 409 and refused.json()["error"] == "overridden"
    assert (str(other.id), MUHURTHAM) not in answers(read(client, token))

    kept = answers(put(client, token, (other.id, MUHURTHAM, "attending"), (guest.id, MUHURTHAM, "not_attending")))
    assert kept[(str(other.id), MUHURTHAM)]["answer"] == "attending"


def test_the_super_admin_cannot_override_an_answer_for_an_uninvited_guest(boss, dev_db):
    before = rows(dev_db)

    response = override(boss, SEVENTH.guests[-1], MUHURTHAM, "attending")

    assert (response.status_code, response.json()["error"]) == (409, "not_invited")
    assert rows(dev_db) == before


def test_no_name_or_token_in_a_log_line(client, links):
    token = links.issue(household=FIRST.id)
    with logs.capture() as lines:
        put(client, token, (FIRST.guests[0].id, MUHURTHAM, "attending"))

    text = json.dumps(lines, ensure_ascii=False)
    assert any(line["event"] == "attendance answered" for line in lines) and token not in text
    assert not any(g.name in text for g in FIRST.guests)
    assert "[masked]" not in text
