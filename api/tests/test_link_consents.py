"""Your consents on a link (Spec 4.1, #210): what was agreed (`GET /api/link/consents`), taking an
optional one back through its kind's withdrawal handler
(`POST /api/link/consents/{consent_id}/withdraw`), and the contract every kind that can be withdrawn
keeps (the `id_proof` handler is registered by Spec 9.1)."""

import uuid

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import Clock, accept_notice, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import consents, health_notes
from wedding_api.consents import Subject
from wedding_api.seed_data import SEED_NAMESPACE, build_cast, staff_id

CAST = build_cast()
HOME = CAST.households[6]
GUEST, SECOND = HOME.guests[0], HOME.guests[2]  # adults (guests[1] is a child)
OTHER = CAST.households[1]  # accepted the notice and has a seeded Health Note


def link(client, household=HOME, guest=None, accept=True):
    token = client.app.state.links.reissue(household=household.id, guest=guest.id if guest else None)
    if accept:
        accept_notice(client, token)
    return token


def listed(client, token):
    response = client.get("/api/link/consents", headers={"X-Link-Token": token})
    assert response.status_code == 200, response.text
    return response.json()["consents"]


def withdraw(client, token, consent_id):
    return client.post(f"/api/link/consents/{consent_id}/withdraw", headers={"X-Link-Token": token})


def add_note(client, token, guest_id):
    response = client.put(
        f"/api/link/guests/{guest_id}/health-note", headers={"X-Link-Token": token},
        json={"conditions": ["diabetic"], "note": "",
              "consent": {"wording_version": health_notes.WORDING_VERSION, "language": "en"}},
    )
    assert response.status_code == 204, response.text


def of_kind(entries, kind):
    return [c for c in entries if c["kind"] == kind]


# --- The list ----------------------------------------------------------------------------------


def test_a_household_link_lists_what_the_household_agreed_to_for_whom_when_and_by_whom(client, clock):
    guest_token = link(client, guest=SECOND)
    token = link(client)
    add_note(client, token, GUEST.id)

    entries = listed(client, token)

    note = of_kind(entries, "health_note")[0]
    assert note["guest"] == {"id": str(GUEST.id), "name": GUEST.name}
    assert note["given_by"] == {"id": str(GUEST.id), "name": GUEST.name} and note["given_as"] == "self"
    assert (note["via"], note["given_at"], note["withdrawn_at"], note["withdrawable"]) == (
        "household_link", clock.now.isoformat(), None, True)
    notices = of_kind(entries, "privacy_notice")
    assert {(n["via"], n["guest"] and n["guest"]["id"]) for n in notices} >= {
        ("household_link", None), ("guest_link", str(SECOND.id))}
    assert all(n["withdrawable"] is False for n in notices)
    assert guest_token


def test_a_guest_link_sees_only_its_own_guests_consents(client):
    add_note(client, link(client), SECOND.id)
    token = link(client, guest=GUEST)
    add_note(client, token, GUEST.id)

    entries = listed(client, token)

    assert {c["guest"]["id"] for c in entries} == {str(GUEST.id)}
    assert SECOND.name not in str(entries)


def test_a_replaced_consent_is_not_listed_and_a_withdrawn_one_says_when(client, clock):
    token = link(client)
    add_note(client, token, GUEST.id)
    add_note(client, token, GUEST.id)
    note = of_kind(listed(client, token), "health_note")
    assert len(note) == 1

    clock.advance(minutes=5)
    assert withdraw(client, token, note[0]["id"]).status_code == 204

    [gone] = of_kind(listed(client, token), "health_note")
    assert (gone["withdrawn_at"], gone["withdrawable"]) == (clock.now.isoformat(), False)


def test_a_note_staff_entered_by_phone_is_listed_and_can_be_taken_back(client, dev_db):
    sign_in_as(client, "super-admin")
    assert client.put(
        f"/api/guests/{GUEST.id}/health-note",
        json={"conditions": ["diabetic"], "note": "",
              "consent": {"given_by_guest_id": str(GUEST.id), "as": "self", "wording_version": health_notes.WORDING_VERSION}},
    ).status_code == 204
    token = link(client)

    [note] = of_kind(listed(client, token), "health_note")
    assert note["via"] == "staff_on_behalf" and "relayed_by" not in note

    assert withdraw(client, token, note["id"]).status_code == 204
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{GUEST.id}'") == [(0,)]


# --- Withdrawing -------------------------------------------------------------------------------


def test_withdrawing_a_health_note_consent_deletes_the_note_and_records_the_link(client, dev_db, clock):
    token = link(client, guest=GUEST)
    add_note(client, token, GUEST.id)
    [note] = of_kind(listed(client, token), "health_note")

    response = withdraw(client, token, note["id"])

    assert (response.status_code, response.content) == (204, b"")
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{GUEST.id}'") == [(0,)]
    assert query(dev_db, f"SELECT withdrawn_how, withdrawn_via, withdrawn_at, withdrawn_by FROM consents WHERE id = '{note['id']}'") == [
        ("withdrawn", "guest_link", clock.now, None)]
    clock.advance(minutes=1)
    assert withdraw(client, token, note["id"]).status_code == 204  # again: nothing changes
    assert query(dev_db, f"SELECT withdrawn_at FROM consents WHERE id = '{note['id']}'")[0][0] < clock.now


def withdrawer(db, consent_id):
    return query(db, f"SELECT withdrawn_by_guest_id FROM consents WHERE id = '{consent_id}'")[0][0]


@pytest.mark.parametrize("guest, who", [(GUEST, GUEST.id), (None, None)], ids=["guest-link", "household-link"])
def test_a_withdrawal_names_the_adult_where_the_link_tells_who_that_is(client, dev_db, guest, who):
    token = link(client, guest=guest)
    add_note(client, token, GUEST.id)
    [note] = of_kind(listed(client, token), "health_note")

    assert withdraw(client, token, note["id"]).status_code == 204

    assert withdrawer(dev_db, note["id"]) == who
    with client.app.state.engine.connect() as conn:
        assert consents.read(conn, uuid.UUID(note["id"]))["withdrawn_by_guest_id"] == (str(who) if who else None)


@pytest.mark.parametrize("guest, who", [(GUEST, GUEST.id), (None, None)], ids=["guest-link", "household-link"])
def test_taking_the_health_note_back_names_the_adult_too(client, dev_db, guest, who):
    token = link(client, guest=guest)
    add_note(client, token, GUEST.id)
    [note] = of_kind(listed(client, token), "health_note")

    response = client.delete(f"/api/link/guests/{GUEST.id}/health-note", headers={"X-Link-Token": token})

    assert response.status_code == 204
    assert withdrawer(dev_db, note["id"]) == who


def test_the_privacy_notice_cannot_be_withdrawn(client, dev_db):
    token = link(client)
    notice = of_kind(listed(client, token), "privacy_notice")[0]

    response = withdraw(client, token, notice["id"])

    assert (response.status_code, response.json()) == (409, {"error": "not_withdrawable"})
    assert query(dev_db, f"SELECT withdrawn_at FROM consents WHERE id = '{notice['id']}'") == [(None,)]


def test_another_households_consent_is_like_one_that_is_not_there(client, dev_db):
    token = link(client)
    other = query(dev_db, f"SELECT id FROM consents WHERE kind = 'health_note' AND subject_guest_id = '{OTHER.guests[0].id}'")[0][0]

    for consent_id in (other, uuid.uuid4(), "nonsense"):
        response = withdraw(client, token, consent_id)
        assert (response.status_code, response.json()) == (404, {"error": "link_not_found"})
    assert query(dev_db, f"SELECT withdrawn_at FROM consents WHERE id = '{other}'") == [(None,)]
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{OTHER.guests[0].id}'") == [(1,)]


def test_a_guest_link_cannot_withdraw_another_guests_consent(client, dev_db):
    add_note(client, link(client), SECOND.id)
    theirs = query(dev_db, f"SELECT id FROM consents WHERE kind = 'health_note' AND subject_guest_id = '{SECOND.id}'")[0][0]
    household_notice = uuid.uuid5(SEED_NAMESPACE, f"consent:privacy:{HOME.key}:household_link")
    token = link(client, guest=GUEST)

    for consent_id in (theirs, household_notice):
        assert withdraw(client, token, consent_id).status_code == 404
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{SECOND.id}'") == [(1,)]


# --- The contract a kind keeps to be withdrawable (Spec 9.1 registers `id_proof`) ----------------


def give_id_proof(client, guest_id):
    with client.app.state.engine.begin() as conn:
        return consents.give(
            conn, "id_proof", Subject.guest(guest_id), version=1, language="en", via="household_link",
            now=client.app.state.links._clock(),
        )


def test_an_id_proof_consent_runs_the_handler_registered_for_its_kind_in_the_same_transaction(client, dev_db, monkeypatch):
    seen = []

    def delete_upload(conn, consent, now):
        seen.append((consent["kind"], consent["subject_guest_id"], conn.execute(sa.text("SELECT 1")).scalar()))

    monkeypatch.setattr(consents, "_HANDLERS", dict(consents._HANDLERS))
    consents.register_withdrawal_handler("id_proof", delete_upload)
    token = link(client)
    give_id_proof(client, GUEST.id)
    [proof] = of_kind(listed(client, token), "id_proof")
    assert proof["withdrawable"] is True

    assert withdraw(client, token, proof["id"]).status_code == 204

    assert seen == [("id_proof", str(GUEST.id), 1)]
    assert query(dev_db, f"SELECT withdrawn_how, withdrawn_via FROM consents WHERE id = '{proof['id']}'") == [
        ("withdrawn", "household_link")]


def test_a_handler_that_fails_leaves_the_consent_standing(client, dev_db, monkeypatch):
    def broken(conn, consent, now):
        raise RuntimeError("storage down")

    monkeypatch.setattr(consents, "_HANDLERS", dict(consents._HANDLERS))
    consents.register_withdrawal_handler("id_proof", broken)
    token = link(client)
    consent_id = give_id_proof(client, GUEST.id)

    assert withdraw(client, token, consent_id).status_code == 500

    assert query(dev_db, f"SELECT withdrawn_at FROM consents WHERE id = '{consent_id}'") == [(None,)]


def test_a_kind_without_a_handler_cannot_be_withdrawn(client):
    token = link(client)
    consent_id = give_id_proof(client, GUEST.id)

    [proof] = of_kind(listed(client, token), "id_proof")

    assert proof["withdrawable"] is False
    assert withdraw(client, token, consent_id).status_code == 409


def test_every_kind_that_holds_data_has_a_handler_and_the_notice_has_none(client):
    assert consents.withdrawable("health_note")
    assert not consents.withdrawable("privacy_notice")
    with pytest.raises(ValueError):
        consents.register_withdrawal_handler("privacy_notice", lambda conn, consent, now: None)
    with pytest.raises(ValueError):
        consents.register_withdrawal_handler("nothing", lambda conn, consent, now: None)
