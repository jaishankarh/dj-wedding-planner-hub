"""Cross-person access for every proposal route (Spec 2.2, #127; ADR-024).

`PROPOSAL_CATALOGUE` has one entry per route that checks proposal reach (`require_proposal`):
how to aim it at one proposal, who may use it, and which routes need no id. Each is tried by its
rightful caller (the probe is live), by another proposer or another Admin's Inviter's Admin (404
with none of the proposal's data), by a Coordinator (403) and by nobody (401). A proposal route
with no entry fails the build, like the Household catalogue (`cross_household.py`).
"""

import uuid
from dataclasses import dataclass

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api.app import create_app
from wedding_api.route_policy import FORBIDDEN_BODY, proposal_routes, require_proposal, undeclared_routes
from wedding_api.seed_data import KNOWN_SEED_GUEST, SEED_NAMESPACE, staff_id

NOT_FOUND = {"error": "not_found"}
KNOWN_HOUSEHOLD = str(uuid.uuid5(SEED_NAMESPACE, "household:household-001"))
SECRETS = ("Iyer", "98450 12345", "+919845012345", "college friend")


@dataclass(frozen=True)
class Entry:
    method: str
    path: str
    owner: str  # "own" (the proposer) or "accept" (the Reporting Admin)
    body: object = None
    ok: int = 200  # what the rightful caller gets
    needs: str = "plain"  # "plain" (one proposal), "merged" (two proposers, both under admin-1) or "flagged" (shares a Contact with an accepted Household)

    @property
    def key(self):
        return (self.method, self.path)


PROPOSAL_CATALOGUE = {
    e.key: e
    for e in [
        Entry("GET", "/api/proposals/{household_id}", "own"),
        Entry("PATCH", "/api/proposals/{household_id}", "own", {"name": "Changed"}),
        Entry("POST", "/api/proposals/{household_id}/withdraw", "own", {}),
        Entry("GET", "/api/acceptance-queue/{household_id}", "accept"),
        Entry("PATCH", "/api/acceptance-queue/{household_id}", "accept", {"name": "Changed"}),
        Entry("POST", "/api/acceptance-queue/{household_id}/accept", "accept", {"proposer_id": str(staff_id("inviter-1"))}),
        Entry("POST", "/api/acceptance-queue/{household_id}/reject", "accept", {"note": "no"}),
        Entry("POST", "/api/acceptance-queue/{household_id}/split", "accept", {"proposer_ids": [str(staff_id("inviter-2"))]}, ok=201, needs="merged"),
        Entry("POST", "/api/acceptance-queue/{household_id}/join", "accept", {"household_id": KNOWN_HOUSEHOLD}, needs="flagged"),
    ]
}
ENTRIES = sorted(PROPOSAL_CATALOGUE.values(), key=lambda e: e.key)
IDS = [f"{e.method} {e.path}" for e in ENTRIES]
# Routes about no particular proposal: their lists hold only what the caller reaches (see test_proposals.py).
NO_ID = {("POST", "/api/proposals"), ("GET", "/api/proposals/mine"), ("GET", "/api/proposals/contact-check"), ("GET", "/api/acceptance-queue")}


@pytest.fixture
def people(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


@pytest.fixture
def proposal(people):
    r = people("inviter-1").post(
        "/api/proposals",
        json={
            "name": "Iyer family", "default_side": "groom", "contacts": [{"kind": "phone", "value": "98450 12345"}],
            "guests": [{"name": "Ramesh Iyer"}], "note": "my college friend's family",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def merged_proposal(people, proposal):
    """The same family proposed by a second Inviter under the same Admin: one Proposed Household, two proposers."""
    r = people("inviter-2").post("/api/proposals", json={"name": "Iyer household", "default_side": "groom", "contacts": [{"kind": "phone", "value": "+91 98450-12345"}]})
    assert r.status_code == 201 and r.json()["id"] == proposal
    return proposal


@pytest.fixture
def flagged_proposal(people):
    r = people("inviter-1").post("/api/proposals", json={"name": "Iyer family", "default_side": "groom", "contacts": [{"kind": "phone", "value": KNOWN_SEED_GUEST["phone"]}]})
    assert r.status_code == 201
    return r.json()["id"]


def target(request, entry):
    return request.getfixturevalue({"plain": "proposal", "merged": "merged_proposal", "flagged": "flagged_proposal"}[entry.needs])


def call(c, entry, hid):
    return c.request(entry.method, entry.path.format(household_id=hid), json=entry.body)


def test_every_proposal_route_has_a_catalogue_entry_and_none_is_stale(client):
    assert set(PROPOSAL_CATALOGUE) == set(proposal_routes(client.app))
    assert undeclared_routes(client.app) == []
    known = {(m, p) for m, p in proposal_routes(client.app)} | NO_ID
    declared = {(m, r.path) for r in client.app.routes if hasattr(r, "methods") and r.path.startswith(("/api/proposals", "/api/acceptance-queue")) for m in r.methods - {"HEAD", "OPTIONS"}}
    assert declared <= known


def test_a_proposal_route_missing_from_the_catalogue_is_found(dev_db):
    app = create_app()

    @app.get("/api/proposals/{household_id}/test-only")
    def thing(household_id: str, actor=require_proposal("own")):
        return {}

    assert ("GET", "/api/proposals/{household_id}/test-only") in proposal_routes(app)
    assert ("GET", "/api/proposals/{household_id}/test-only") not in PROPOSAL_CATALOGUE


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_the_rightful_caller_reaches_the_proposal_so_the_probe_is_live(request, people, entry):
    hid = target(request, entry)
    caller = people("inviter-1" if entry.owner == "own" else "admin-1")

    assert call(caller, entry, hid).status_code == entry.ok


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_another_person_gets_not_found_with_none_of_the_proposals_data(request, people, entry):
    hid = target(request, entry)
    # Another proposer for "own" routes; another Admin's Inviter's proposal for "accept" routes.
    stranger = people("inviter-2" if entry.owner == "own" else "admin-2")

    response = call(stranger, entry, hid)

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert not [s for s in SECRETS if s in response.text]


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_person_without_the_permission_is_refused_with_no_data(request, people, entry):
    hid = target(request, entry)
    # An Inviter holds no Accept Households; a Coordinator holds neither.
    for key in (["coordinator-1"] if entry.owner == "own" else ["inviter-1", "coordinator-1"]):
        response = call(people(key), entry, hid)
        assert (response.status_code, response.json()) == (403, FORBIDDEN_BODY)
        assert not [s for s in SECRETS if s in response.text]


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_nobody_signed_in_is_asked_to_sign_in(request, client, entry):
    hid = target(request, entry)
    response = call(client, entry, hid)

    assert response.status_code == 401
    assert not [s for s in SECRETS if s in response.text]


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_missing_id_is_not_found_exactly_like_one_outside_reach(people, entry):
    caller = people("inviter-1" if entry.owner == "own" else "admin-1")

    response = call(caller, entry, "11111111-1111-1111-1111-111111111111")

    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_the_id_less_routes_answer_only_with_what_the_caller_reaches(people, proposal):
    assert proposal not in [p["id"] for p in people("inviter-2").get("/api/proposals/mine").json()["proposals"]]
    assert proposal not in [q["id"] for q in people("admin-2").get("/api/acceptance-queue").json()["queue"]]
    assert proposal in [q["id"] for q in people("admin-1").get("/api/acceptance-queue").json()["queue"]]
    assert people("coordinator-1").get("/api/proposals/mine").status_code == 403
    assert people("coordinator-1").post("/api/proposals", json={}).status_code == 403
    assert people("coordinator-1").get("/api/proposals/contact-check", params={"kind": "phone", "value": "1"}).status_code == 403
