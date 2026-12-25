"""Propose a Household and the Acceptance Queue (Spec 2.2, #127).

Signed in as seeded staff through the HTTP API against a real PostgreSQL with the seed wedding.
`inviter-1` and `inviter-2` report to `admin-1`, `inviter-3` to `admin-2` (seed). Nothing here
reads a table: state is set up through the endpoints and read back through them.
"""

import json
import uuid

import pytest

from staff_harness import no_enter_rsvps_by_default, client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, SEED_NAMESPACE, staff_id
from wedding_api.seed_proposals import PROPOSALS

NOT_FOUND = {"error": "not_found"}
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


SEEDED = {str(uuid.uuid5(SEED_NAMESPACE, f"proposal:{p[0]}")) for p in PROPOSALS}


def pid(key):
    return str(staff_id(key))


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def family(name="Iyer family", phone="98450 12345", **extra):
    return {
        "name": name, "default_side": "groom", "preferred_language": "kn", "preferred_channel": "whatsapp",
        "contacts": [{"kind": "phone", "value": phone}],
        "guests": [{"name": "Ramesh Iyer"}, {"name": "Latha Iyer"}],
        "note": "my college friend's family, they live in Pune", **extra,
    }


def propose(c, **kw):
    r = c.post("/api/proposals", json=family(**kw))
    assert r.status_code == 201, r.text
    return r.json()


def waiting(c):
    """The Acceptance Queue without the seeded proposals."""
    return [q for q in c.get("/api/acceptance-queue").json()["queue"] if q["id"] not in SEEDED]


def mine(c):
    return c.get("/api/proposals/mine").json()


def status_of(c, hid):
    return next(p["status"] for p in mine(c)["proposals"] if p["id"] == hid)


# --- Proposing ------------------------------------------------------------------------------


def test_an_inviter_proposes_a_household_and_it_is_proposed_with_normalised_contacts(who):
    made = propose(who("inviter-1"))

    assert made["status"] == "proposed" and made["name"] == "Iyer family"
    assert [c["value"] for c in made["contacts"]] == ["+919845012345"]
    assert sorted(g["name"] for g in made["guests"]) == ["Latha Iyer", "Ramesh Iyer"]
    assert made["note"] == "my college friend's family, they live in Pune"


def test_a_proposed_household_is_invisible_everywhere_else(who):
    made = propose(who("inviter-1"))
    admin = who("admin-1")

    assert admin.get(f"/api/households/{made['id']}").status_code == 404
    assert admin.get("/api/households", params={"q": "Iyer"}).json()["total"] == 0
    assert admin.get("/api/households", params={"q": "98450 12345"}).json()["total"] == 0


@pytest.mark.parametrize("key", ["admin-1", "super-admin"])
def test_admins_and_the_super_admin_propose_too(who, key):
    assert propose(who(key))["status"] == "proposed"


def test_a_coordinator_cannot_propose_and_a_signed_out_caller_is_asked_to_sign_in(who, client):
    assert (who("coordinator-1").post("/api/proposals", json=family()).status_code) == 403
    assert who("coordinator-1").post("/api/proposals", json=family()).json() == FORBIDDEN
    assert client.post("/api/proposals", json=family()).status_code == 401


def test_a_proposal_needs_a_name_and_at_least_one_contact(who):
    c = who("inviter-1")

    bad = c.post("/api/proposals", json={"default_side": "groom", "contacts": []})

    assert bad.status_code == 422
    assert bad.json()["fields"]["name"] == "required" and bad.json()["fields"]["contacts"] == "required"
    assert c.post("/api/proposals", json=family(phone="12")).json()["fields"] == {"contacts.0.value": "invalid_phone"}


def test_the_household_size_cap_applies_to_a_proposals_guests(who):
    guests = [{"name": f"Guest {n}"} for n in range(40)]

    r = who("inviter-1").post("/api/proposals", json=family(guests=guests))

    assert (r.status_code, r.json()["error"]) == (409, "household_full")


def test_a_birth_date_needs_enter_rsvps_like_everywhere_else(who, dev_db):
    no_enter_rsvps_by_default(dev_db)
    r = who("inviter-1").post("/api/proposals", json=family(guests=[{"name": "Kid", "stated_age": 4}]))

    assert r.status_code == 403


def test_the_note_is_at_most_500_characters(who):
    r = who("inviter-1").post("/api/proposals", json=family(note="x" * 501))

    assert (r.status_code, r.json()["fields"]) == (422, {"note": "too_long"})


# --- My proposals, edit, withdraw -------------------------------------------------------------


def test_my_proposals_lists_only_mine_with_status_and_says_nothing_is_sent(who):
    mineid = propose(who("inviter-1"))["id"]
    other = propose(who("inviter-2"), name="Rao family", phone="98450 55555")["id"]

    listing = mine(who("inviter-1"))

    assert [p["id"] for p in listing["proposals"] if p["id"] not in SEEDED] == [mineid]
    assert listing["proposals"][0]["status"] == "proposed" and listing["proposals"][0]["changed_at"]
    assert "nothing has been sent" in listing["notice"].lower()
    assert who("inviter-1").get(f"/api/proposals/{other}").status_code == 404
    assert who("inviter-1").get(f"/api/proposals/{other}").json() == NOT_FOUND


def test_a_proposer_edits_their_own_contacts_and_guests_while_proposed(who):
    c = who("inviter-1")
    made = propose(c)
    ramesh = next(g["id"] for g in made["guests"] if g["name"] == "Ramesh Iyer")

    edited = c.patch(
        f"/api/proposals/{made['id']}",
        json={
            "name": "Iyer household", "add_contacts": [{"kind": "email", "value": "Iyer@Seed.Invalid"}],
            "remove_contacts": [made["contacts"][0]["id"]], "add_guests": [{"name": "Kavya Iyer"}],
            "update_guests": [{"id": ramesh, "name": "Ramesh K Iyer"}],
        },
    )

    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["name"] == "Iyer household"
    assert [x["value"] for x in body["contacts"]] == ["iyer@seed.invalid"]
    assert sorted(g["name"] for g in body["guests"]) == ["Kavya Iyer", "Latha Iyer", "Ramesh K Iyer"]


def test_an_edit_cannot_pass_the_size_cap(who):
    c = who("inviter-1")
    made = propose(c)

    r = c.patch(f"/api/proposals/{made['id']}", json={"add_guests": [{"name": f"G{n}"} for n in range(40)]})

    assert (r.status_code, r.json()["error"]) == (409, "household_full")


def test_a_proposer_withdraws_and_it_leaves_the_queue_and_cannot_be_edited(who):
    c = who("inviter-1")
    made = propose(c)

    withdrawn = c.post(f"/api/proposals/{made['id']}/withdraw", json={})

    assert withdrawn.status_code == 200 and status_of(c, made["id"]) == "withdrawn"
    assert waiting(who("admin-1")) == []
    assert c.patch(f"/api/proposals/{made['id']}", json={"name": "X"}).status_code == 409
    assert c.post(f"/api/proposals/{made['id']}/withdraw", json={}).json()["error"] == "not_proposed"


# --- The Acceptance Queue ---------------------------------------------------------------------


def test_each_admins_queue_holds_their_inviters_and_their_own_oldest_first(who, clock):
    a = propose(who("inviter-1"), name="First", phone="98450 00001")["id"]
    clock.advance(hours=1)
    b = propose(who("admin-1"), name="Second", phone="98450 00002")["id"]
    clock.advance(hours=1)
    c = propose(who("inviter-2"), name="Third", phone="98450 00003")["id"]
    clock.advance(hours=1)
    d = propose(who("inviter-3"), name="Fourth", phone="98450 00004")["id"]

    one = waiting(who("admin-1"))
    two = waiting(who("admin-2"))
    boss = waiting(who("super-admin"))

    assert [q["id"] for q in one] == [a, b, c]
    assert [q["id"] for q in two] == [d]
    assert [q["id"] for q in boss] == [a, b, c, d]
    assert one[0]["proposers"] == [{"id": pid("inviter-1"), "name": "Nikhil Fakename"}]


def test_an_inviter_and_a_coordinator_have_no_queue(who, client):
    for key in ("inviter-1", "coordinator-1"):
        assert who(key).get("/api/acceptance-queue").json() == FORBIDDEN
    assert client.get("/api/acceptance-queue").status_code == 401


def test_a_reporting_admin_change_moves_the_queue_on_the_next_request(who):
    made = propose(who("inviter-1"))["id"]
    assert [q["id"] for q in waiting(who("admin-1"))] == [made]

    moved = who("super-admin").patch(f"/api/people/{pid('inviter-1')}", json={"reports_to": pid("admin-2")})
    assert moved.status_code == 200, moved.text

    assert waiting(who("admin-1")) == []
    assert [q["id"] for q in waiting(who("admin-2"))] == [made]
    assert who("admin-1").get(f"/api/acceptance-queue/{made}").status_code == 404


def test_the_detail_shows_notes_proposers_and_an_earlier_rejection_of_the_same_family(who):
    first = propose(who("inviter-1"))["id"]
    assert who("admin-1").post(f"/api/acceptance-queue/{first}/reject", json={"note": "Too many already"}).status_code == 200

    again = propose(who("inviter-2"), phone="+91 98450 12345")["id"]
    detail = who("admin-1").get(f"/api/acceptance-queue/{again}").json()

    assert detail["proposers"][0]["note"] == "my college friend's family, they live in Pune"
    assert detail["proposers"][0]["name"] == "Shruti Pretendia"
    assert [(r["note"], r["by"]["name"]) for r in detail["earlier_rejections"]] == [("Too many already", "Arvind Seedwell")]


# --- Accepting and rejecting -------------------------------------------------------------------


def grant(boss, key, permission):
    r = boss.post(f"/api/access/people/{pid(key)}/grants", json={"permission": permission})
    assert r.status_code in (200, 201), r.text


def test_the_reporting_admin_accepts_and_it_joins_the_proposers_circle(who):
    grant(who("super-admin"), "inviter-1", "manage_households")
    made = propose(who("inviter-1"))["id"]

    r = who("admin-1").post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("inviter-1")})

    assert r.status_code == 200, r.text
    assert status_of(who("inviter-1"), made) == "accepted"
    household = who("inviter-1").get(f"/api/households/{made}")
    assert household.status_code == 200
    assert household.json()["proposer"]["name"] == "Nikhil Fakename"
    assert household.json()["planning_status"] == "accepted" and household.json()["accepted"]["by"]["name"] == "Arvind Seedwell"
    assert waiting(who("admin-1")) == []
    assert who("admin-1").post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("inviter-1")}).json()["error"] == "not_proposed"


def test_an_admin_accepts_their_own_proposal(who):
    made = propose(who("admin-2"))["id"]

    r = who("admin-2").post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("admin-2")})

    assert r.status_code == 200 and status_of(who("admin-2"), made) == "accepted"


def test_another_admin_cannot_see_accept_or_reject_an_inviters_proposal(who):
    made = propose(who("inviter-1"))["id"]
    other = who("admin-2")

    for response in (
        other.get(f"/api/acceptance-queue/{made}"),
        other.post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("inviter-1")}),
        other.post(f"/api/acceptance-queue/{made}/reject", json={}),
    ):
        assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert status_of(who("inviter-1"), made) == "proposed"


def test_the_chosen_proposer_must_be_one_the_acceptor_may_accept_for(who):
    made = propose(who("inviter-1"))["id"]

    wrong = who("admin-1").post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("inviter-3")})
    missing = who("admin-1").post(f"/api/acceptance-queue/{made}/accept", json={})

    assert (wrong.status_code, wrong.json()["fields"]) == (422, {"proposer_id": "not_a_proposer"})
    assert missing.status_code == 422


def test_the_super_admin_accepts_for_anyone_and_so_can_a_holder_of_accept_for_anyone(who):
    first = propose(who("inviter-3"), name="A", phone="98450 00011")["id"]
    second = propose(who("inviter-3"), name="B", phone="98450 00012")["id"]
    assert who("super-admin").post(f"/api/acceptance-queue/{first}/accept", json={"proposer_id": pid("inviter-3")}).status_code == 200

    grant(who("super-admin"), "admin-1", "accept_for_anyone")

    seen = [q["id"] for q in waiting(who("admin-1"))]
    assert seen == [second]
    assert who("admin-1").post(f"/api/acceptance-queue/{second}/accept", json={"proposer_id": pid("inviter-3")}).status_code == 200


def test_only_the_super_admin_can_grant_accept_for_anyone(who):
    r = who("admin-1").post(f"/api/access/people/{pid('admin-2')}/grants", json={"permission": "accept_for_anyone"})

    assert r.status_code == 403


def test_rejecting_with_a_note_shows_the_proposer_the_note_and_they_may_propose_again(who):
    c = who("inviter-1")
    made = propose(c)["id"]

    r = who("admin-1").post(f"/api/acceptance-queue/{made}/reject", json={"note": "Please wait for the second list"})

    assert r.status_code == 200
    row = next(p for p in mine(c)["proposals"] if p["id"] == made)
    assert (row["status"], row["rejection_note"]) == ("rejected", "Please wait for the second list")
    assert propose(c)["id"] != made
    assert who("admin-1").post(f"/api/acceptance-queue/{made}/reject", json={}).json()["error"] == "not_proposed"


def test_every_planning_event_is_recorded_with_actor_and_note(who):
    c = who("inviter-1")
    made = propose(c)["id"]
    c.patch(f"/api/proposals/{made}", json={"name": "Iyer household"})
    who("admin-1").post(f"/api/acceptance-queue/{made}/reject", json={"note": "later"})
    second = propose(c, name="Other", phone="98450 77777")["id"]
    c.post(f"/api/proposals/{second}/withdraw", json={})

    history = who("admin-1").get(f"/api/acceptance-queue/{made}").json()["history"]

    assert [(h["event"], h["actor"]["name"], h["note"]) for h in history] == [
        ("proposed", "Nikhil Fakename", "my college friend's family, they live in Pune"),
        ("edited", "Nikhil Fakename", None),
        ("rejected", "Arvind Seedwell", "later"),
    ]
    assert history[0]["proposers"] == [{"id": pid("inviter-1"), "name": "Nikhil Fakename"}]


def test_an_admin_can_edit_a_proposal_before_deciding(who):
    made = propose(who("inviter-1"))["id"]

    r = who("admin-1").patch(f"/api/acceptance-queue/{made}", json={"preferred_language": "hi"})

    assert r.status_code == 200 and r.json()["preferred_language"] == "hi"


def test_a_household_an_admin_creates_directly_is_in_my_proposals_as_accepted(who):
    admin = who("admin-2")
    made = admin.post("/api/households", json={"name": "Direct family", "default_side": "bride"}).json()

    row = next(p for p in mine(admin)["proposals"] if p["id"] == made["id"])

    assert row["status"] == "accepted"


# --- Contact check ----------------------------------------------------------------------------


def check(c, kind, value):
    return c.get("/api/proposals/contact-check", params={"kind": kind, "value": value})


def test_the_live_contact_check_names_the_proposer_and_date_of_a_proposal_and_the_acceptor_of_an_invitee(who):
    propose(who("inviter-1"))

    proposed = check(who("inviter-2"), "phone", "+91 98450 12345").json()["matches"]
    accepted = check(who("inviter-2"), "phone", KNOWN_SEED_GUEST["phone"]).json()["matches"]

    assert [(m["status"], m["by"]["name"], m["on"][:10]) for m in proposed] == [("proposed", "Nikhil Fakename", "2027-01-04")]
    assert [(m["status"], m["by"]["name"]) for m in accepted] == [("accepted", "Nikhil Fakename")]
    assert set(accepted[0]) == {"status", "by", "on", "household_name"}


def test_the_contact_check_ignores_what_is_not_a_valid_contact_or_not_in_use_and_withdrawn_ones(who):
    made = propose(who("inviter-1"))
    who("inviter-1").post(f"/api/proposals/{made['id']}/withdraw", json={})

    assert check(who("inviter-2"), "phone", "98450 12345").json()["matches"] == []
    assert check(who("inviter-2"), "phone", "nonsense").json()["matches"] == []
    assert check(who("inviter-2"), "email", "nobody@seed.invalid").json()["matches"] == []
    assert check(who("inviter-2"), "fax", "1").status_code == 422


# --- Logs ---------------------------------------------------------------------------------------


def test_logs_carry_ids_only_never_a_note_or_a_known_guests_details(who):
    c = who("inviter-1")
    with logs.capture() as lines:
        made = propose(c, note="SECRET-NOTE about a family")["id"]
        check(c, "phone", KNOWN_SEED_GUEST["phone"])
        who("admin-1").post(f"/api/acceptance-queue/{made}/reject", json={"note": "SECRET-REJECTION"})
        who("admin-2").get(f"/api/acceptance-queue/{made}")
        c.post("/api/proposals", json=family(name="Bad", phone="12"))

    text = json.dumps(lines)
    for secret in ("SECRET-NOTE", "SECRET-REJECTION", "Iyer", "98450", KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"]):
        assert secret not in text
    assert any(line["event"] == "household proposed" and line["household"] == made for line in lines)


# --- The seed -----------------------------------------------------------------------------------


def test_the_seed_has_proposed_households_in_each_admins_queue_and_one_rejected(who):
    one = [q["name"] for q in who("admin-1").get("/api/acceptance-queue").json()["queue"]]
    two = [q["name"] for q in who("admin-2").get("/api/acceptance-queue").json()["queue"]]
    rejected = [p for p in mine(who("inviter-1"))["proposals"] if p["status"] == "rejected"]

    assert one == ["Iyer family", "Nair family", "Menon family", "Rao family"]
    assert two == ["Hegde family", "Sharma family", "Rao family"]  # the merged one is in both queues
    assert [(p["name"], p["rejection_note"]) for p in rejected] == [("Bhat family", "Let's keep this one for the second list.")]
    assert len(who("super-admin").get("/api/acceptance-queue").json()["queue"]) == 6
