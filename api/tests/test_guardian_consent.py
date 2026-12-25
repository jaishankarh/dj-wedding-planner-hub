"""Guardian consent before a minor's details (Spec 4.1, #211; ADR-023, ADR-022's amendment):
`POST /api/link/guests/{guest_id}/guardian-consent` from a Household Link or an adult's Guest Link,
`require(guardian, minor)` on a minor's Health Note, and withdrawal erasing the minor's details."""

import json

import pytest

from conftest import query
from staff_harness import Clock, accept_notice, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import health_notes, logs
from wedding_api.consent_wordings import current_version
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast

CAST = build_cast()
HOME = CAST.households[6]  # four Guests; the second is a child
PARENT, CHILD, OTHER_ADULT = HOME.guests[0], HOME.guests[1], HOME.guests[2]
ELSEWHERE = CAST.households[1]  # its third and fourth Guests are teens
VERSION = current_version("guardian")
NOTE_VERSION = health_notes.WORDING_VERSION


def link(client, household=HOME, guest=None):
    token = client.app.state.links.reissue(household=household.id, guest=guest.id if guest else None)
    accept_notice(client, token)
    return token


def consent(client, token, minor=CHILD, by=PARENT, version=VERSION, **extra):
    body = {"given_by_guest_id": str(by.id) if hasattr(by, "id") else by, "version": version, **extra}
    return client.post(f"/api/link/guests/{getattr(minor, 'id', minor)}/guardian-consent",
                       headers={"X-Link-Token": token}, json=body)


def add_note(client, token, guest=CHILD):
    return client.put(
        f"/api/link/guests/{guest.id}/health-note", headers={"X-Link-Token": token},
        json={"conditions": ["diabetic"], "note": "", "consent": {"wording_version": NOTE_VERSION, "language": "en"}},
    )


def listed(client, token):
    return client.get("/api/link/consents", headers={"X-Link-Token": token}).json()["consents"]


def guardians(db, guest=CHILD):
    return query(db, "SELECT given_by_guest_id, given_as, given_via, wording_version, language, withdrawn_at"
                     f" FROM consents WHERE kind = 'guardian' AND subject_guest_id = '{guest.id}' ORDER BY given_at")


REFUSED = (409, {"error": "consent_required", "kind": "guardian"})


# --- Giving it -----------------------------------------------------------------------------------


def test_a_household_link_gives_guardian_consent_and_the_minors_health_note_then_works(client, dev_db):
    token = link(client)
    before = add_note(client, token)
    assert (before.status_code, before.json()) == REFUSED

    response = consent(client, token, language="kn")

    assert (response.status_code, response.content) == (204, b"")
    assert guardians(dev_db) == [(PARENT.id, "guardian", "household_link", VERSION, "kn", None)]
    assert add_note(client, token).status_code == 204
    assert query(dev_db, f"SELECT given_by_guest_id, given_as FROM consents WHERE kind = 'health_note'"
                         f" AND subject_guest_id = '{CHILD.id}'") == [(PARENT.id, "guardian")]


def test_it_is_asked_once_per_minor_per_wording_version(client, dev_db):
    token = link(client)
    consent(client, token)

    assert consent(client, token, by=OTHER_ADULT).status_code == 204

    assert [r[0] for r in guardians(dev_db)] == [PARENT.id]


def test_the_wording_step_names_the_minor(client):
    token = link(client)

    response = client.get(f"/api/link/consent-wording/guardian?guest={CHILD.id}&lang=en", headers={"X-Link-Token": token})

    assert response.status_code == 200, response.text
    text = " ".join(response.json()["text"])
    assert response.json()["version"] == VERSION and CHILD.name in text and "{" not in text


def test_an_adults_guest_link_gives_it_and_enters_the_childs_health_note_as_that_adult(client, dev_db):
    token = link(client, guest=OTHER_ADULT)

    assert consent(client, token, by=OTHER_ADULT).status_code == 204
    assert add_note(client, token).status_code == 204

    assert guardians(dev_db) == [(OTHER_ADULT.id, "guardian", "guest_link", VERSION, PARENT.preferred_language, None)]
    assert query(dev_db, f"SELECT given_by_guest_id, given_as, given_via FROM consents WHERE kind = 'health_note'"
                         f" AND subject_guest_id = '{CHILD.id}'") == [(OTHER_ADULT.id, "guardian", "guest_link")]


def test_a_guest_link_gives_it_only_in_its_own_name(client, dev_db):
    token = link(client, guest=OTHER_ADULT)

    response = consent(client, token, by=PARENT)

    assert (response.status_code, response.json()["fields"]) == (422, {"given_by_guest_id": "invalid_guardian"})
    assert guardians(dev_db) == []


def test_another_households_guest_link_cannot_give_it(client, dev_db):
    token = link(client, ELSEWHERE, ELSEWHERE.guests[0])

    response = consent(client, token, by=ELSEWHERE.guests[0])

    assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert guardians(dev_db) == []


def test_a_minor_has_no_guest_link_to_give_it_from(client, dev_db):
    token = link(client, guest=OTHER_ADULT)
    query(dev_db, f"UPDATE guests SET stated_age = 16, birth_date = NULL WHERE id = '{OTHER_ADULT.id}'")

    assert consent(client, token, by=OTHER_ADULT).status_code == 404
    assert guardians(dev_db) == []


@pytest.mark.parametrize("by", [CHILD.id, ELSEWHERE.guests[0].id, "6f0c0b9e-0000-4000-8000-000000000000", "nonsense", None])
def test_the_giver_must_be_an_adult_guest_of_the_household(client, dev_db, by):
    token = link(client)

    response = consent(client, token, by=None if by is None else str(by))

    assert (response.status_code, response.json()["fields"]) == (422, {"given_by_guest_id": "invalid_guardian"})
    assert guardians(dev_db) == []


def test_it_is_refused_for_a_guest_who_is_not_a_minor(client, dev_db):
    token = link(client)

    response = consent(client, token, minor=OTHER_ADULT)
    step = client.get(f"/api/link/consent-wording/guardian?guest={OTHER_ADULT.id}", headers={"X-Link-Token": token})

    for got in (response, step):
        assert (got.status_code, got.json()["fields"]) == (422, {"guest_id": "not_a_minor"})
    assert guardians(dev_db, OTHER_ADULT) == []


def test_another_households_minor_is_like_one_that_is_not_there(client, dev_db):
    token = link(client)
    theirs = ELSEWHERE.guests[3]

    response = consent(client, token, minor=theirs)

    assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert guardians(dev_db, theirs) == []


@pytest.mark.parametrize("version", [VERSION + 1, str(VERSION), None])
def test_a_stale_wording_is_refused(client, dev_db, version):
    token = link(client)

    response = consent(client, token, version=version)

    assert (response.status_code, response.json()) == (409, {"error": "wording_changed", "version": VERSION})
    assert guardians(dev_db) == []


def test_logs_carry_ids_only(client):
    token = link(client)
    with logs.capture() as lines:
        consent(client, token)
        add_note(client, token)
        [entry] = [c for c in listed(client, token) if c["kind"] == "guardian"]
        client.post(f"/api/link/consents/{entry['id']}/withdraw", headers={"X-Link-Token": token})

    written = json.dumps(list(lines))
    assert str(CHILD.id) in written
    for name in (CHILD.name, PARENT.name, HOME.family_name, KNOWN_SEED_GUEST["name"], token):
        assert name not in written


# --- Withdrawing it ------------------------------------------------------------------------------


def give_details(dev_db, guest=CHILD):
    query(dev_db, "UPDATE guests SET stated_age = 9, birth_date = NULL, diet = 'veg', food_needs = ARRAY['no_sugar'],"
                  f" access_needs = ARRAY['wheelchair'], staff_note = 'Keep' WHERE id = '{guest.id}'")


def guest_row(dev_db, guest):
    return query(dev_db, "SELECT name, birth_date, stated_age, diet, food_needs, access_needs, staff_note"
                         f" FROM guests WHERE id = '{guest.id}'")[0]


def withdraw_guardian(client, token):
    [entry] = [c for c in listed(client, token) if c["kind"] == "guardian" and c["guest"]["id"] == str(CHILD.id)]
    assert entry["withdrawable"] is True
    return client.post(f"/api/link/consents/{entry['id']}/withdraw", headers={"X-Link-Token": token}), entry


def test_withdrawing_erases_the_minors_details_and_keeps_name_and_attendance(client, dev_db, clock):
    token = link(client)
    give_details(dev_db)
    consent(client, token)
    add_note(client, token)
    attending = client.put(
        "/api/link/rsvp/attendance", headers={"X-Link-Token": token},
        json={"answers": [{"guest_id": str(CHILD.id), "ceremony_id": str(reception()), "answer": "attending"}]},
    )
    assert attending.status_code == 200, attending.text
    before = guest_row(dev_db, PARENT)
    clock.advance(minutes=5)

    response, entry = withdraw_guardian(client, token)

    assert response.status_code == 204, response.text
    assert guest_row(dev_db, CHILD) == (CHILD.name, None, None, None, [], [], "Keep")
    assert guest_row(dev_db, PARENT) == before
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{CHILD.id}'") == [(0,)]
    assert query(dev_db, f"SELECT count(*) FROM attendance WHERE guest_id = '{CHILD.id}'") == [(1,)]
    assert query(dev_db, "SELECT kind, withdrawn_how, withdrawn_via, withdrawn_at FROM consents"
                         f" WHERE subject_guest_id = '{CHILD.id}' ORDER BY kind") == [
        ("guardian", "withdrawn", "household_link", clock.now), ("health_note", "withdrawn", "household_link", clock.now)]
    # who and when, in the Household's history
    assert query(dev_db, "SELECT guest_id, how, link_id IS NOT NULL, at FROM household_history"
                         " WHERE action = 'minor_details_erased'") == [(CHILD.id, "app", True, clock.now)]


def reception():
    from wedding_api.seed_ceremonies import ceremony_id

    return ceremony_id("reception")


def test_the_erased_values_are_gone_from_the_household_history_too(client, dev_db):
    sign_in_as(client, "super-admin")
    assert client.patch(
        f"/api/households/{HOME.id}/guests/{CHILD.id}",
        json={"stated_age": 9, "diet": "jain", "food_needs": ["satvik"], "how": "phone"},
    ).status_code == 200
    token = link(client)
    consent(client, token)

    withdraw_guardian(client, token)

    history = str(query(dev_db, f"SELECT changes FROM household_history WHERE guest_id = '{CHILD.id}'"))
    assert "jain" not in history and "satvik" not in history


def test_after_withdrawal_they_are_still_a_child_and_details_need_a_new_consent(client, dev_db):
    token = link(client)
    give_details(dev_db)
    consent(client, token)
    withdraw_guardian(client, token)

    home = client.get("/api/link/home", headers={"X-Link-Token": token}).json()
    assert {g["id"]: g["age_group"] for g in home["guests"]}[str(CHILD.id)] == "child"
    refused = add_note(client, token)
    assert (refused.status_code, refused.json()) == REFUSED
    assert consent(client, token, minor=CHILD, by=CHILD).status_code == 422  # still no guardian themself

    assert consent(client, token).status_code == 204
    assert add_note(client, token).status_code == 204


def test_an_age_entered_again_replaces_the_remembered_minor(client, dev_db):
    token = link(client)
    give_details(dev_db)
    consent(client, token)
    withdraw_guardian(client, token)
    sign_in_as(client, "super-admin")

    assert client.patch(f"/api/households/{HOME.id}/guests/{CHILD.id}", json={"stated_age": 30, "how": "phone"}).status_code == 200

    guest = next(g for g in client.get(f"/api/households/{HOME.id}").json()["guests"] if g["id"] == str(CHILD.id))
    assert guest["age_group"] == "adult"


def test_a_guest_link_sees_and_withdraws_the_childs_consent_but_not_another_adults(client, dev_db):
    household = link(client)
    assert add_note(client, household, PARENT).status_code == 204
    token = link(client, guest=OTHER_ADULT)
    consent(client, token, by=OTHER_ADULT)

    entries = listed(client, token)

    assert {c["guest"]["id"] for c in entries} == {str(OTHER_ADULT.id), str(CHILD.id)}
    response, _ = withdraw_guardian(client, token)
    assert response.status_code == 204


def test_a_guest_link_withdrawal_names_its_adult_on_every_consent_it_covers(client, dev_db):
    token = link(client, guest=OTHER_ADULT)
    consent(client, token, by=OTHER_ADULT)
    assert add_note(client, token).status_code == 204

    withdraw_guardian(client, token)

    assert query(dev_db, f"SELECT kind, withdrawn_by_guest_id FROM consents WHERE subject_guest_id = '{CHILD.id}'"
                         " ORDER BY kind") == [("guardian", OTHER_ADULT.id), ("health_note", OTHER_ADULT.id)]


def test_a_household_link_withdrawal_names_no_one(client, dev_db):
    token = link(client)
    consent(client, token)
    assert add_note(client, token).status_code == 204

    withdraw_guardian(client, token)

    assert query(dev_db, f"SELECT DISTINCT withdrawn_by_guest_id FROM consents WHERE subject_guest_id = '{CHILD.id}'") == [
        (None,)]


def test_another_households_link_cannot_withdraw_it(client, dev_db):
    token = link(client)
    consent(client, token)
    [entry] = [c for c in listed(client, token) if c["kind"] == "guardian"]

    other = link(client, ELSEWHERE)
    response = client.post(f"/api/link/consents/{entry['id']}/withdraw", headers={"X-Link-Token": other})

    assert response.status_code == 404
    assert guardians(dev_db)[0][5] is None


def test_the_list_says_whether_a_consent_is_on_the_current_wording(client):
    token = link(client)
    consent(client, token)

    [entry] = [c for c in listed(client, token) if c["kind"] == "guardian"]

    assert (entry["current"], entry["given_by"]["name"], entry["given_as"]) == (True, PARENT.name, "guardian")


def test_a_guest_who_is_no_longer_a_minor_keeps_their_details_when_it_is_withdrawn(client, dev_db):
    token = link(client)
    give_details(dev_db)
    consent(client, token)
    query(dev_db, f"UPDATE guests SET stated_age = 19 WHERE id = '{CHILD.id}'")

    response, _ = withdraw_guardian(client, token)

    assert response.status_code == 204
    assert guest_row(dev_db, CHILD)[2:4] == (19, "veg")
    assert guardians(dev_db)[0][5] is not None


def test_the_seed_has_a_household_with_one_childs_guardian_consent_and_one_child_without(client):
    household = CAST.households[1]
    token = link(client, household)

    entries = [c for c in listed(client, token) if c["kind"] == "guardian"]

    assert [c["guest"]["id"] for c in entries] == [str(household.guests[2].id)]
    refused = add_note(client, token, household.guests[3])
    assert (refused.status_code, refused.json()) == REFUSED
    assert add_note(client, token, household.guests[2]).status_code == 204
