"""Send Runs over the HTTP API (Spec 4.4, #217): start with each filter, the next Household, skip,
pause, resume, finish, and what drops out of a run. Against a real PostgreSQL with the seed wedding."""

import json
import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from conftest import query
from wedding_api import logs
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts, household_proposers, staff_id

CAST = build_cast()
PROPOSERS = household_proposers(CAST)
CONTACTS = household_contacts(CAST)
KNOWN = CAST.households[0]  # accepted under inviter-1, sent by the seed
NOT_FOUND = {"error": "not_found"}


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


@pytest.fixture
def sender(who, clock):
    clock.advance(days=1)  # well after the seed's Dispatches
    return who("inviter-2")


def start(person, **body):
    return person.post("/api/send-runs", json=body)


def started(person, **body):
    response = start(person, **body)
    assert response.status_code == 201, response.text
    return response.json()


def current(person):
    response = person.get("/api/send-runs/current")
    assert response.status_code == 200, response.text
    return response.json()


def act(person, state, action, **body):
    return person.post(f"/api/send-runs/{state['run']['id']}/{action}", json=body or None)


def acted(person, state, action, **body):
    response = act(person, state, action, **body)
    assert response.status_code == 200, response.text
    return response.json()


def send(person, state, household_id=None, channel="email", run=True, **changes):
    """Compose and tap for the run's current Household, as the walker does."""
    household_id = household_id or state["item"]["id"]
    composed = person.post(f"/api/households/{household_id}/invitation/compose", json={}).json()
    contact = next(
        (c for c in composed["contacts"] if (c["kind"] == "email" if channel == "email" else channel in c["apps"])),
        composed["contacts"][0],
    )
    body = {
        "client_id": str(uuid.uuid4()), "channel": channel, "contact_id": contact["id"],
        "language": composed["language"], "message_version": composed["message_version"],
        "ceremony_ids": [c["id"] for c in composed["ceremonies"]], **changes,
    }
    if run:
        body["send_run_id"] = state["run"]["id"]
    return person.post(f"/api/households/{household_id}/dispatches", json=body)


def channel_of(state):
    return state["item"]["channel"]


def walk(person, state):
    """Every Household id the run offers, skipping each."""
    seen = []
    while state["item"]:
        seen.append(state["item"]["id"])
        state = acted(person, state, "skip", household_id=state["item"]["id"])
    return seen, state


def circle_ids(person, **params):
    return {h["id"] for h in person.get("/api/circle", params=params).json()["households"]}


# --- starting and walking ---------------------------------------------------------------------


def test_by_default_a_run_is_every_household_in_reach_not_sent_yet_one_at_a_time(sender):
    state = started(sender)

    assert state["run"]["number"] == 1 and state["run"]["sent"] == 0 and state["run"]["total"] > 1
    seen, done = walk(sender, state)
    unreachable = {h["id"] for h in done["unreachable"]}
    assert set(seen) | unreachable == circle_ids(sender, invitation_status="not_sent")
    assert not set(seen) & unreachable
    assert state["run"]["total"] == len(seen)
    assert done["item"] is None and done["run"]["skipped"] == len(seen)
    assert [h["id"] for h in done["skipped"]] == seen


def test_households_that_cannot_be_messaged_are_listed_apart(sender):
    state = started(sender)

    assert any(h["reason"] == "not_reachable" for h in state["unreachable"])
    for row in state["unreachable"]:
        compose = sender.get(f"/api/households/{row['id']}/invitation/compose")
        assert compose.json() == {"error": row["reason"]}


def test_a_send_in_the_run_carries_the_run_and_moves_to_the_next_household(sender, dev_db):
    state = started(sender)
    first, total = state["item"]["id"], state["run"]["total"]

    assert send(sender, state, channel=channel_of(state)).status_code == 201

    state = current(sender)
    assert state["item"]["id"] != first
    assert (state["run"]["number"], state["run"]["total"], state["run"]["sent"]) == (2, total, 1)
    stored = query(dev_db, f"SELECT send_run_id::text FROM invitation_dispatches WHERE household_id = '{first}'")
    assert stored == [(state["run"]["id"],)]


def test_i_didnt_send_it_brings_the_household_back(sender):
    state = started(sender)
    first = state["item"]["id"]
    dispatch = send(sender, state, channel=channel_of(state)).json()["id"]

    assert sender.post(f"/api/dispatches/{dispatch}/not-sent").status_code == 200

    state = current(sender)
    assert (state["item"]["id"], state["run"]["sent"], state["run"]["number"]) == (first, 0, 1)


def test_skip_pause_resume_and_finish_from_another_device(sender, who, make_client):
    state = started(sender)
    first = state["item"]["id"]
    state = acted(sender, state, "skip", household_id=first)
    second = state["item"]["id"]
    assert second != first and (state["run"]["number"], state["run"]["skipped"]) == (2, 1)
    assert acted(sender, state, "skip", household_id=first)["item"]["id"] == second  # a double tap

    assert acted(sender, state, "pause")["run"]["paused"] is True
    other = make_client()
    sign_in_as(other, "inviter-2")
    seen = current(other)
    assert seen["run"]["paused"] is True and seen["item"]["id"] == second
    assert acted(other, seen, "resume")["run"]["paused"] is False

    done = acted(other, seen, "finish")
    assert done["run"]["finished"] is True
    assert current(sender) == {"run": None}
    for action in ("pause", "resume", "finish"):
        assert act(sender, seen, action).json() == {"error": "run_finished"}
    assert act(sender, seen, "skip", household_id=second).status_code == 409


def test_one_open_run_per_sender(sender):
    state = started(sender)

    assert (start(sender).status_code, start(sender).json()) == (409, {"error": "run_open"})

    acted(sender, state, "finish")
    assert started(sender)["run"]["id"] != state["run"]["id"]


def test_a_run_with_nothing_left_makes_way_for_a_new_one(sender):
    state = started(sender)
    walk(sender, state)

    assert started(sender)["run"]["id"] != state["run"]["id"]


def test_a_filter_that_matches_nobody_starts_no_run(sender):
    assert start(sender, status="bounced").json() == {"error": "nothing_to_send"}
    assert current(sender) == {"run": None}


# --- what drops out ---------------------------------------------------------------------------


def test_a_household_sent_by_someone_else_drops_out_and_says_by_whom(sender, who, clock):
    state = started(sender)
    first, total = state["item"]["id"], state["run"]["total"]
    clock.advance(minutes=1)
    admin = who("admin-1")
    assert send(admin, state, household_id=first, channel=channel_of(state), run=False).status_code == 201

    state = current(sender)

    assert state["item"]["id"] != first
    assert (state["run"]["total"], state["run"]["number"], state["run"]["sent"]) == (total - 1, 1, 0)
    just = state["just_sent"]
    assert [(h["id"], h["by"]) for h in just] == [(first, admin.get("/api/auth/me").json()["name"])]


def test_a_household_removed_from_the_circle_mid_run_disappears_on_the_next_request(sender, who):
    state = started(sender)
    first, total = state["item"]["id"], state["run"]["total"]
    moved = who("admin-1").post(f"/api/circles/households/{first}/proposer", json={"proposer_id": str(staff_id("inviter-1"))})
    assert moved.status_code == 200, moved.text

    state = current(sender)

    assert state["item"]["id"] != first and state["run"]["total"] == total - 1
    assert first not in json.dumps(state)


# --- filters ----------------------------------------------------------------------------------


def test_including_resends_takes_the_households_already_sent_too(who, clock):
    clock.advance(days=1)
    person = who("inviter-1")
    without, _ = walk(person, started(person))
    acted(person, current(person), "finish")

    with_resends, _ = walk(person, started(person, include_sent=True))

    assert str(KNOWN.id) not in without and str(KNOWN.id) in with_resends
    assert set(without) < set(with_resends)


def test_one_status_runs_over_exactly_those_households(who, clock):
    clock.advance(days=1)
    person = who("inviter-1")

    state = started(person, status="sent")

    seen, done = walk(person, state)
    assert set(seen) | {h["id"] for h in done["unreachable"]} == circle_ids(person, invitation_status="sent")
    assert state["run"]["filter"]["include_sent"] is True


def test_one_channel_takes_those_who_prefer_it_or_have_no_usable_preference(sender):
    state = started(sender, channel="whatsapp")

    seen = []
    while state["item"]:
        assert state["item"]["channel"] == "whatsapp"
        composed = sender.get(f"/api/households/{state['item']['id']}/invitation/compose").json()
        assert any("whatsapp" in c["apps"] for c in composed["contacts"])
        preferred = sender.get(f"/api/circle/{state['item']['id']}").json()["preferred_channel"]
        usable = {a for c in composed["contacts"] for a in (c["apps"] or [c["kind"]])}
        assert preferred == "whatsapp" or preferred not in usable
        seen.append(state["item"]["id"])
        state = acted(sender, state, "skip", household_id=state["item"]["id"])
    assert seen
    assert state["unreachable"]  # still listed for Hand Delivery or Post/Courier


def test_an_admin_runs_over_everyone_or_one_inviters_households(who, clock):
    clock.advance(days=1)
    admin = who("admin-1")
    everyone = started(admin)["run"]["total"]
    acted(admin, current(admin), "finish")

    state = started(admin, proposer_id=str(staff_id("inviter-2")))

    seen, done = walk(admin, state)
    theirs = {str(h.id) for h in CAST.households if PROPOSERS[h.key] == "inviter-2"}
    assert seen and set(seen) <= theirs and {h["id"] for h in done["unreachable"]} <= theirs
    assert state["run"]["total"] < everyone
    assert state["run"]["filter"]["proposer"]["id"] == str(staff_id("inviter-2"))


def test_an_inviter_naming_another_inviters_households_gets_only_their_own_circle(sender):
    response = start(sender, proposer_id=str(staff_id("inviter-1")))

    if response.status_code == 201:
        seen, done = walk(sender, response.json())
        assert set(seen) <= circle_ids(sender)
    else:
        assert response.json() == {"error": "nothing_to_send"}


@pytest.mark.parametrize(
    "body,field",
    [
        ({"channel": "pigeon"}, "channel"), ({"include_sent": "yes"}, "include_sent"), ({"status": "lost"}, "status"),
        ({"proposer_id": "me"}, "proposer_id"), ({"other": 1}, "body"),
    ],
)
def test_a_bad_filter_is_refused_by_field(sender, body, field):
    response = start(sender, **body)

    assert response.status_code == 422 and list(response.json()["fields"]) == [field]


# --- access -----------------------------------------------------------------------------------


def test_another_senders_run_is_not_found(sender, who):
    state = started(sender)
    other = who("inviter-1")

    for action, body in (("skip", {"household_id": state["item"]["id"]}), ("pause", {}), ("resume", {}), ("finish", {})):
        response = act(other, state, action, **body)
        assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert current(other) == {"run": None}


def test_a_dispatch_cannot_name_a_run_that_is_not_the_senders_or_lacks_the_household(sender, who, dev_db):
    state = started(sender)
    admin = who("admin-1")
    theirs = send(admin, state, channel=channel_of(state))
    assert theirs.status_code == 422 and theirs.json()["fields"] == {"send_run_id": "invalid_send_run"}
    outside = next(
        h for h in CAST.households[10:]
        if PROPOSERS[h.key] == "inviter-1" and any(c.kind == "email" for c in CONTACTS[h.key])
    )
    wrong = send(admin, {"run": started(admin, proposer_id=str(staff_id("inviter-2")))["run"]}, household_id=str(outside.id))
    assert wrong.json()["fields"] == {"send_run_id": "invalid_send_run"}


def test_coordinators_and_signed_out_callers_get_nothing(who, client):
    assert who("coordinator-1").get("/api/send-runs/current").status_code == 403
    assert start(who("coordinator-1")).status_code == 403
    assert client.get("/api/send-runs/current").status_code == 401
    assert client.post("/api/send-runs", json={}).status_code == 401


def test_a_run_leaves_only_ids_and_counts_in_the_log(who, clock):
    clock.advance(days=1)
    person = who("inviter-1")
    with logs.capture() as records:
        state = started(person, include_sent=True)
        send(person, state, channel=channel_of(state))
        state = current(person)
        acted(person, state, "skip", household_id=state["item"]["id"])
        acted(person, state, "finish")

    text = json.dumps(records, default=str)
    assert state["run"]["id"] in text
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["email"], "#"):
        assert secret not in text


def test_only_a_skip_that_skipped_something_is_logged(sender):
    state = started(sender)
    first = state["item"]["id"]
    with logs.capture() as records:
        acted(sender, state, "skip", household_id=first)
        acted(sender, state, "skip", household_id=first)
        acted(sender, state, "skip", household_id=str(uuid.uuid4()))

    assert [r["household"] for r in records if r["event"] == "send run household skipped"] == [first]
