"""Personal Invitations in Bulk (spec #383, #385): an adult's own email gets their Guest Link, an unowned
one the Household Link. Over the HTTP API with the fake senders, the real worker pass and the dev outbox."""

import json
import re
import uuid

import pytest

from conftest import query
from staff_harness import accept_notice, client, clock, connect_gmail, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from test_bulk_runs import BASE, boss, confirm, on_gmail, preview, send  # noqa: F401
from wedding_api import logs, ops
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, member_email_household, staff_id

HALDI, RECEPTION = str(ceremony_id("haldi")), str(ceremony_id("reception"))
GUEST_TOKEN = re.compile(r"/g#([A-Za-z0-9_-]{22})")
HOUSEHOLD_TOKEN = re.compile(r"/h#([A-Za-z0-9_-]{22})")

FAMILY, ASHA, BALA, ESHA = (f"{n}@seed.invalid" for n in ("family.pf", "asha.pf", "bala.pf", "esha.pf"))


def post(person, path, body):
    response = person.post(path, json=body)
    assert response.status_code in (200, 201), response.text
    return response.json()


@pytest.fixture
def family(boss, clock):
    """Asha (adult, own email, also invited to the Reception on her own), Bala (adult, own email), Chintu
    (a minor), Devi (no email) and Esha (own email, left out of the Haldi, so invited to nothing), with the
    family's own unowned address. The Household is invited to the Haldi."""
    made = post(boss, "/api/households", {
        "name": "Personal family", "default_side": "bride",
        "guests": [{"name": "Asha Pf"}, {"name": "Bala Pf"}, {"name": "Chintu Pf", "stated_age": 8},
                   {"name": "Devi Pf"}, {"name": "Esha Pf"}],
        "contacts": [{"kind": "email", "value": FAMILY}],
    })
    hid = made["id"]
    guests = {g["name"].split()[0]: g["id"] for g in made["guests"]}
    for name, address in (("Asha", ASHA), ("Bala", BALA), ("Esha", ESHA)):
        post(boss, f"/api/households/{hid}/contacts", {"kind": "email", "value": address, "owner_guest_id": guests[name]})
    clock.advance(minutes=1)
    post(boss, f"/api/households/{hid}/invitations", {"ceremony_id": HALDI})
    post(boss, f"/api/households/{hid}/invitations/{HALDI}/exclusions", {"guest_id": guests["Esha"]})
    post(boss, f"/api/households/{hid}/guests/{guests['Asha']}/individual-invitations", {"ceremony_id": RECEPTION})
    return {"id": hid, "guests": guests}


def entry(seen, household):
    (found,) = [r for r in seen["recipients"] if r["household_id"] == household["id"]]
    return found


def who(seen, household):
    return {e["address"]: (e["guest"] or {}).get("name") for e in entry(seen, household)["emails"]}


def drain(dev_db):
    while query(dev_db, "SELECT count(*) FROM emails WHERE status = 'queued'")[0][0]:
        assert ops.main(["send-queue"]) == 0


def one(client, address):
    (message,) = outbox(client, address)
    return message


def home(client, token):
    notice = client.get("/api/link/privacy-notice", headers={"X-Link-Token": token})
    if notice.status_code == 200:  # a working link: the Privacy Notice comes first (#207)
        accept_notice(client, token)
    response = client.get("/api/link/home", headers={"X-Link-Token": token})
    return response.json() if response.status_code == 200 else None


# --- who gets what ---------------------------------------------------------------------------


def test_the_preview_says_who_gets_a_personal_link_and_who_the_household_link(boss, family):
    seen = preview(boss)

    assert who(seen, family) == {ASHA: "Asha Pf", BALA: "Bala Pf", ESHA: None, FAMILY: None}
    assert sorted(entry(seen, family)["addresses"]) == sorted([ASHA, BALA, ESHA, FAMILY])
    guests = [e["guest"] for r in seen["recipients"] for e in r["emails"]]
    assert seen["personal_emails"] == sum(g is not None for g in guests) >= 2
    assert seen["household_emails"] == seen["emails"] - seen["personal_emails"]
    sample = seen["personal_sample"]
    assert sample["text"].startswith("Dear ") and "(their own private link)" in sample["text"]


def test_a_member_gets_their_own_guest_link_and_ceremonies_and_the_family_the_household_link(boss, client, dev_db, family):
    _, run = send(boss)
    drain(dev_db)

    asha, bala, shared = one(client, ASHA), one(client, BALA), one(client, FAMILY)
    assert asha["text"].startswith("Dear Asha Pf,") and "Haldi" in asha["text"] and "Reception" in asha["text"]
    assert bala["text"].startswith("Dear Bala Pf,") and "Haldi" in bala["text"] and "Reception" not in bala["text"]
    assert not any(n in asha["text"] for n in ("Bala", "Chintu", "Devi", "Esha", "Personal family"))
    assert shared["text"].startswith("Dear Personal family,") and HOUSEHOLD_TOKEN.search(shared["text"])
    token = GUEST_TOKEN.search(asha["text"]).group(1)
    assert home(client, token)["kind"] == "guest" and not HOUSEHOLD_TOKEN.search(asha["text"])
    assert query(dev_db, f"SELECT guest_id::text FROM magic_links WHERE kind = 'guest' AND household_id = '{family['id']}' AND revoked_at IS NULL ORDER BY 1") == sorted(
        [(family["guests"]["Asha"],), (family["guests"]["Bala"],)]
    )


# --- the one rule, through the preview -----------------------------------------------------------


@pytest.mark.parametrize(
    "case, expected",
    [
        ("as set up", {ASHA: "Asha Pf", BALA: "Bala Pf", ESHA: None, FAMILY: None}),
        ("an address shared by two members has no owner", {ASHA: "Asha Pf", BALA: None, ESHA: None, FAMILY: None}),
        ("an owner who has since become a minor", {ASHA: None, BALA: "Bala Pf", ESHA: None, FAMILY: None}),
        ("a removed owner", {ASHA: "Asha Pf", BALA: None, ESHA: None, FAMILY: None}),
        ("an owner invited to nothing", {ASHA: "Asha Pf", BALA: None, ESHA: None, FAMILY: None}),
    ],
)
def test_the_contacts_recorded_owner_decides(boss, dev_db, family, case, expected):
    hid, bala = family["id"], family["guests"]["Bala"]
    if case.startswith("an address shared"):
        (contact,) = [c for c in boss.get(f"/api/households/{hid}").json()["contacts"] if c["value"] == BALA]
        assert boss.patch(f"/api/households/{hid}/contacts/{contact['id']}", json={"owner_guest_id": None}).status_code == 200
    elif case.startswith("an owner who has since"):  # the app refuses this edit; a moved first Ceremony can do it
        query(dev_db, f"UPDATE guests SET stated_age = 12 WHERE id = '{family['guests']['Asha']}' RETURNING 1")
    elif case == "a removed owner":
        post(boss, f"/api/households/{hid}/guests/{bala}/remove", {})
    elif case == "an owner invited to nothing":
        post(boss, f"/api/households/{hid}/invitations/{HALDI}/exclusions", {"guest_id": bala})

    assert who(preview(boss), family) == expected


def test_an_address_already_sent_is_left_out_and_only_a_member_added_later_is_picked_up(boss, client, dev_db, clock, family):
    send(boss)
    drain(dev_db)
    assert family["id"] not in {r["household_id"] for r in preview(boss)["recipients"]}
    clock.advance(minutes=1)  # added at the same instant as the send is not "after" it

    post(boss, f"/api/households/{family['id']}/contacts", {"kind": "email", "value": "devi.pf@seed.invalid", "owner_guest_id": family["guests"]["Devi"]})
    after = preview(boss)
    again = preview(boss, send_again=True)
    assert confirm(boss, after["preview_token"]).status_code == 201
    drain(dev_db)

    assert who(after, family) == {"devi.pf@seed.invalid": "Devi Pf"}
    assert after["addresses_already_sent"] == 4 and after["links_replaced"] == 0
    assert len(who(again, family)) == 5
    assert one(client, "devi.pf@seed.invalid")["text"].startswith("Dear Devi Pf,")
    assert len(outbox(client, ASHA)) == len(outbox(client, FAMILY)) == 1


def test_a_bouncing_or_unsubscribed_member_address_is_listed_and_not_sent(boss, dev_db, family):
    query(dev_db, f"UPDATE contacts SET bounce_state = 'bouncing' WHERE value = '{ASHA}' RETURNING 1")
    query(dev_db, f"UPDATE contacts SET bounce_state = 'unsubscribed' WHERE value = '{BALA}' RETURNING 1")

    seen = preview(boss)

    assert who(seen, family) == {ESHA: None, FAMILY: None}
    assert {(b["address"], b["state"]) for b in seen["bouncing"] if b["household_id"] == family["id"]} == {(ASHA, "bouncing"), (BALA, "unsubscribed")}


def test_send_again_counts_the_guest_links_that_will_be_replaced_and_replaces_them(boss, client, dev_db, family):
    first = preview(boss)
    assert confirm(boss, first["preview_token"]).status_code == 201
    drain(dev_db)
    old = GUEST_TOKEN.search(one(client, ASHA)["text"]).group(1)

    again = preview(boss, send_again=True)

    assert first["guest_links_replaced"] == 0 and again["guest_links_replaced"] >= 2 and again["links_replaced"] >= 1
    assert confirm(boss, again["preview_token"]).status_code == 201
    drain(dev_db)
    assert home(client, old) is None
    assert home(client, GUEST_TOKEN.search(outbox(client, ASHA)[-1]["text"]).group(1))["kind"] == "guest"


def test_a_preview_whose_links_would_change_kind_is_stale(boss, dev_db, family):
    seen = preview(boss)
    post(boss, f"/api/households/{family['id']}/invitations/{HALDI}/exclusions", {"guest_id": family["guests"]["Bala"]})

    refused = confirm(boss, seen["preview_token"])

    assert (refused.status_code, refused.json()) == (409, {"error": "preview_stale"})


# --- never a new or replacement link unless "send again" (decided 2026-12-25) --------------------


def left_out_whole(seen, household):
    return household["id"] not in {r["household_id"] for r in seen["recipients"]}


def test_a_household_invited_another_way_gets_no_bulk_link_unless_send_again(boss, client, dev_db, family):
    before = preview(boss)["already_sent"]
    telegram_by_hand(boss, family)

    seen = preview(boss)

    assert left_out_whole(seen, family) and seen["already_sent"] == before + 1
    assert len(who(preview(boss, send_again=True), family)) == 4


def test_a_second_household_address_does_not_replace_the_emailed_household_link(boss, client, dev_db, family):
    send(boss)
    drain(dev_db)
    delivered = HOUSEHOLD_TOKEN.search(one(client, FAMILY)["text"]).group(1)
    post(boss, f"/api/households/{family['id']}/contacts", {"kind": "email", "value": "second.pf@seed.invalid"})

    seen = preview(boss)

    assert left_out_whole(seen, family) and home(client, delivered)
    assert who(preview(boss, send_again=True), family)["second.pf@seed.invalid"] is None


def test_a_guest_already_sent_their_link_by_hand_is_not_given_a_new_one_unless_send_again(boss, dev_db, family):
    hid, asha = family["id"], family["guests"]["Asha"]
    post(boss, f"/api/households/{hid}/contacts", {"kind": "phone", "value": "+919800000001", "owner_guest_id": asha})
    composed = post(boss, f"/api/households/{hid}/invitation/compose", {"guest_id": asha})
    (phone,) = [c for c in boss.get(f"/api/households/{hid}").json()["contacts"] if c["kind"] == "phone"]
    post(boss, f"/api/households/{hid}/dispatches", {
        "client_id": str(uuid.uuid4()), "guest_id": asha, "contact_id": phone["id"], "channel": "whatsapp",
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
    })

    assert who(preview(boss), family) == {BALA: "Bala Pf", FAMILY: None}  # Esha, uninvited, is nobody left to reach
    assert who(preview(boss, send_again=True), family)[ASHA] == "Asha Pf"


# --- a Household Link sent closes the Household, except to a member added later (#385) -------------


DEVI = "devi.pf@seed.invalid"


def add_email(person, household, address, owner=None):
    body = {"kind": "email", "value": address}
    if owner:
        body["owner_guest_id"] = household["guests"][owner]
    post(person, f"/api/households/{household['id']}/contacts", body)


def test_an_email_that_existed_when_the_household_link_went_gets_no_guest_link(boss, clock, family):
    clock.advance(minutes=1)
    before = preview(boss)["already_sent"]
    telegram_by_hand(boss, family)  # the Household Link: every member's email was already there

    seen = preview(boss)

    assert left_out_whole(seen, family) and seen["already_sent"] == before + 1
    assert who(preview(boss, send_again=True), family)[ASHA] == "Asha Pf"


@pytest.mark.parametrize("by", ["telegram", "bulk email"])
def test_a_members_email_added_after_the_household_link_gets_their_guest_link(boss, client, dev_db, clock, family, by):
    clock.advance(minutes=1)
    if by == "telegram":
        telegram_by_hand(boss, family)
    else:
        send(boss)
        drain(dev_db)
    clock.advance(minutes=1)
    add_email(boss, family, DEVI, owner="Devi")

    seen = preview(boss)

    assert who(seen, family) == {DEVI: "Devi Pf"}
    assert confirm(boss, seen["preview_token"]).status_code == 201
    drain(dev_db)
    assert one(client, DEVI)["text"].startswith("Dear Devi Pf,")
    assert left_out_whole(preview(boss), family)


def test_an_old_email_given_an_owner_after_the_household_link_is_not_added_after_it(boss, clock, family):
    add_email(boss, family, DEVI)
    clock.advance(minutes=1)
    telegram_by_hand(boss, family)
    clock.advance(minutes=1)
    (contact,) = [c for c in boss.get(f"/api/households/{family['id']}").json()["contacts"] if c["value"] == DEVI]
    changed = boss.patch(f"/api/households/{family['id']}/contacts/{contact['id']}", json={"owner_guest_id": family["guests"]["Devi"]})
    assert changed.status_code == 200, changed.text

    assert left_out_whole(preview(boss), family)


def test_a_guest_link_waiting_when_the_household_link_is_sent_is_cancelled(boss, client, dev_db, clock, family):
    on_gmail(boss, budget=1)
    seen = preview(boss)
    assert confirm(boss, seen["preview_token"]).status_code == 201
    clock.advance(minutes=1)
    telegram_by_hand(boss, family)

    release(boss, dev_db)

    assert outbox(client, BALA) == []
    assert query(dev_db, f"SELECT DISTINCT status FROM invitation_dispatches WHERE mode = 'bulk' AND household_id = '{family['id']}' AND guest_id IS NOT NULL") == [("cancelled",)]


def test_a_send_again_run_still_delivers_its_guest_links_after_a_later_household_link(boss, client, dev_db, clock, family):
    on_gmail(boss, budget=1)
    clock.advance(minutes=1)
    telegram_by_hand(boss, family)
    clock.advance(minutes=1)
    _, run = send(boss, send_again=True)
    clock.advance(minutes=1)
    telegram_by_hand(boss, family)

    release(boss, dev_db)

    assert one(client, BALA)["text"].startswith("Dear Bala Pf,")


# --- a Household sent only Guest Links: Bulk writes to exactly who is left to reach ----------------


def guest_link_by_hand(person, household_id, guest_id):
    """One Guest's Guest Link, emailed by a Personal send to their own address."""
    composed = post(person, f"/api/households/{household_id}/invitation/compose", {"guest_id": guest_id})
    contacts = person.get(f"/api/households/{household_id}").json()["contacts"]
    (own,) = [c for c in contacts if c["kind"] == "email" and c["owner_guest_id"] == guest_id]
    post(person, f"/api/households/{household_id}/dispatches", {
        "client_id": str(uuid.uuid4()), "guest_id": guest_id, "contact_id": own["id"], "channel": "email",
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
    })


def test_a_part_sent_household_gets_nothing_at_an_uninvited_adults_own_address(boss, client, dev_db, family):
    before = preview(boss)["addresses_already_sent"]
    guest_link_by_hand(boss, family["id"], family["guests"]["Asha"])  # Bala and the family address are left

    seen = preview(boss)

    assert who(seen, family) == {BALA: "Bala Pf", FAMILY: None}
    assert seen["addresses_already_sent"] == before + 1  # Asha's: Esha's was never sent anything


@pytest.mark.parametrize("case", ["an uninvited adult", "a Guest re-aged to a minor"])
def test_a_household_done_through_guest_links_gets_no_household_link(boss, dev_db, case):
    made = post(boss, "/api/households", {
        "name": "Done Pf family", "default_side": "bride", "guests": [{"name": "Asha Pf"}, {"name": "Esha Pf"}],
    })
    hid, guests = made["id"], {g["name"].split()[0]: g["id"] for g in made["guests"]}
    for name, address in (("Asha", ASHA), ("Esha", ESHA)):
        post(boss, f"/api/households/{hid}/contacts", {"kind": "email", "value": address, "owner_guest_id": guests[name]})
    post(boss, f"/api/households/{hid}/invitations", {"ceremony_id": HALDI})
    if case == "an uninvited adult":
        post(boss, f"/api/households/{hid}/invitations/{HALDI}/exclusions", {"guest_id": guests["Esha"]})
    else:
        query(dev_db, f"UPDATE guests SET stated_age = 12 WHERE id = '{guests['Esha']}' RETURNING 1")
    before = preview(boss)["already_sent"]
    guest_link_by_hand(boss, hid, guests["Asha"])
    assert boss.get(f"/api/households/{hid}/dispatches").json()["invitation_status"]["status"] == "sent"

    seen = preview(boss)

    assert left_out_whole(seen, {"id": hid}) and seen["already_sent"] == before + 1
    assert who(preview(boss, send_again=True), {"id": hid}) == {ASHA: "Asha Pf", ESHA: None}


def test_a_bouncing_address_of_someone_left_to_reach_is_listed_and_no_other(boss, dev_db, family):
    guest_link_by_hand(boss, family["id"], family["guests"]["Asha"])
    query(dev_db, f"UPDATE contacts SET bounce_state = 'bouncing' WHERE value IN ('{ASHA}', '{BALA}', '{ESHA}') RETURNING 1")

    seen = preview(boss)

    assert who(seen, family) == {FAMILY: None}
    assert [b["address"] for b in seen["bouncing"] if b["household_id"] == family["id"]] == [BALA]


def test_an_uninvited_adults_waiting_email_is_cancelled_once_guest_links_have_gone_by_hand(boss, client, dev_db, clock, family):
    on_gmail(boss, budget=1)
    _, run = send(boss)
    clock.advance(minutes=1)
    guest_link_by_hand(boss, family["id"], family["guests"]["Asha"])

    release(boss, dev_db)

    assert outbox(client, ESHA) == [] and outbox(client, FAMILY) and outbox(client, BALA)


# --- the queue -----------------------------------------------------------------------------------


def run_emails(dev_db, run, household, columns):
    return query(
        dev_db,
        f"SELECT {columns} FROM invitation_dispatches d JOIN emails e ON e.id = d.email_id"
        f" WHERE d.bulk_run_id = '{run['id']}' AND d.household_id = '{household['id']}' ORDER BY e.recipient",
    )


def release(boss, dev_db):
    assert boss.put("/api/settings/email-budget", json={"daily_budget": 2000}).status_code == 200
    drain(dev_db)


def test_a_members_email_is_queued_as_its_own_kind_with_nothing_rendered(boss, dev_db, family):
    on_gmail(boss, budget=1)
    _, run = send(boss)

    rows = run_emails(dev_db, run, family, "e.message_kind, e.message_id = d.id::text, d.guest_id::text")

    guests = family["guests"]
    assert rows == [
        ("invitation_bulk_guest", True, guests["Asha"]), ("invitation_bulk_guest", True, guests["Bala"]),
        ("invitation_bulk", True, None), ("invitation_bulk", True, None),
    ]
    stored = json.dumps([r[0] for r in query(dev_db, "SELECT row_to_json(e)::text FROM emails e")])
    assert "/g#" not in stored and "Asha" not in stored


def test_a_retried_hand_over_keeps_the_delivered_guest_link_working(boss, client, dev_db, family):
    _, run = send(boss)
    drain(dev_db)
    delivered = GUEST_TOKEN.search(one(client, ASHA)["text"]).group(1)

    mine = f"d.bulk_run_id = '{run['id']}' AND d.household_id = '{family['id']}'"
    query(dev_db, f"UPDATE emails SET status = 'queued', handed_over_at = NULL WHERE id IN (SELECT d.email_id FROM invitation_dispatches d WHERE {mine}) RETURNING 1")
    drain(dev_db)

    tokens = [GUEST_TOKEN.search(m["text"]).group(1) for m in outbox(client, ASHA)]
    assert len(set(tokens)) == 2 and delivered in tokens and all(home(client, t) for t in tokens)


def test_an_address_that_changes_owner_while_waiting_gets_nothing_and_the_next_run_picks_it_up(boss, client, dev_db, family):
    on_gmail(boss, budget=1)
    _, run = send(boss)
    post(boss, f"/api/households/{family['id']}/invitations/{HALDI}/exclusions", {"guest_id": family["guests"]["Bala"]})

    release(boss, dev_db)

    assert outbox(client, BALA) == []
    # Bala's address now takes the Household Link, which the Household already has: only "send again".
    assert who(preview(boss, send_again=True), family)[BALA] is None
    assert left_out_whole(preview(boss), family)


def test_a_guest_link_revoked_while_waiting_cancels_that_email_only(boss, client, dev_db, clock, family):
    on_gmail(boss, budget=1)
    _, run = send(boss)
    clock.advance(minutes=1)
    hid = family["id"]
    post(boss, f"/api/households/{hid}/links", {"guest_id": family["guests"]["Asha"]})
    post(boss, f"/api/households/{hid}/links/revoke", {"guest_id": family["guests"]["Asha"]})

    release(boss, dev_db)

    assert outbox(client, ASHA) == [] and len(outbox(client, BALA)) == 1


# --- the records ---------------------------------------------------------------------------------


def test_the_history_and_the_run_say_which_member_each_email_was_for(boss, dev_db, family):
    _, run = send(boss)
    drain(dev_db)

    history = boss.get(f"/api/households/{family['id']}/dispatches").json()["dispatches"]
    (detail,) = [h for h in boss.get(f"{BASE}/{run['id']}").json()["households"] if h["household_id"] == family["id"]]

    assert sorted((d["guest"] or {}).get("name", "") for d in history) == ["", "", "Asha Pf", "Bala Pf"]
    assert {(e["address"], e["guest"]) for e in detail["emails"]} == {(ASHA, "Asha Pf"), (BALA, "Bala Pf"), (ESHA, None), (FAMILY, None)}
    (bala,) = [d for d in history if (d["guest"] or {}).get("name") == "Bala Pf"]
    assert [c["name"] for c in bala["ceremonies"]] == ["Haldi"]


def test_the_history_no_longer_names_a_guest_who_has_moved_to_another_household(boss, dev_db, family):
    send(boss)
    drain(dev_db)
    other = post(boss, "/api/households", {"name": "Elsewhere", "default_side": "bride", "guests": [{"name": "Zed Pf"}]})
    query(dev_db, f"UPDATE guests SET household_id = '{other['id']}' WHERE id = '{family['guests']['Bala']}' RETURNING 1")  # as a split does

    history = boss.get(f"/api/households/{family['id']}/dispatches").json()["dispatches"]

    assert sorted((d["guest"] or {}).get("name", "") for d in history) == ["", "", "", "Asha Pf"]


def bounce(dev_db, run, address):
    query(
        dev_db,
        "UPDATE invitation_dispatches d SET status = 'bounced' FROM emails e"
        f" WHERE e.id = d.email_id AND d.bulk_run_id = '{run['id']}' AND e.recipient = '{address}' RETURNING 1",
    )


def test_one_members_bounce_does_not_show_the_household_bounced_while_another_got_through(boss, dev_db, clock, family):
    def status():
        return boss.get(f"/api/households/{family['id']}/dispatches").json()["invitation_status"]["status"]

    send(boss)
    drain(dev_db)
    clock.advance(minutes=1)  # added after the Household Link went, so the next run picks it up (#385)
    post(boss, f"/api/households/{family['id']}/contacts", {"kind": "email", "value": "devi.pf@seed.invalid", "owner_guest_id": family["guests"]["Devi"]})
    _, later = send(boss)
    drain(dev_db)

    bounce(dev_db, later, "devi.pf@seed.invalid")

    assert status() == "sent"
    query(dev_db, f"UPDATE invitation_dispatches SET status = 'bounced' WHERE household_id = '{family['id']}' RETURNING 1")
    assert status() == "bounced"


def invitation_status(person, household):
    return person.get(f"/api/households/{household['id']}/dispatches").json()["invitation_status"]["status"]


def telegram_by_hand(person, household):
    """A Personal send with no Contact: the sender picks the chat."""
    base = f"/api/households/{household['id']}"
    if not any(c["kind"] == "phone" for c in person.get(base).json()["contacts"]):  # a share needs that app (#215)
        post(person, f"{base}/contacts", {"kind": "phone", "value": "+919800000009", "apps": ["telegram"]})
    composed = post(person, f"{base}/invitation/compose", {})
    post(person, f"{base}/dispatches", {
        "client_id": str(uuid.uuid4()), "channel": "telegram", "language": composed["language"],
        "message_version": composed["message_version"], "ceremony_ids": [c["id"] for c in composed["ceremonies"]],
    })


def test_a_send_with_no_address_hides_a_bounce_only_if_it_is_newer(boss, dev_db, clock, family):
    telegram_by_hand(boss, family)
    clock.advance(minutes=1)
    _, run = send(boss, send_again=True)
    drain(dev_db)
    for address in (FAMILY, ASHA, BALA, ESHA):
        bounce(dev_db, run, address)

    assert invitation_status(boss, family) == "bounced"
    clock.advance(minutes=1)
    telegram_by_hand(boss, family)
    assert invitation_status(boss, family) == "sent"


def test_a_delivery_to_a_removed_address_does_not_hide_a_newer_bounce(boss, dev_db, clock, family):
    _, first = send(boss)
    drain(dev_db)
    for contact in boss.get(f"/api/households/{family['id']}").json()["contacts"]:
        post(boss, f"/api/households/{family['id']}/contacts/{contact['id']}/remove", {})
    clock.advance(minutes=1)
    post(boss, f"/api/households/{family['id']}/contacts", {"kind": "email", "value": "new.pf@seed.invalid"})
    _, later = send(boss, send_again=True)
    drain(dev_db)

    assert invitation_status(boss, family) == "sent"
    bounce(dev_db, later, "new.pf@seed.invalid")
    assert invitation_status(boss, family) == "bounced"


def test_the_personal_message_is_in_the_households_preferred_language(boss, client, dev_db, family):
    assert ops.main(["translate-catalogue"]) == 0
    for language in ("kn", "ta", "hi"):
        assert boss.patch(f"/api/households/{family['id']}", json={"preferred_language": language}).status_code == 200
        send(boss, send_again=True)
        drain(dev_db)
        text = outbox(client, ASHA)[-1]["text"]
        assert "Dear Asha Pf," in text and not text.startswith("Dear"), language  # the fake translator marks each string


# --- access and logs -----------------------------------------------------------------------------


def test_a_circle_holder_never_sees_another_households_members(boss, make_client, dev_db, family):
    post(boss, "/api/access/people/%s/grants" % staff_id("inviter-2"), {"permission": "bulk_send"})
    inviter = make_client()
    sign_in_as(inviter, "inviter-2")
    _, run = send(boss)

    mine = preview(inviter, send_again=True)
    detail = inviter.get(f"{BASE}/{run['id']}")
    history = inviter.get(f"/api/households/{family['id']}/dispatches")

    assert "Pf" not in json.dumps(mine) and ".pf@" not in json.dumps(mine)
    assert detail.status_code == 404 or (".pf@" not in detail.text and "Asha" not in detail.text)
    assert history.status_code == 404


def test_no_name_address_or_link_token_reaches_a_log_line(boss, client, dev_db):
    lines = []
    with logs.watch(lines.append):
        preview(boss, send_again=True)
        _, run = send(boss, send_again=True)
        drain(dev_db)
    (message,) = outbox(client, KNOWN_SEED_GUEST["email"])
    token = GUEST_TOKEN.search(message["text"]).group(1)

    written = json.dumps(lines)
    assert token not in written
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"]):
        assert secret not in written


def test_the_seed_has_a_household_with_member_emails_one_reached_and_one_not_yet(boss):
    household = member_email_household(build_cast())

    seen = preview(boss)

    (found,) = [r for r in seen["recipients"] if r["household_id"] == str(household.id)]
    assert [bool(e["guest"]) for e in found["emails"]] == [True]
    assert seen["addresses_already_sent"] >= 2
