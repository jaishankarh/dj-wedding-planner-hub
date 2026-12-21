"""Invitation Quotas: counting, refusals and usage (Spec 2.2, #128).

Signed in as seeded staff through the HTTP API against a real PostgreSQL with the seed wedding.
Quotas are set the way the Super Admin sets them (Spec 1.2). Nothing here reads a table.
"""

import threading

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_proposals import FORBIDDEN, family, pid, propose, who  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import staff_id

NOT_FOUND = {"error": "not_found"}


def usage(c):
    return c.get("/api/proposals/mine").json()["quota"]


def set_quota(who, key, quota):
    r = who("super-admin").put(f"/api/settings/quotas/{staff_id(key)}", json={"quota": quota})
    assert r.status_code == 200, r.text


def fill_to(who, key, left=0):
    """Set `key`'s Quota so exactly `left` more proposals fit."""
    set_quota(who, key, usage(who(key))["used"] + left)


def accept(who, by, household_id, proposer_key):
    return who(by).post(f"/api/acceptance-queue/{household_id}/accept", json={"proposer_id": pid(proposer_key)})


# --- Counting -------------------------------------------------------------------------------


def test_a_proposer_sees_used_x_of_y_from_proposed_plus_accepted_under_them(who):
    before = usage(who("inviter-1"))

    assert before["quota"] == 40 and before["used"] == before["proposed"] + before["accepted"]
    propose(who("inviter-1"))
    after = usage(who("inviter-1"))
    assert (after["used"], after["proposed"]) == (before["used"] + 1, before["proposed"] + 1)


def test_withdrawn_and_rejected_proposals_stop_counting_at_once(who):
    start = usage(who("inviter-1"))["used"]
    a = propose(who("inviter-1"), phone="98450 11111")["id"]
    b = propose(who("inviter-1"), name="Rao family", phone="98450 22222")["id"]
    assert usage(who("inviter-1"))["used"] == start + 2

    assert who("inviter-1").post(f"/api/proposals/{a}/withdraw").status_code == 200
    assert usage(who("inviter-1"))["used"] == start + 1
    assert who("admin-1").post(f"/api/acceptance-queue/{b}/reject", json={}).status_code == 200
    assert usage(who("inviter-1"))["used"] == start


def test_acceptance_moves_a_household_from_proposed_to_accepted_without_changing_the_total(who):
    made = propose(who("inviter-1"))["id"]
    before = usage(who("inviter-1"))

    assert accept(who, "admin-1", made, "inviter-1").status_code == 200

    after = usage(who("inviter-1"))
    assert after["used"] == before["used"]
    assert (after["proposed"], after["accepted"]) == (before["proposed"] - 1, before["accepted"] + 1)


# --- Refusals -------------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["inviter-1", "admin-1", "super-admin"])
def test_a_proposal_over_quota_is_refused_for_everyone_including_the_super_admin(who, key):
    fill_to(who, key, left=1)
    propose(who(key))

    over = who(key).post("/api/proposals", json=family(name="Pillai family", phone="98450 99999"))

    assert over.status_code == 409
    body = over.json()
    assert body["error"] == "over_quota" and body["quota"] == body["used"]
    assert "Quota" in body["message"] and "Super Admin" in body["message"]
    assert not [p for p in who(key).get("/api/proposals/mine").json()["proposals"] if p["name"] == "Pillai family"]


def test_a_refused_proposal_leaves_nothing_behind_and_a_freed_place_can_be_used(who):
    fill_to(who, "inviter-2", left=1)
    first = propose(who("inviter-2"))["id"]
    assert who("inviter-2").post("/api/proposals", json=family(phone="98450 77777")).status_code == 409
    assert usage(who("inviter-2"))["used"] == usage(who("inviter-2"))["quota"]

    who("inviter-2").post(f"/api/proposals/{first}/withdraw")

    assert who("inviter-2").post("/api/proposals", json=family(phone="98450 77777")).status_code == 201


def test_lowering_a_quota_keeps_existing_households_and_blocks_only_further_proposals(who):
    before = usage(who("inviter-1"))
    set_quota(who, "inviter-1", 1)

    after = usage(who("inviter-1"))
    assert (after["quota"], after["used"]) == (1, before["used"])
    assert who("inviter-1").post("/api/proposals", json=family()).json()["error"] == "over_quota"
    assert who("admin-1").get("/api/households", params={"q": ""}).json()["total"] >= before["accepted"]


def test_an_acceptance_that_would_leave_the_proposer_over_quota_is_refused(who):
    made = propose(who("inviter-1"))["id"]
    set_quota(who, "inviter-1", 3)  # lowered after proposing

    refused = accept(who, "admin-1", made, "inviter-1")

    assert (refused.status_code, refused.json()["error"]) == (409, "over_quota")
    assert who("inviter-1").get(f"/api/proposals/{made}").json()["status"] == "proposed"
    set_quota(who, "inviter-1", 40)  # the Super Admin raises it instead
    assert accept(who, "admin-1", made, "inviter-1").status_code == 200


def test_an_admins_direct_household_counts_and_is_refused_over_quota(who):
    before = usage(who("admin-1"))

    made = who("admin-1").post("/api/households", json={"name": "Rao family", "default_side": "bride"})
    assert made.status_code in (200, 201), made.text
    assert usage(who("admin-1"))["used"] == before["used"] + 1

    fill_to(who, "admin-1")
    over = who("admin-1").post("/api/households", json={"name": "Nair family", "default_side": "bride"})
    assert (over.status_code, over.json()["error"]) == (409, "over_quota")


def test_two_proposals_at_the_same_moment_cannot_both_take_the_last_place(who, make_client):
    fill_to(who, "inviter-1", left=1)
    a, b = make_client(), make_client()  # the same person on two connections
    sign_in_as(a, "inviter-1")
    sign_in_as(b, "inviter-1")
    results, gate = [], threading.Barrier(2)

    def go(c, phone):
        gate.wait()
        results.append(c.post("/api/proposals", json=family(phone=phone)).status_code)

    threads = [threading.Thread(target=go, args=(c, p)) for c, p in ((a, "98450 10001"), (b, "98450 10002"))]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert sorted(results) == [201, 409]


def test_a_refusal_is_logged_without_names_or_notes(who):
    fill_to(who, "inviter-1")
    with logs.capture() as lines:
        who("inviter-1").post("/api/proposals", json=family(note="private note about Meera"))

    text = " ".join(str(line) for line in lines)
    assert "over_quota" in text or "quota" in text
    assert "private note" not in text and "Iyer" not in text and "98450" not in text


# --- The usage views ------------------------------------------------------------------------


def people(c):
    return {p["id"]: p for p in c.get("/api/quota-usage").json()["people"]}


def test_an_admin_sees_themselves_and_the_inviters_reporting_to_them_only(who):
    seen = people(who("admin-1"))

    assert set(seen) == {pid("admin-1"), pid("inviter-1"), pid("inviter-2")}
    row = seen[pid("inviter-1")]
    assert row["quota"] == 40 and row["used"] == row["proposed"] + row["accepted"]
    assert "worst_case" not in who("admin-1").get("/api/quota-usage").json()


def test_a_reporting_admin_change_moves_the_proposer_between_admins_views(who):
    r = who("super-admin").patch(f"/api/people/{staff_id('inviter-2')}", json={"reports_to": pid("admin-2")})
    assert r.status_code == 200, r.text

    assert pid("inviter-2") in people(who("admin-2")) and pid("inviter-2") not in people(who("admin-1"))


def test_the_super_admin_sees_everyone_the_totals_and_the_worst_case(who):
    body = who("super-admin").get("/api/quota-usage").json()
    keys = {pid(k) for k in ("super-admin", "admin-1", "admin-2", "inviter-1", "inviter-2", "inviter-3")}
    assert keys <= {p["id"] for p in body["people"]}
    quotas = sum(p["quota"] for p in body["people"] if p["active"])

    cap = body["worst_case"]["size_cap"]
    assert body["worst_case"] == {"quotas": quotas, "size_cap": cap, "guests": quotas * cap}
    assert body["totals"]["quota"] == quotas
    assert body["totals"]["used"] == body["totals"]["proposed"] + body["totals"]["accepted"]


def test_seeded_state_is_valid_nobody_starts_over_their_quota(who):
    for p in who("super-admin").get("/api/quota-usage").json()["people"]:
        assert p["used"] <= p["quota"], p


@pytest.mark.parametrize("key", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_cannot_read_the_usage_view(who, key):
    r = who(key).get("/api/quota-usage")

    assert (r.status_code, r.json()) == (403, FORBIDDEN)


def test_a_signed_out_caller_is_asked_to_sign_in_for_the_usage_view_and_for_mine(client):
    assert client.get("/api/quota-usage").status_code == 401
    assert client.get("/api/proposals/mine").status_code == 401


def test_my_proposals_usage_is_only_ever_the_callers_own(who):
    propose(who("inviter-1"))

    assert usage(who("inviter-2"))["proposed"] != usage(who("inviter-1"))["proposed"] or usage(who("inviter-2"))["quota"] != 40
    assert who("coordinator-1").get("/api/proposals/mine").status_code == 403
