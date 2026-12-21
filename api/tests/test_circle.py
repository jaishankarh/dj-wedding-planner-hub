"""The Inviter's Circle and Contact correction (Spec 2.2, #130).

Signed in as seeded staff through the HTTP API against a real PostgreSQL with the seed wedding.
The Known Seed Guest's Household is accepted under `inviter-1`; `inviter-2` has others; a Proposed
Household is in nobody's Circle. State is set up and read back through the endpoints.
"""

import json

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast("standard")
PROPOSERS = household_proposers(CAST)
KNOWN = CAST.households[0]  # accepted under inviter-1
OTHERS = next(h for h in CAST.households if PROPOSERS[h.key] == "inviter-2")
NOT_FOUND = {"error": "not_found"}
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
SEEN_FIELDS = {"id", "name", "default_side", "preferred_language", "preferred_channel", "reasons", "guests", "contacts"}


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


def family(name="Iyer family", phone="98450 12345"):
    return {
        "name": name, "default_side": "groom", "preferred_language": "kn", "preferred_channel": "whatsapp",
        "contacts": [{"kind": "phone", "value": phone}], "guests": [{"name": "Ramesh Iyer"}], "note": "n",
    }


def circle(c):
    return {h["name"]: h for h in c.get("/api/circle").json()["households"]}


def phone_of(view):
    return next(c for c in view["contacts"] if c["kind"] == "phone")


def db_rows(db_url, sql):
    engine = sa.create_engine(db_url)
    with engine.connect() as conn:
        rows = conn.execute(sa.text(sql)).all()
    engine.dispose()
    return rows


# --- My Circle ------------------------------------------------------------------------------


def test_my_circle_lists_the_households_accepted_under_the_inviter_with_the_reason(who):
    listed = who("inviter-1").get("/api/circle")

    assert listed.status_code == 200
    ids = {h["id"] for h in listed.json()["households"]}
    assert ids == {str(h.id) for h in CAST.households if PROPOSERS[h.key] == "inviter-1"}
    assert all(h["reasons"] == ["accepted_under_you"] for h in listed.json()["households"])
    assert str(KNOWN.id) in ids


def test_the_list_holds_exactly_what_can_be_opened_and_nothing_else(who):
    inviter = who("inviter-2")
    listed = inviter.get("/api/circle").json()["households"]

    assert listed and all(inviter.get(f"/api/circle/{h['id']}").status_code == 200 for h in listed)
    assert str(KNOWN.id) not in {h["id"] for h in listed}


def test_a_household_accepted_under_the_inviter_appears_on_their_next_request(who):
    inviter = who("inviter-1")
    before = len(inviter.get("/api/circle").json()["households"])
    made = inviter.post("/api/proposals", json=family()).json()["id"]
    assert len(inviter.get("/api/circle").json()["households"]) == before  # Proposed: not yet
    assert inviter.get(f"/api/circle/{made}").status_code == 404

    accepted = who("admin-1").post(f"/api/acceptance-queue/{made}/accept", json={"proposer_id": pid("inviter-1")})
    assert accepted.status_code == 200, accepted.text

    after = inviter.get("/api/circle").json()["households"]
    assert len(after) == before + 1
    assert next(h for h in after if h["id"] == made)["reasons"] == ["accepted_under_you"]
    assert inviter.get(f"/api/circle/{made}").status_code == 200


def test_the_circle_household_view_shows_only_the_allowed_fields(who):
    view = who("inviter-1").get(f"/api/circle/{KNOWN.id}").json()

    assert set(view) == SEEN_FIELDS
    assert view["name"].startswith(KNOWN.family_name)
    assert view["reasons"] == ["accepted_under_you"]
    assert phone_of(view)["value"]
    assert all(set(g) == {"id", "name", "side"} for g in view["guests"]) and view["guests"]
    text = json.dumps(view)
    for hidden in ("staff_note", "diet", "birth_date", "stated_age", "age_group", "access_needs", "food_needs", "proposer", "planning_status"):
        assert hidden not in text


def test_a_holder_of_reach_every_household_who_also_holds_fix_contacts_sees_them_all(who):
    who("super-admin").post(f"/api/access/people/{pid('admin-1')}/grants", json={"permission": "fix_contacts"})
    listed = who("admin-1").get("/api/circle").json()["households"]

    assert len(listed) == len([h for h in CAST.households])
    assert {r for h in listed for r in h["reasons"]} == {"every_household"}


# --- Access ---------------------------------------------------------------------------------


def test_a_household_outside_the_circle_answers_not_found_whatever_the_route(who):
    inviter = who("inviter-2")
    phone = next(c for c in who("inviter-1").get(f"/api/circle/{KNOWN.id}").json()["contacts"] if c["kind"] == "phone")

    for method, path, body in [
        ("GET", f"/api/circle/{KNOWN.id}", None),
        ("POST", f"/api/circle/{KNOWN.id}/contacts", {"kind": "email", "value": "x@seed.invalid"}),
        ("PATCH", f"/api/circle/{KNOWN.id}/contacts/{phone['id']}", {"value": "98450 99999"}),
        ("POST", f"/api/circle/{KNOWN.id}/contacts/{phone['id']}/remove", {}),
    ]:
        r = inviter.request(method, path, json=body)
        assert (r.status_code, r.json()) == (404, NOT_FOUND), path
        assert KNOWN.family_name not in r.text and str(KNOWN.guests[0].id) not in r.text
    assert inviter.get("/api/circle/not-a-uuid").status_code == 404
    assert phone_of(who("inviter-1").get(f"/api/circle/{KNOWN.id}").json())["id"] == phone["id"]  # none of it changed


def test_a_proposed_household_is_in_nobodys_circle_not_even_its_proposers(who):
    made = who("inviter-1").post("/api/proposals", json=family()).json()["id"]

    for key in ("inviter-1", "inviter-2", "super-admin"):
        assert who(key).get(f"/api/circle/{made}").status_code == 404


def test_a_coordinator_is_refused_and_nobody_signed_in_is_asked_to_sign_in(who, client):
    coordinator = who("coordinator-1")

    assert (coordinator.get("/api/circle").status_code, coordinator.get("/api/circle").json()) == (403, FORBIDDEN)
    assert coordinator.get(f"/api/circle/{KNOWN.id}").status_code == 403
    assert client.get("/api/circle").status_code == 401
    assert client.get(f"/api/circle/{KNOWN.id}").status_code == 401


def test_a_proposer_of_a_household_accepted_under_someone_else_sees_only_accepted(who, dev_db):
    # Two proposers on one Household arrives with merging (#129); until then put the second one in directly.
    engine = sa.create_engine(dev_db)
    with engine.begin() as conn:
        conn.execute(
            sa.text("INSERT INTO proposals (id, household_id, proposer_id, how) VALUES (gen_random_uuid(), :h, :p, 'merged')"),
            {"h": KNOWN.id, "p": staff_id("inviter-2")},
        )
    engine.dispose()
    other = who("inviter-2")
    row = next(p for p in other.get("/api/proposals/mine").json()["proposals"] if p["id"] == str(KNOWN.id))

    assert row["status"] == "accepted"
    # `merged` (#129) only repeats what the proposer saw while it was Proposed; nothing about the accepted Household.
    assert set(row) <= {"id", "name", "status", "changed_at", "proposed_at", "merged"}
    detail = other.get(f"/api/proposals/{KNOWN.id}").json()
    assert detail["status"] == "accepted"
    assert not set(detail) & {"contacts", "guests", "proposers", "note", "proposer", "accepted"}
    assert other.get(f"/api/circle/{KNOWN.id}").status_code == 404  # not in their Circle: accepted under inviter-1
    assert str(KNOWN.id) not in {h["id"] for h in other.get("/api/circle").json()["households"]}
