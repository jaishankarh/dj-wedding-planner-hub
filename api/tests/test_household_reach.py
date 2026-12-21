"""Household reach in the one staff access check (Spec 2.2, #126).

Signed in as seeded staff, through the HTTP API against a real PostgreSQL with the seed wedding.
The Known Seed Guest's Household is accepted under `inviter-1`; Admins reach every accepted
Household through Reach every Household; anyone else reaches their Circle (for now: the accepted
Households whose Proposer they are). Outside reach is 404, the same as a Household that isn't there.
"""

import json
import uuid

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.permissions import REGISTRY
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]
PROPOSERS = household_proposers(CAST)
NOT_FOUND = {"error": "not_found"}


def pid(key):
    return str(staff_id(key))


def grant(boss, key, permission):
    made = boss.post(f"/api/access/people/{pid(key)}/grants", json={"permission": permission})
    assert made.status_code in (200, 201), made.text
    return made.json()["id"]


def set_status(db_url, household_id, status):
    """Only until #127 adds the propose route: put a seeded Household back to another planning status."""
    engine = sa.create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE households SET planning_status = :s WHERE id = :id"), {"s": status, "id": household_id})
    engine.dispose()


@pytest.fixture
def boss(make_client):
    c = make_client()
    sign_in_as(c, "super-admin")
    return c


@pytest.fixture
def inviter(make_client, boss):
    """`inviter-2` with Manage Households granted, so Spec 2.1's routes are open to them and only reach limits them."""
    grant(boss, "inviter-2", "manage_households")
    c = make_client()
    sign_in_as(c, "inviter-2")
    return c


def mine(key):
    return [h for h in CAST.households if PROPOSERS[h.key] == key]


# --- The registry ---------------------------------------------------------------------------


def test_the_registry_has_reach_every_household_for_admins_and_household_scoped_permissions():
    reach = REGISTRY["reach_every_household"]
    assert reach.default_roles == frozenset({"admin"})
    assert reach.grantable_by == ("super_admin",)
    assert REGISTRY["manage_households"].household_scoped
    assert REGISTRY["fix_contacts"].household_scoped
    assert not REGISTRY["view_costs"].household_scoped
    assert REGISTRY["propose_households"].default_roles == frozenset({"inviter", "admin"})


# --- Proposers --------------------------------------------------------------------------------


def test_the_seed_accepts_households_under_several_staff_and_the_known_guests_under_inviter_1():
    assert PROPOSERS[KNOWN.key] == "inviter-1"
    assert {"inviter-1", "inviter-2", "inviter-3", "admin-1", "admin-2"} <= set(PROPOSERS.values())


def test_the_admin_household_list_and_read_show_each_households_proposer(make_client):
    admin = make_client()
    sign_in_as(admin, "admin-1")

    listed = admin.get("/api/households", params={"q": "Testwani"}).json()["households"]
    read = admin.get(f"/api/households/{KNOWN.id}").json()

    assert [h["proposer"] for h in listed if h["id"] == str(KNOWN.id)] == [{"id": pid("inviter-1"), "name": "Nikhil Fakename"}]
    assert read["proposer"] == {"id": pid("inviter-1"), "name": "Nikhil Fakename"}
    assert read["planning_status"] == "accepted"


def test_a_household_an_admin_creates_is_proposed_and_accepted_by_them_in_one_step(make_client):
    admin = make_client()
    sign_in_as(admin, "admin-2")

    made = admin.post("/api/households", json={"name": "Rao family", "default_side": "bride"}).json()

    assert made["proposer"] == {"id": pid("admin-2"), "name": "Lakshmi Testrao"}
    assert made["planning_status"] == "accepted"
    assert made["accepted"]["by"] == {"id": pid("admin-2"), "name": "Lakshmi Testrao"}


# --- Reach ------------------------------------------------------------------------------------


def test_an_inviter_lists_and_reads_only_the_households_accepted_under_them(inviter):
    listed = inviter.get("/api/households", params={"limit": 200}).json()

    assert sorted(h["id"] for h in listed["households"]) == sorted(str(h.id) for h in mine("inviter-2"))
    assert listed["total"] == len(mine("inviter-2"))
    for h in listed["households"]:
        assert inviter.get(f"/api/households/{h['id']}").status_code == 200


def test_a_household_outside_reach_is_not_found_exactly_like_one_that_does_not_exist(inviter):
    outside = inviter.get(f"/api/households/{KNOWN.id}")
    missing = inviter.get(f"/api/households/{uuid.uuid4()}")

    assert (outside.status_code, outside.json()) == (404, NOT_FOUND)
    assert (missing.status_code, missing.json()) == (404, NOT_FOUND)
    assert KNOWN_SEED_GUEST["name"] not in outside.text


def test_a_search_never_finds_a_household_outside_reach_even_by_its_phone(inviter):
    found = inviter.get("/api/households", params={"q": KNOWN_SEED_GUEST["phone"]}).json()

    assert found == {"households": [], "total": 0}


def test_admins_and_the_super_admin_reach_every_accepted_household(make_client, boss):
    admin = make_client()
    sign_in_as(admin, "admin-2")

    for person in (admin, boss):
        assert person.get(f"/api/households/{KNOWN.id}").status_code == 200
        assert person.get("/api/households", params={"limit": 200}).json()["total"] == len(CAST.households)


def test_a_coordinator_is_refused_by_permission_and_a_stranger_is_asked_to_sign_in(make_client):
    coordinator, stranger = make_client(), make_client()
    sign_in_as(coordinator, "coordinator-1")

    assert coordinator.get(f"/api/households/{KNOWN.id}").status_code == 403
    assert coordinator.get("/api/households").status_code == 403
    assert stranger.get(f"/api/households/{KNOWN.id}").status_code == 401


def test_proposed_rejected_and_withdrawn_households_are_in_nobodys_reach(make_client, boss, dev_db):
    admin = make_client()
    sign_in_as(admin, "admin-1")
    for status in ("proposed", "rejected", "withdrawn"):
        set_status(dev_db, KNOWN.id, status)

        for person in (admin, boss):
            assert person.get(f"/api/households/{KNOWN.id}").status_code == 404
            assert person.patch(f"/api/households/{KNOWN.id}", json={"home_city": "Pune"}).status_code == 404
            assert person.get(f"/api/households/{KNOWN.id}/history").status_code == 404
            listed = person.get("/api/households", params={"limit": 200}).json()
            assert str(KNOWN.id) not in [h["id"] for h in listed["households"]]
            assert listed["total"] == len(CAST.households) - 1


def test_a_proposed_household_is_never_named_as_sharing_a_contact(make_client, dev_db):
    admin = make_client()
    sign_in_as(admin, "admin-1")
    made = admin.post(
        "/api/households", json={"name": "Shares a phone", "default_side": "groom",
                                 "contacts": [{"kind": "phone", "value": KNOWN_SEED_GUEST["phone"]}]},
    ).json()
    assert [s["id"] for c in made["contacts"] for s in c["shared_with"]] == [str(KNOWN.id)]

    set_status(dev_db, KNOWN.id, "proposed")

    assert [s for c in admin.get(f"/api/households/{made['id']}").json()["contacts"] for s in c["shared_with"]] == []


def test_granting_and_revoking_reach_every_household_applies_on_the_next_request(boss, inviter):
    assert inviter.get(f"/api/households/{KNOWN.id}").status_code == 404

    grant_id = grant(boss, "inviter-2", "reach_every_household")
    assert inviter.get(f"/api/households/{KNOWN.id}").status_code == 200

    boss.post(f"/api/access/grants/{grant_id}/revoke", json={"note": "done"})
    assert inviter.get(f"/api/households/{KNOWN.id}").status_code == 404


def test_deactivating_a_person_ends_their_reach_at_once(boss, inviter):
    own = mine("inviter-2")[0]
    assert inviter.get(f"/api/households/{own.id}").status_code == 200

    assert boss.post(f"/api/people/{pid('inviter-2')}/deactivate", json={}).status_code == 200

    assert inviter.get(f"/api/households/{own.id}").status_code == 401


def test_an_outside_reach_refusal_is_logged_with_ids_only(inviter):
    with logs.capture() as lines:
        inviter.get(f"/api/households/{KNOWN.id}")
        inviter.patch(f"/api/households/{KNOWN.id}", json={"name": "Nope"})

    refused = [line for line in lines if line["event"] == "household refused"]
    assert [(r["level"], r["user"], r["permission"], r["route"], r["household"]) for r in refused] == [
        ("warning", pid("inviter-2"), "manage_households", "/api/households/{household_id}", str(KNOWN.id))
    ] * 2
    text = json.dumps(lines)
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"], "Testwani"):
        assert secret not in text


def test_send_to_circle_and_manage_invitations_are_household_scoped():
    assert REGISTRY["send_to_circle"].household_scoped
    assert REGISTRY["manage_invitations"].household_scoped
