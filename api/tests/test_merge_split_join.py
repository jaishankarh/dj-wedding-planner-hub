"""Merging duplicate proposals, splitting and joining (Spec 2.2, #129).

Signed in as seeded staff through the HTTP API against a real PostgreSQL with the seed wedding.
`inviter-1` and `inviter-2` report to `admin-1`, `inviter-3` to `admin-2`. Nothing here reads a table.
"""

import json

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_proposals import FORBIDDEN, NOT_FOUND, family, mine, pid, propose, waiting, who  # noqa: F401
from test_quotas import accept, fill_to, set_quota, usage  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST

PHONE = "98450 12345"


def second(c, **kw):
    """Another proposer puts forward the same family (same phone, typed another way)."""
    return propose(c, name=kw.pop("name", "Iyer household"), phone=kw.pop("phone", "+91-98450-12345"), **kw)


def detail(who, hid, by="admin-1"):
    r = who(by).get(f"/api/acceptance-queue/{hid}")
    assert r.status_code == 200, r.text
    return r.json()


def known_household(who):
    found = who("admin-1").get("/api/households", params={"q": KNOWN_SEED_GUEST["phone"]}).json()["households"]
    assert len(found) == 1
    return found[0]["id"]


# --- Automatic merge --------------------------------------------------------------------------


def test_a_phone_typed_another_way_merges_into_the_proposed_household(who):
    first = propose(who("inviter-1"))

    merged = second(who("inviter-2"), guests=[{"name": "Sundar Iyer"}], note="their cousin")

    assert merged["id"] == first["id"]
    assert [q["id"] for q in waiting(who("admin-1"))] == [first["id"]]
    assert len(detail(who, first["id"])["proposers"]) == 2


def test_an_email_in_any_capitals_merges_too(who):
    a = who("inviter-1").post("/api/proposals", json=family(contacts=[{"kind": "email", "value": "Rao.Family@Example.test"}]))
    b = who("inviter-2").post("/api/proposals", json=family(name="Another", contacts=[{"kind": "email", "value": " rao.family@EXAMPLE.test "}]))

    assert a.status_code == b.status_code == 201
    assert a.json()["id"] == b.json()["id"]


def test_names_and_postal_addresses_never_merge(who):
    postal = {"kind": "postal", "address_lines": "4 Temple Road", "city": "Pune", "postal_code": "411001", "country": "IN"}
    a = who("inviter-1").post("/api/proposals", json=family(contacts=[{"kind": "phone", "value": "98450 11111"}, postal]))
    b = who("inviter-2").post("/api/proposals", json=family(contacts=[{"kind": "phone", "value": "98450 22222"}, postal]))

    assert a.json()["id"] != b.json()["id"]
    assert len(waiting(who("admin-1"))) == 2


def test_a_guest_with_the_same_name_in_other_capitals_is_not_added_twice(who):
    first = propose(who("inviter-1"))

    second(who("inviter-2"), guests=[{"name": "RAMESH IYER"}, {"name": "Sundar Iyer"}])

    names = sorted(g["name"] for g in detail(who, first["id"])["guests"])
    assert names == ["Latha Iyer", "Ramesh Iyer", "Sundar Iyer"]


def test_the_merging_proposer_is_held_to_their_quota(who):
    propose(who("inviter-1"))
    fill_to(who, "inviter-2", left=0)

    r = who("inviter-2").post("/api/proposals", json=family(name="Same family"))

    assert (r.status_code, r.json()["error"]) == (409, "over_quota")


def test_a_merged_household_counts_for_each_proposer_until_accepted_then_only_the_proposer(who):
    before = {k: usage(who(k))["used"] for k in ("inviter-1", "inviter-2")}
    first = propose(who("inviter-1"))
    second(who("inviter-2"))

    assert usage(who("inviter-1"))["used"] == before["inviter-1"] + 1
    assert usage(who("inviter-2"))["used"] == before["inviter-2"] + 1
    assert accept(who, "admin-1", first["id"], "inviter-2").status_code == 200
    assert usage(who("inviter-1"))["used"] == before["inviter-1"]
    assert usage(who("inviter-2"))["used"] == before["inviter-2"] + 1


def test_several_matches_merge_into_the_oldest_and_flag_it_for_the_admin(who, clock):
    oldest = propose(who("inviter-1"), phone="98450 11111")
    clock.advance(minutes=5)
    newer = propose(who("inviter-1"), name="Other family", phone="98450 22222")
    assert newer["id"] != oldest["id"]

    r = who("inviter-2").post(
        "/api/proposals",
        json=family(name="Both", contacts=[{"kind": "phone", "value": "98450 22222"}, {"kind": "phone", "value": "98450 11111"}]),
    )

    assert r.json()["id"] == oldest["id"]
    assert detail(who, oldest["id"])["flags"]["several_matches"] is True
    assert detail(who, newer["id"])["flags"]["several_matches"] is False


def test_proposing_the_same_family_again_yourself_is_refused(who):
    propose(who("inviter-1"))

    r = who("inviter-1").post("/api/proposals", json=family(name="Again"))

    assert (r.status_code, r.json()["error"]) == (409, "already_proposed")


def test_a_withdrawn_proposer_can_propose_into_the_same_household_again(who):
    first = propose(who("inviter-1"))
    second(who("inviter-2"))
    assert who("inviter-2").post(f"/api/proposals/{first['id']}/withdraw").status_code == 200

    again = second(who("inviter-2"), note="back again")

    assert again["id"] == first["id"] and again["status"] == "proposed"
    assert len(detail(who, first["id"])["proposers"]) == 2


# --- Who sees what ------------------------------------------------------------------------------


def test_a_proposer_sees_it_was_merged_and_the_others_names_but_only_their_own_additions(who, clock):
    first = propose(who("inviter-1"), note="mine only")
    clock.advance(minutes=5)
    second(who("inviter-2"), contacts=[{"kind": "phone", "value": PHONE}, {"kind": "email", "value": "sundar@example.test"}],
           guests=[{"name": "Sundar Iyer"}], note="inviter two's private note")

    one = who("inviter-1").get(f"/api/proposals/{first['id']}").json()
    two = who("inviter-2").get(f"/api/proposals/{first['id']}").json()

    assert one["merged"] is True and two["merged"] is True
    assert len(one["proposers"]) == 2 and [p["you"] for p in one["proposers"]] == [True, False]
    assert all(set(p) <= {"id", "name", "you"} for p in one["proposers"])  # names only, no notes
    assert sorted(g["name"] for g in one["guests"]) == ["Latha Iyer", "Ramesh Iyer"]
    assert "sundar@example.test" not in str(one) and "inviter two's private note" not in str(one)
    assert [g["name"] for g in two["guests"]] == ["Sundar Iyer"]
    assert "mine only" not in str(two)
    assert "sundar@example.test" in [c["value"] for c in two["contacts"]]
    assert "+919845012345" in [c["value"] for c in two["contacts"]]  # the Contact they typed that matched


def test_a_proposer_cannot_edit_or_remove_what_another_proposer_added(who):
    first = propose(who("inviter-1"))
    second(who("inviter-2"), guests=[{"name": "Sundar Iyer"}])
    mine_one = who("inviter-1").get(f"/api/proposals/{first['id']}").json()

    r = who("inviter-2").patch(f"/api/proposals/{first['id']}", json={"remove_guests": [mine_one["guests"][0]["id"]]})

    assert r.status_code == 404


def test_the_acceptor_sees_every_proposer_each_note_and_who_added_what(who, clock):
    first = propose(who("inviter-1"), note="first note")
    clock.advance(minutes=5)
    second(who("inviter-2"), guests=[{"name": "Sundar Iyer"}], note="second note")

    d = detail(who, first["id"])

    assert [p["note"] for p in d["proposers"]] == ["first note", "second note"]
    added = {g["name"]: g["added_by"]["name"] for g in d["guests"]}
    assert added["Ramesh Iyer"] != added["Sundar Iyer"]
    assert d["flags"] == {"several_matches": False, "shares_accepted_household": False}
    assert all(p["may_accept_for"] for p in d["proposers"])
    assert [h["event"] for h in d["history"]] == ["proposed", "merged"]


def test_proposers_under_different_admins_appear_in_each_queue_and_each_accepts_under_their_own(who):
    first = propose(who("inviter-1"))
    second(who("inviter-3"))

    assert first["id"] in [q["id"] for q in waiting(who("admin-1"))]
    assert first["id"] in [q["id"] for q in waiting(who("admin-2"))]
    flags = {p["name"]: p["may_accept_for"] for p in detail(who, first["id"], "admin-1")["proposers"]}
    assert sorted(flags.values()) == [False, True]
    refused = accept(who, "admin-1", first["id"], "inviter-3")
    assert (refused.status_code, refused.json()["fields"]) == (422, {"proposer_id": "not_a_proposer"})
    assert accept(who, "admin-2", first["id"], "inviter-3").status_code == 200
    assert first["id"] not in [q["id"] for q in waiting(who("admin-1"))]


# --- Split --------------------------------------------------------------------------------------


def split(who, by, hid, *keys):
    return who(by).post(f"/api/acceptance-queue/{hid}/split", json={"proposer_ids": [pid(k) for k in keys]})


def test_an_admin_splits_a_merged_household_moving_the_chosen_proposers_things_to_a_new_one(who):
    first = propose(who("inviter-1"))
    second(who("inviter-2"), contacts=[{"kind": "phone", "value": PHONE}, {"kind": "email", "value": "son@example.test"}],
           guests=[{"name": "Sundar Iyer"}], note="my own family")

    r = split(who, "admin-1", first["id"], "inviter-2")

    assert r.status_code == 201, r.text
    new = r.json()["id"]
    assert new != first["id"]
    old, moved = detail(who, first["id"]), detail(who, new)
    assert len(old["proposers"]) == 1
    assert sorted(g["name"] for g in old["guests"]) == ["Latha Iyer", "Ramesh Iyer"]
    assert [g["name"] for g in moved["guests"]] == ["Sundar Iyer"]
    assert [p["note"] for p in moved["proposers"]] == ["my own family"]
    values = [c["value"] for c in moved["contacts"]]
    assert "son@example.test" in values and "+919845012345" in values  # the shared Contact serves both families
    assert "son@example.test" not in [c["value"] for c in old["contacts"]]
    assert [h["event"] for h in old["history"]][-1] == "split" and [h["event"] for h in moved["history"]][-1] == "split"
    assert who("inviter-2").get(f"/api/proposals/{new}").json()["merged"] is False
    assert who("inviter-1").get(f"/api/proposals/{first['id']}").json()["merged"] is False


def test_a_split_moves_the_quota_with_the_proposer_and_each_household_counts_once(who):
    first = propose(who("inviter-1"))
    second(who("inviter-2"))
    before = usage(who("inviter-2"))["used"]

    new = split(who, "admin-1", first["id"], "inviter-2").json()["id"]

    assert usage(who("inviter-2"))["used"] == before
    assert accept(who, "admin-1", new, "inviter-2").status_code == 200
    assert first["id"] in [q["id"] for q in waiting(who("admin-1"))]


@pytest.mark.parametrize(
    "keys, field",
    [([], "proposer_ids"), (["inviter-1", "inviter-2"], "proposer_ids"), (["inviter-3"], "proposer_ids")],
    ids=["nobody", "everybody", "not-a-proposer"],
)
def test_a_split_must_move_some_but_not_all_proposers_and_only_proposers(who, keys, field):
    first = propose(who("inviter-1"))
    second(who("inviter-2"))

    r = split(who, "admin-1", first["id"], *keys)

    assert (r.status_code, field in r.json()["fields"]) == (422, True)


def test_an_admin_cannot_split_proposers_they_may_not_accept_for(who):
    first = propose(who("inviter-1"))
    second(who("inviter-3"))

    r = split(who, "admin-1", first["id"], "inviter-3")

    assert r.status_code == 422 and r.json()["fields"] == {"proposer_ids": "not_a_proposer"}
    assert split(who, "super-admin", first["id"], "inviter-3").status_code == 201


def test_another_admin_a_coordinator_and_nobody_cannot_split(who, client):
    first = propose(who("inviter-1"))
    second(who("inviter-2"))

    assert split(who, "admin-2", first["id"], "inviter-2").status_code == 404
    assert split(who, "coordinator-1", first["id"], "inviter-2").status_code == 403
    assert client.post(f"/api/acceptance-queue/{first['id']}/split", json={}).status_code == 401
    assert len(detail(who, first["id"])["proposers"]) == 2


# --- Join to an accepted Household ----------------------------------------------------------------


def flagged(who, by="inviter-2"):
    made = who(by).post("/api/proposals", json=family(name="Testwani relatives", phone=KNOWN_SEED_GUEST["phone"]))
    assert made.status_code == 201, made.text
    return made.json()


def test_a_match_with_an_accepted_household_is_never_merged_but_flagged_without_telling_the_proposer(who):
    accepted = known_household(who)

    made = flagged(who)

    assert made["id"] != accepted
    d = detail(who, made["id"])
    assert d["flags"]["shares_accepted_household"] is True
    assert [h["id"] for h in d["shares_with_accepted"]] == [accepted]
    assert "shares" not in str(made).lower() and KNOWN_SEED_GUEST["name"] not in str(made)
    assert made["merged"] is False


def test_the_admin_joins_the_proposer_and_the_proposer_learns_only_that_it_was_accepted(who):
    accepted = known_household(who)
    made = flagged(who)
    quota_before = usage(who("inviter-2"))

    r = who("admin-1").post(f"/api/acceptance-queue/{made['id']}/join", json={"household_id": accepted})

    assert r.status_code == 200, r.text
    assert made["id"] not in [q["id"] for q in waiting(who("admin-1"))]
    item = next(p for p in mine(who("inviter-2"))["proposals"] if p["id"] == made["id"])
    assert item["status"] == "accepted" and item["name"] == "Testwani relatives"
    shown = who("inviter-2").get(f"/api/proposals/{made['id']}")
    assert shown.status_code == 200 and shown.json()["status"] == "accepted"
    assert KNOWN_SEED_GUEST["name"] not in shown.text and KNOWN_SEED_GUEST["phone"] not in shown.text
    assert who("inviter-2").get(f"/api/proposals/{accepted}").status_code == 404
    assert usage(who("inviter-2"))["used"] == quota_before["used"] - 1  # nothing counts once joined
    assert who("inviter-2").get(f"/api/households/{accepted}").status_code in (403, 404)  # no Circle entry: nothing else learned
    assert [h["event"] for h in detail(who, made["id"])["history"]][-1] == "joined"


def test_join_records_the_proposer_on_the_accepted_household_and_quota_never_counts_it(who):
    accepted = known_household(who)
    made = flagged(who)
    before = usage(who("inviter-2"))

    who("admin-1").post(f"/api/acceptance-queue/{made['id']}/join", json={"household_id": accepted})

    after = usage(who("inviter-2"))
    assert (after["proposed"], after["accepted"]) == (before["proposed"] - 1, before["accepted"])


def test_the_admin_can_instead_accept_it_as_a_separate_household(who):
    made = flagged(who)

    assert accept(who, "admin-1", made["id"], "inviter-2").status_code == 200
    assert next(p for p in mine(who("inviter-2"))["proposals"] if p["id"] == made["id"])["status"] == "accepted"


def test_join_needs_a_flagged_accepted_household_and_a_proposed_one(who):
    made = flagged(who)
    plain = propose(who("inviter-1"), phone="98450 33333")

    other = who("admin-1").post(f"/api/acceptance-queue/{made['id']}/join", json={"household_id": plain["id"]})
    none = who("admin-1").post(f"/api/acceptance-queue/{plain['id']}/join", json={"household_id": known_household(who)})
    missing = who("admin-1").post(f"/api/acceptance-queue/{made['id']}/join", json={})

    assert (other.status_code, none.status_code, missing.status_code) == (422, 422, 422)
    assert missing.json()["fields"] == {"household_id": "required"}


def test_join_with_proposers_the_admin_may_not_accept_for_asks_for_a_split_first(who):
    known = known_household(who)
    made = flagged(who, "inviter-1")
    who("inviter-3").post("/api/proposals", json=family(name="x", phone=KNOWN_SEED_GUEST["phone"]))  # merges: a second proposer

    r = who("admin-1").post(f"/api/acceptance-queue/{made['id']}/join", json={"household_id": known})

    assert (r.status_code, r.json()["error"]) == (409, "split_first")


def test_another_admin_a_coordinator_and_nobody_cannot_join(who, client):
    known = known_household(who)
    made = flagged(who)
    body = {"household_id": known}

    assert who("admin-2").post(f"/api/acceptance-queue/{made['id']}/join", json=body).status_code == 404
    assert who("inviter-2").post(f"/api/acceptance-queue/{made['id']}/join", json=body).status_code == 403
    assert who("coordinator-1").post(f"/api/acceptance-queue/{made['id']}/join", json=body).status_code == 403
    assert client.post(f"/api/acceptance-queue/{made['id']}/join", json=body).status_code == 401
    assert next(q for q in who("admin-1").get("/api/acceptance-queue").json()["queue"] if q["id"] == made["id"])


def test_one_proposer_cannot_read_the_matched_accepted_household_or_anothers_additions(who):
    known = known_household(who)
    made = flagged(who)

    assert who("inviter-2").get(f"/api/households/{known}").status_code in (403, 404)
    assert who("inviter-2").get(f"/api/acceptance-queue/{made['id']}").status_code == 403
    assert KNOWN_SEED_GUEST["name"] not in who("inviter-2").get("/api/proposals/mine").text


# --- Logs and the seed ------------------------------------------------------------------------------


def test_merge_split_and_join_log_ids_only(who):
    known = known_household(who)
    set_quota(who, "inviter-2", 30)
    with logs.capture() as lines:
        first = propose(who("inviter-1"), note="SECRET-NOTE one")
        second(who("inviter-2"), note="SECRET-NOTE two")
        split(who, "admin-1", first["id"], "inviter-2")
        joined = flagged(who)
        who("admin-1").post(f"/api/acceptance-queue/{joined['id']}/join", json={"household_id": known})

    events = {line["event"] for line in lines}
    assert {"household merged", "household split", "household joined"} <= events
    text = json.dumps(lines)
    for secret in ("SECRET-NOTE", "Iyer", "98450", "Ramesh", KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["name"]):
        assert secret not in text


def test_the_seed_has_a_merged_proposed_household_across_two_admins_queues(who):
    merged = [q for q in who("admin-1").get("/api/acceptance-queue").json()["queue"] if len(q["proposers"]) == 2]

    assert [q["name"] for q in merged] == ["Rao family"]
    assert merged[0]["id"] in [q["id"] for q in who("admin-2").get("/api/acceptance-queue").json()["queue"]]
