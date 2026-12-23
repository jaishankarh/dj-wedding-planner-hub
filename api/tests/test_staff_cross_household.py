"""The staff half of the cross-Household test (Spec 2.2, #126; ADR-024): every route asking a
Household-scoped Permission (`STAFF_CATALOGUE` in `cross_household.py`) is tried by an Inviter who
holds the Permission, aimed at a Household in their Circle (it must work: the probe is live) and at
the Known Seed Guest's Household, accepted under another Inviter (404, none of its data); by a
Coordinator (403) and by nobody (401). The inventory half fails when such a route has no entry."""

import pytest
from fastapi import Depends

from cross_household import OUTSIDE_REACH, STAFF_CATALOGUE, Entry, Target, markers, uncovered_staff_routes
from staff_harness import Clock, clock, client, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api.app import create_app
from wedding_api.route_policy import FORBIDDEN_BODY, household_routes, require, require_household, undeclared_routes
from wedding_api.seed_data import build_cast, household_contacts, household_proposers, staff_id

CAST = build_cast()
CONTACTS = household_contacts(CAST)
PROPOSERS = household_proposers(CAST)


def target(household) -> Target:
    phone = next(c for c in CONTACTS[household.key] if c.kind == "phone")
    return Target(household, household.guests[0], phone)


OUTSIDE = target(CAST.households[0])  # the Known Seed Guest's, accepted under inviter-1
OWN = target(next(h for h in CAST.households[:-1] if PROPOSERS[h.key] == "inviter-2" and len(h.guests) < 5))
ENTRIES = sorted(STAFF_CATALOGUE.values(), key=lambda e: e.key)
IDS = [f"{e.method} {e.path}" for e in ENTRIES]


def call(client, entry: Entry, t: Target):
    probe = entry.aim(t)
    return client.request(entry.method, entry.path.format(**probe.path_params), json=probe.json)


def carries(response, t: Target) -> list[str]:
    return [m for m in markers(t) if m and m in response.text]


@pytest.fixture
def inviter(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")
    for permission in ("manage_households", "manage_invitations", "bulk_send"):
        made = boss.post(f"/api/access/people/{staff_id('inviter-2')}/grants", json={"permission": permission})
        assert made.status_code in (200, 201), made.text
    person = make_client()
    sign_in_as(person, "inviter-2")
    return person


# --- The catalogue covers every Household-scoped route -------------------------------------


def test_every_household_scoped_route_has_a_staff_catalogue_entry(client):
    assert uncovered_staff_routes(client.app) == []
    assert set(STAFF_CATALOGUE) == set(household_routes(client.app))  # and no stale entry


def test_a_household_scoped_route_without_an_entry_fails_the_catalogue_check(dev_db):
    app = create_app()

    @app.get("/api/households/{household_id}/test-only")
    def thing(household_id: str, actor=require_household("manage_households")):
        return {}

    assert undeclared_routes(app) == []
    assert uncovered_staff_routes(app) == ["GET /api/households/{household_id}/test-only"]


def test_a_household_route_checking_a_household_scoped_permission_with_plain_require_fails_the_inventory(dev_db):
    app = create_app()

    @app.get("/api/households/{household_id}/forgot-reach")
    def thing(household_id: str, actor=require("fix_contacts")):
        return {}

    assert undeclared_routes(app) == ["GET /api/households/{household_id}/forgot-reach: a Household route must use require_household"]


def test_require_household_refuses_a_permission_that_is_not_household_scoped():
    with pytest.raises(ValueError):
        require_household("view_costs")


# --- Each entry, each way in ----------------------------------------------------------------


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_the_inviter_reaches_a_household_in_their_circle_so_the_probe_is_live(inviter, entry):
    response = call(inviter, entry, OWN)

    assert response.status_code == entry.ok_status, response.text


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_household_outside_the_inviters_reach_answers_not_found_with_none_of_its_data(inviter, entry):
    response = call(inviter, entry, OUTSIDE)

    if entry.ids_refusal is not None:
        assert (response.status_code, response.json()) == entry.ids_refusal == OUTSIDE_REACH
    assert carries(response, OUTSIDE) == []


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_coordinator_is_refused_by_permission_with_no_data(make_client, entry):
    person = make_client()
    sign_in_as(person, "coordinator-1")

    response = call(person, entry, OUTSIDE)

    assert (response.status_code, response.json()) == (403, FORBIDDEN_BODY)
    assert carries(response, OUTSIDE) == []


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_nobody_signed_in_is_asked_to_sign_in_with_no_data(client, entry):
    response = call(client, entry, OUTSIDE)

    assert response.status_code == 401
    assert carries(response, OUTSIDE) == []
