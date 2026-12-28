"""Sending one member their Guest Link by hand, over the HTTP API (spec #383, #386)."""

import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_dispatch_api import KNOWN, MINE, NOT_FOUND, base, compose, history, opens, preview, sender, tap, who  # noqa: F401

ME, CHILD, OTHER = MINE.guests[0], MINE.guests[1], MINE.guests[3]  # two adults and a child of one Household
EMAIL, PHONE = "own.386@example.test", "+919845038600"


def add_contact(admin, owner, kind="email", value=EMAIL, **more):
    response = admin.post(f"{base(MINE)}/contacts", json={"kind": kind, "value": value, "owner_guest_id": str(owner.id), **more})
    assert response.status_code == 201, response.text
    return next(c for c in admin.get(base(MINE)).json()["contacts"] if c["owner_guest_id"] == str(owner.id) and c["kind"] == kind)


@pytest.fixture
def own(who):
    admin = who("admin-1")
    return {
        "email": add_contact(admin, ME)["id"],
        "phone": add_contact(admin, ME, "phone", PHONE, apps=["whatsapp", "signal", "telegram"])["id"],
    }


def for_me(sender, **body):
    response = compose(sender, guest_id=str(ME.id), **body)
    assert response.status_code == 200, response.text
    return response.json()


def record(sender, composed, contact_id, channel="email", **changes):
    return tap(sender, composed, contact_id=contact_id, channel=channel, guest_id=str(ME.id), **changes)


def test_the_message_is_the_members_own_with_their_guest_link(sender, own, client):
    message = for_me(sender)

    assert ME.name in message["text"] and OTHER.name not in message["text"]
    assert message["household_link"].split("#")[0].endswith("/g")
    assert message["household_link"] in message["text"]
    assert opens(client, message["household_link"]) is not None


def test_only_the_members_own_contacts_are_offered_without_numbers_outside_production(sender, own):
    contacts = for_me(sender)["contacts"]

    assert {c["id"] for c in contacts} == set(own.values())
    phone = next(c for c in contacts if c["kind"] == "phone")
    assert (phone["value"], phone["apps"], phone["link_number"]) == (PHONE, ["whatsapp", "signal", "telegram"], None)


def test_a_tap_records_one_personal_dispatch_for_that_member_on_each_channel(sender, own):
    composed = for_me(sender)
    client_id = str(uuid.uuid4())

    first = record(sender, composed, own["email"], client_id=client_id)
    again = record(sender, composed, own["email"], client_id=client_id)
    assert (first.status_code, again.status_code) == (201, 200), (first.text, again.text)
    assert first.json()["id"] == again.json()["id"]
    for channel in ("whatsapp", "signal", "telegram"):
        assert record(sender, composed, own["phone"], channel).status_code == 201

    made = history(sender)["dispatches"]
    assert [d["channel"] for d in made] == ["telegram", "signal", "whatsapp", "email"]
    assert {(d["mode"], d["guest"]["name"]) for d in made} == {("personal", ME.name)}
    assert sender.post(f"/api/dispatches/{made[0]['id']}/not-sent").status_code == 200


def test_a_member_send_is_recorded_only_to_their_own_contact(sender, own, who):
    theirs = add_contact(who("admin-1"), OTHER, value="other.386@example.test")["id"]
    familys = next(c["id"] for c in preview(sender).json()["contacts"] if c["id"] not in (own["email"], theirs))
    composed = for_me(sender)

    for contact_id, channel in ((theirs, "email"), (familys, "email"), (None, "telegram")):
        response = record(sender, composed, contact_id, channel)
        assert (response.status_code, response.json()["fields"]) == (422, {"contact_id": "invalid_contact"})
    assert history(sender)["dispatches"] == []


def test_a_minor_is_never_sent_a_guest_link(sender, own):
    composed = for_me(sender)
    child = str(CHILD.id)

    for response in (
        preview(sender, guest_id=child), compose(sender, guest_id=child),
        tap(sender, composed, contact_id=own["email"], guest_id=child),
    ):
        assert (response.status_code, response.json()) == (409, {"error": "minor_no_guest_link"})


def test_another_households_guest_is_not_found(sender, own):
    theirs = str(KNOWN.guests[0].id)
    composed = for_me(sender)

    for response in (
        preview(sender, guest_id=theirs), compose(sender, guest_id=theirs), preview(sender, guest_id="nonsense"),
        tap(sender, composed, contact_id=own["email"], guest_id=theirs),
    ):
        assert (response.status_code, response.json()) == (404, NOT_FOUND), response.text


def test_a_household_outside_reach_is_not_found_for_its_member_too(who, own):
    outsider = who("inviter-1")

    for response in (preview(outsider, guest_id=str(ME.id)), compose(outsider, guest_id=str(ME.id))):
        assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_the_warning_is_about_the_members_own_link_and_a_preview_makes_none(sender, own, client):
    assert preview(sender, guest_id=str(ME.id)).json()["link_live"] is False
    family = compose(sender).json()["household_link"]
    assert preview(sender, guest_id=str(ME.id)).json()["link_live"] is False

    first = for_me(sender)
    assert preview(sender, guest_id=str(ME.id)).json()["link_live"] is True
    second = for_me(sender)

    assert second["link_replaced"] is True
    assert opens(client, first["household_link"]) is None
    assert opens(client, second["household_link"]) is not None and opens(client, family) is not None


def test_the_history_lists_the_adults_who_can_be_sent_their_own_link(sender, who):
    assert history(sender)["guests"] == []

    add_contact(who("admin-1"), ME)
    add_contact(who("admin-1"), OTHER, "phone", PHONE, apps=[])  # a phone with no messaging app is no way to send
    assert history(sender)["guests"] == [{"id": str(ME.id), "name": ME.name}]


def test_no_name_address_number_or_token_of_a_member_reaches_a_log_line(sender, own, caplog):
    composed = for_me(sender)
    record(sender, composed, own["phone"], "whatsapp")
    history(sender)

    logged = caplog.text
    for secret in (ME.name, EMAIL, PHONE, composed["household_link"].split("#")[1]):
        assert secret not in logged


def test_a_household_link_already_sent_warns_the_members_sheet_and_still_lets_them_send(sender, own, clock):
    """#25 story 20: that message reached them too."""
    assert tap(sender, compose(sender).json()).status_code == 201
    clock.advance(hours=1)

    composed = for_me(sender)

    warned = composed["last_dispatch"]
    assert (warned["channel"], warned["mode"]) == ("email", "personal") and warned["at"].startswith("2027-01-04T09:00")
    assert record(sender, composed, own["email"]).status_code == 201


def test_another_members_guest_link_does_not_warn_this_ones_sheet(sender, own, who):
    add_contact(who("admin-1"), OTHER, value="other.386@example.test")
    theirs = compose(sender, guest_id=str(OTHER.id)).json()
    assert tap(sender, theirs, contact_id=theirs["contacts"][0]["id"], guest_id=str(OTHER.id)).status_code == 201

    assert for_me(sender)["last_dispatch"] is None
