"""Who is still "not yet sent" (the builder's decision, 2026-12-26): nobody is sent a second Invitation
unless someone chooses to. A Household Link sent does the whole Household; Guest Links alone leave it
open while an invited adult with a Contact of their own, or a family Contact, hasn't been sent theirs.
Over the HTTP API with the seed wedding."""

import uuid

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_bulk_runs import boss  # noqa: F401
from test_send_runs import acted, current, started, walk
from wedding_api import ops
from wedding_api.dispatch import left_to_reach, part_sent
from wedding_api.households import Households
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.sending_account import SendingAccount

HALDI = str(ceremony_id("haldi"))
FAMILY, ASHA, BALA = "family.lr@seed.invalid", "asha.lr@seed.invalid", "bala.lr@seed.invalid"
ASHA_PHONE, BALA_PHONE = "+919845077001", "+919845077002"


def post(person, path, body):
    response = person.post(path, json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.fixture
def make(boss, clock):
    """A Household invited to the Haldi. `contacts` are (owner's first name or None, kind, value)."""

    def build(*contacts, guests=("Asha", "Bala", "Chintu"), name="Reach family"):
        made = post(boss, "/api/households", {
            "name": name, "default_side": "bride",
            "guests": [{"name": f"{g} Lr", **({"stated_age": 8} if g == "Chintu" else {})} for g in guests],
            "contacts": [],
        })
        hid = made["id"]
        ids = {g["name"].split()[0]: g["id"] for g in made["guests"]}
        for owner, kind, value in contacts:
            post(boss, f"/api/households/{hid}/contacts", {
                "kind": kind, "value": value, **({"owner_guest_id": ids[owner]} if owner else {}),
                **({"apps": ["whatsapp"]} if kind == "phone" else {}),
            })
        clock.advance(minutes=1)
        post(boss, f"/api/households/{hid}/invitations", {"ceremony_id": HALDI})
        return {"id": hid, "guests": ids}

    return build


@pytest.fixture
def unnudged(monkeypatch):
    """Bulk emails stay queued until the worker is run."""
    monkeypatch.setattr(SendingAccount, "nudge", lambda self, **kw: None)


def bulk_send(person):
    seen = post(person, "/api/bulk-runs/preview", {})
    post(person, "/api/bulk-runs", {"preview_token": seen["preview_token"], "keep_ready": False})


def base(household):
    return f"/api/households/{household['id']}"


def compose(person, household, **body):
    response = person.post(f"{base(household)}/invitation/compose", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def send(person, household, composed=None, channel=None, run=None, **body):
    """Compose (unless given) and tap, as the send sheet does."""
    composed = composed or compose(person, household, **body)
    contact = next(
        c for c in composed["contacts"]
        if channel is None or (c["kind"] == "email" if channel == "email" else channel in c["apps"])
    )
    guest = composed["guest"]
    response = person.post(f"{base(household)}/dispatches", json={
        "client_id": str(uuid.uuid4()), "channel": channel or ("email" if contact["kind"] == "email" else contact["apps"][0]),
        "contact_id": contact["id"], "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
        **({"guest_id": guest["id"]} if guest else {}), **({"send_run_id": run["run"]["id"]} if run else {}),
    })
    assert response.status_code == 201, response.text
    return response.json()


def send_guest(person, household, name, channel=None):
    """The deliberate send to one Guest (the **Send to** button)."""
    composed = compose(person, household, guest_id=household["guests"][name])
    return send(person, household, composed, channel)


def status(person, household):
    return person.get(f"{base(household)}/dispatches").json()["invitation_status"]["status"]


def offered(composed):
    """(whose link, the addresses and numbers offered)."""
    return (composed["guest"] or {}).get("name"), sorted(c["value"] for c in composed["contacts"])


def still_to_send(composed):
    return [(t["guest"] or {}).get("name") for t in composed["remaining"]]


def in_a_run(person, household, **filter):
    state = started(person, **filter)
    found = household["id"] in walk(person, state)[0]
    acted(person, state, "finish")
    return found


# --- the table ------------------------------------------------------------------------------


def test_nothing_sent_is_one_household_link_to_any_of_their_contacts(boss, make):
    household = make(("Asha", "email", ASHA), (None, "email", FAMILY))

    composed = compose(boss, household)

    assert status(boss, household) == "not_sent"
    assert offered(composed) == (None, [ASHA, FAMILY]) and composed["remaining"] == []
    assert composed["household_link"].split("#")[0].endswith("/h")


def test_only_the_main_person_known_one_link_does_the_household(boss, make):
    household = make(("Asha", "email", ASHA))

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "sent"
    assert not in_a_run(boss, household)


def test_one_household_link_does_the_household_however_many_have_contacts(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))

    send(boss, household)

    assert status(boss, household) == "sent"
    assert not in_a_run(boss, household)


def test_while_an_adult_with_a_contact_is_left_only_they_are_offered(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "phone", BALA_PHONE))

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "some_sent"
    assert in_a_run(boss, household)
    composed = compose(boss, household)
    assert offered(composed) == ("Bala Lr", [BALA_PHONE])
    assert still_to_send(composed) == ["Bala Lr"]
    assert composed["household_link"].split("#")[0].endswith("/g")

    send(boss, household, composed)

    assert status(boss, household) == "sent"
    assert not in_a_run(boss, household)


def test_an_adult_with_no_contact_of_their_own_does_not_keep_it_open(boss, make):
    household = make(("Asha", "email", ASHA), guests=("Asha", "Devi"))

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "sent"


def test_a_family_address_is_offered_the_household_link(boss, make):
    household = make(("Asha", "email", ASHA), (None, "email", FAMILY))

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "some_sent"
    composed = compose(boss, household)
    assert offered(composed) == (None, [FAMILY])
    assert composed["household_link"].split("#")[0].endswith("/h")
    send(boss, household, composed)
    assert status(boss, household) == "sent"


def test_the_family_address_and_the_others_are_offered_one_at_a_time(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA), (None, "email", FAMILY))

    send_guest(boss, household, "Bala")
    composed = compose(boss, household)

    assert offered(composed) == ("Asha Lr", [ASHA])
    assert still_to_send(composed) == ["Asha Lr", None]
    family = compose(boss, household, target="household")
    assert offered(family) == (None, [FAMILY])
    refused = boss.post(f"{base(household)}/invitation/compose", json={"target": household["guests"]["Bala"]})
    assert (refused.status_code, refused.json()) == (409, {"error": "already_reached"})


def test_one_send_on_either_email_or_phone_reaches_a_person(boss, make):
    household = make(("Asha", "email", ASHA), ("Asha", "phone", ASHA_PHONE))

    send_guest(boss, household, "Asha", "whatsapp")

    assert status(boss, household) == "sent"
    assert not in_a_run(boss, household)


def test_a_send_taken_back_reaches_nobody(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    made = send_guest(boss, household, "Asha")

    assert boss.post(f"/api/dispatches/{made['id']}/not-sent").status_code == 200

    assert status(boss, household) == "not_sent"
    assert compose(boss, household)["remaining"] == []


def test_a_removed_contact_is_nobody_to_reach(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")
    bala = next(c for c in boss.get(base(household)).json()["contacts"] if c["value"] == BALA)

    assert boss.post(f"{base(household)}/contacts/{bala['id']}/remove", json={}).status_code == 200

    assert status(boss, household) == "sent"


def test_a_contact_already_written_to_is_not_offered_again_under_a_new_owner(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")
    used = next(c for c in boss.get(base(household)).json()["contacts"] if c["value"] == ASHA)

    assert boss.patch(f"{base(household)}/contacts/{used['id']}", json={"owner_guest_id": None}).status_code == 200

    assert offered(compose(boss, household)) == ("Bala Lr", [BALA])


def test_a_bounced_link_stays_bounced_and_the_others_are_still_offered(boss, make, dev_db):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    made = send_guest(boss, household, "Asha")
    query(dev_db, f"UPDATE invitation_dispatches SET status = 'bounced' WHERE id = '{made['id']}'")

    assert status(boss, household) == "bounced"
    assert in_a_run(boss, household)
    assert offered(compose(boss, household)) == ("Bala Lr", [BALA])


def test_a_bouncing_address_does_not_keep_the_household_open(boss, make, dev_db):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    query(dev_db, f"UPDATE contacts SET bounce_state = 'bouncing' WHERE value = '{BALA}'")

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "sent"


def test_sending_again_is_a_choice(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")

    again = compose(boss, household, again=True)

    assert offered(again) == (None, [ASHA, BALA]) and again["remaining"] == []


def test_the_sheet_that_sent_can_still_read_its_message_again(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA), (None, "email", FAMILY))
    send_guest(boss, household, "Asha")
    composed = compose(boss, household)
    client_id = str(uuid.uuid4())
    contact = composed["contacts"][0]
    assert boss.post(f"{base(household)}/dispatches", json={
        "client_id": client_id, "channel": "email", "contact_id": contact["id"], "guest_id": composed["guest"]["id"],
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
    }).status_code == 201

    again = compose(boss, household, target=household["guests"]["Bala"], after=client_id, language="kn")

    assert offered(again) == ("Bala Lr", [BALA])


def tap_for(person, household, composed, contact, channel):
    client_id = str(uuid.uuid4())
    assert person.post(f"{base(household)}/dispatches", json={
        "client_id": client_id, "channel": channel, "contact_id": contact["id"], "guest_id": composed["guest"]["id"],
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
    }).status_code == 201
    return client_id


def test_a_second_tap_in_the_same_sheet_leaves_it_readable(boss, make, clock):
    """Email, then WhatsApp too: every tap of the sheet is its own, not someone else's send."""
    household = make(("Asha", "email", ASHA), ("Asha", "phone", ASHA_PHONE), ("Bala", "email", BALA))
    send_guest(boss, household, "Bala")
    composed = compose(boss, household)
    by_kind = {c["kind"]: c for c in composed["contacts"]}
    first = tap_for(boss, household, composed, by_kind["email"], "email")
    second = tap_for(boss, household, composed, by_kind["phone"], "whatsapp")

    again = compose(boss, household, target=household["guests"]["Asha"], after=f"{first},{second}", language="kn")

    assert offered(again)[0] == "Asha Lr"
    # A send the sheet didn't make still counts.
    refused = boss.post(f"{base(household)}/invitation/compose", json={"target": household["guests"]["Asha"], "after": first})
    assert refused.status_code == 409 and refused.json()["error"] == "already_reached"


# --- Send Runs ------------------------------------------------------------------------------


def run_to(person, household, **filter):
    """A run walked (by skipping) to this Household."""
    state = started(person, **filter)
    while state["item"] and state["item"]["id"] != household["id"]:
        state = acted(person, state, "skip", household_id=state["item"]["id"])
    assert state["item"], "the Household is not in the run"
    return state


def test_an_open_run_keeps_the_household_until_nobody_is_left(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "phone", BALA_PHONE))
    state = run_to(boss, household)

    send_guest(boss, household, "Asha")  # outside the run, after it started
    state = current(boss)

    assert state["item"]["id"] == household["id"] and state["item"]["channel"] == "whatsapp"
    assert state["just_sent"] == []
    send(boss, household, run=state)
    state = current(boss)
    assert state["item"] is None or state["item"]["id"] != household["id"]
    assert state["run"]["sent"] == 1


def test_a_run_offers_one_person_after_another(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")
    state = run_to(boss, household)
    first_key = state["item"]["key"]

    send(boss, household, run=state)

    assert status(boss, household) == "sent"
    assert current(boss)["item"] is None or current(boss)["item"]["key"] != first_key


def test_the_items_key_changes_while_the_same_household_has_more_to_send(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA), (None, "email", FAMILY))
    send_guest(boss, household, "Asha")
    state = run_to(boss, household)
    before = state["item"]["key"]

    send(boss, household, run=state)

    after = current(boss)["item"]
    assert after["id"] == household["id"] and after["key"] != before


def test_a_one_channel_run_takes_it_only_for_a_contact_still_to_reach(boss, make):
    household = make(("Asha", "phone", ASHA_PHONE), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")

    assert not in_a_run(boss, household, channel="whatsapp")
    assert in_a_run(boss, household, channel="email")


def test_a_run_over_some_sent_is_not_a_resend(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA))
    send_guest(boss, household, "Asha")

    state = run_to(boss, household, status="some_sent")

    assert state["run"]["filter"]["include_sent"] is False
    acted(boss, state, "finish")
    assert not in_a_run(boss, household, status="not_sent")


def test_bulk_lists_a_person_with_only_a_phone_left_rather_than_already_sent(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "phone", BALA_PHONE), name="Phoneleft Lr family")
    send_guest(boss, household, "Asha")

    seen = boss.post("/api/bulk-runs/preview", json={}).json()

    assert household["id"] in [h["household_id"] for h in seen["no_email"]]
    assert household["id"] not in [r["household_id"] for r in seen["recipients"]]


# --- what staff see -------------------------------------------------------------------------


def test_nothing_gone_yet_is_queued_and_still_in_not_yet_sent(boss, make, unnudged):
    household = make(("Asha", "email", ASHA), ("Bala", "phone", BALA_PHONE), name="Allqueued Lr family")
    bulk_send(boss)  # Asha's Guest Link waits in the Email Queue; Bala has only a phone

    def listed(path):
        return {h["id"]: h.get("invitation_status", {}).get("status") for h in boss.get(path).json()["households"]}

    assert status(boss, household) == "queued"
    for path in ("/api/households?q=allqueued", "/api/households?q=allqueued&invitation_status=queued"):
        assert listed(path) == {household["id"]: "queued"}
    assert listed("/api/households?q=allqueued&invitation_status=some_sent") == {}
    assert listed("/api/sending-progress/households?status=queued").get(household["id"]) == "queued"
    assert household["id"] not in listed("/api/sending-progress/households?status=some_sent")
    assert household["id"] in listed("/api/circle?invitation_status=to_send&limit=200")
    assert in_a_run(boss, household)

    assert ops.main(["send-queue"]) == 0
    assert status(boss, household) == "some_sent"


def test_some_gone_and_some_queued_is_some_sent_while_someone_is_left(boss, make, unnudged):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA), (None, "phone", ASHA_PHONE), name="Mixed Lr family")
    send_guest(boss, household, "Bala")  # gone already
    bulk_send(boss)  # Asha's waits; the family phone is left

    assert status(boss, household) == "some_sent"
    assert boss.get("/api/households?q=mixed").json()["households"][0]["invitation_status"]["status"] == "some_sent"


def test_every_list_and_count_says_some_sent(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "email", BALA), name="Somesent Lr family")
    send_guest(boss, household, "Asha")

    def listed(path):
        return {h["id"]: h.get("invitation_status", {}).get("status") for h in boss.get(path).json()["households"]}

    for path in ("/api/households?q=somesent", "/api/households?q=somesent&invitation_status=some_sent"):
        assert listed(path) == {household["id"]: "some_sent"}
    assert listed("/api/households?q=somesent&invitation_status=sent") == {}
    assert listed("/api/households?q=somesent&invitation_status=not_sent") == {}
    assert listed("/api/sending-progress/households?status=some_sent").get(household["id"]) == "some_sent"
    assert boss.get("/api/sending-progress").json()["total"]["some_sent"] >= 1
    assert household["id"] in listed("/api/circle?invitation_status=to_send&limit=200")
    assert household["id"] not in listed("/api/circle?invitation_status=sent&limit=200")


# --- loaded in bulk -------------------------------------------------------------------------


def queries_of(dev_db, clock, work):
    engine = sa.create_engine(dev_db)
    statements: list = []
    sa.event.listen(engine, "before_cursor_execute", lambda conn, cur, statement, *rest: statements.append(statement))
    try:
        with engine.connect() as conn:
            found = work(conn, Households(engine, clock))
        return found, len(statements)
    finally:
        engine.dispose()


def test_part_sent_takes_as_many_queries_for_many_households_as_for_one(boss, make, dev_db, clock):
    def part_done(n):
        household = make(
            ("Asha", "email", f"asha{n}.lr@seed.invalid"), ("Bala", "email", f"bala{n}.lr@seed.invalid"),
            ("Bala", "phone", f"+91984507{n:04d}"), (None, "email", f"family{n}.lr@seed.invalid"), name=f"Reach {n}",
        )
        send_guest(boss, household, "Asha")
        return uuid.UUID(household["id"])

    ids = [part_done(1)]
    _, for_one = queries_of(dev_db, clock, part_sent)
    ids += [part_done(n) for n in (2, 3, 4)]
    found, for_four = queries_of(dev_db, clock, part_sent)

    assert for_four == for_one
    assert set(found) == set(ids)
    one_by_one, _ = queries_of(dev_db, clock, lambda conn, households: {h: left_to_reach(conn, households, h) for h in ids})
    assert found == one_by_one


def test_a_phone_with_no_messaging_app_does_not_keep_the_household_open(boss, make):
    household = make(("Asha", "email", ASHA), ("Bala", "phone", BALA_PHONE))
    [phone] = [c for c in boss.get(base(household)).json()["contacts"] if c["kind"] == "phone"]
    assert boss.patch(f"{base(household)}/contacts/{phone['id']}", json={"apps": []}).status_code == 200

    send_guest(boss, household, "Asha")

    assert status(boss, household) == "sent"
