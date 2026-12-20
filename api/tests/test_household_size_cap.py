"""The Household Size Cap (Spec 2.1, #141): one capacity check ("may this Household take N more
Guests?") that every path adding a Guest goes through. Through the HTTP API and the Households
module against a real PostgreSQL with the seed wedding."""

import threading
import uuid

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api.seed_data import build_cast

CAP = 8


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


@pytest.fixture
def boss(make_client):
    person = make_client()
    sign_in_as(person, "super-admin")
    return person


def names(n, start=1):
    return [{"name": f"Cap Guest {i}"} for i in range(start, start + n)]


def create(person, guests, name="Cap household"):
    response = person.post("/api/households", json={"name": name, "default_side": "groom", "guests": guests})
    assert response.status_code == 201, response.text
    return response.json()


def add(person, household, name="One More", expect=201, **body):
    response = person.post(f"/api/households/{household['id']}/guests", json={"name": name, **body})
    assert response.status_code == expect, response.text
    return response.json()


def set_cap(boss, value):
    assert boss.put("/api/settings", json={"size_cap": value}).status_code == 200


FULL = {"error": "household_full", "size_cap": CAP, "guest_count": CAP}


def test_adding_a_guest_past_the_cap_is_refused_for_an_admin_and_the_super_admin_alike(admin, boss):
    household = create(admin, names(CAP))

    for person in (admin, boss):
        assert add(person, household, expect=409) == FULL
    assert len(admin.get(f"/api/households/{household['id']}").json()["guests"]) == CAP


def test_the_last_place_can_be_filled_then_the_next_is_refused(admin):
    household = create(admin, names(CAP - 1))

    add(admin, household, "Last Place")

    assert add(admin, household, expect=409) == FULL


def test_infants_count_towards_the_cap(admin, boss):
    household = create(admin, names(CAP - 1))
    infant = add(boss, household, "Tiny One", stated_age=0)  # ages need Enter RSVPs, which the Super Admin holds
    assert next(g for g in infant["guests"] if g["name"] == "Tiny One")["age_group"] == "infant"

    assert add(admin, household, expect=409) == FULL


def test_removed_guests_do_not_count(admin):
    household = create(admin, names(CAP))
    gone = household["guests"][0]
    assert admin.post(f"/api/households/{household['id']}/guests/{gone['id']}/remove", json={}).status_code == 200

    add(admin, household, "Takes The Place")

    assert add(admin, household, expect=409) == FULL


def test_creating_a_household_with_more_guests_than_the_cap_is_refused_and_nothing_is_made(admin):
    response = admin.post("/api/households", json={"name": "Too many", "default_side": "bride", "guests": names(CAP + 1)})

    assert response.status_code == 409
    assert response.json() == {"error": "household_full", "size_cap": CAP, "guest_count": 0}
    assert admin.get("/api/households", params={"q": "Too many"}).json()["total"] == 0


def test_a_household_created_with_exactly_the_cap_is_allowed(admin):
    assert len(create(admin, names(CAP))["guests"]) == CAP


def test_the_check_reads_the_live_cap_and_lowering_it_removes_nobody_and_flags_the_household(admin, boss):
    household = create(admin, names(6), "Six people")
    other = create(admin, names(2), "Two people")
    assert household["warnings"] == [] and admin.get("/api/households", params={"over_cap": "true"}).json()["total"] == 0

    set_cap(boss, 5)

    read = admin.get(f"/api/households/{household['id']}").json()
    assert len(read["guests"]) == 6 and "over_size_cap" in read["warnings"]
    assert "over_size_cap" not in admin.get(f"/api/households/{other['id']}").json()["warnings"]
    flagged = admin.get("/api/households", params={"over_cap": "true", "limit": 200}).json()
    flagged_names = [h["name"] for h in flagged["households"]]
    assert "Six people" in flagged_names and "Two people" not in flagged_names
    assert flagged["total"] == 2  # and the seed's Household that sits at the default cap of 8
    assert all("over_size_cap" in h["warnings"] for h in flagged["households"])
    assert "Six people" not in [h["name"] for h in admin.get("/api/households", params={"over_cap": "false", "limit": 200}).json()["households"]]
    refused = add(admin, household, expect=409)
    assert refused == {"error": "household_full", "size_cap": 5, "guest_count": 6}
    add(admin, other, "Fits")  # 3 of 5


def test_raising_the_cap_allows_additions_again_and_clears_the_warning(admin, boss):
    household = create(admin, names(CAP))
    add(admin, household, expect=409)

    set_cap(boss, 10)

    add(admin, household, "Ninth")
    assert "over_size_cap" not in admin.get(f"/api/households/{household['id']}").json()["warnings"]


def test_a_bad_over_cap_filter_is_refused(admin):
    response = admin.get("/api/households", params={"over_cap": "maybe"})

    assert response.status_code == 422
    assert response.json()["fields"] == {"over_cap": "invalid_over_cap"}


def test_the_seed_has_one_household_exactly_at_the_default_cap(admin):
    rows = admin.get("/api/households", params={"limit": 200}).json()["households"]

    assert [h["guest_count"] for h in rows].count(CAP) == 1
    assert max(h["guest_count"] for h in rows) == CAP
    full = next(h for h in rows if h["guest_count"] == CAP)
    assert add(admin, {"id": full["id"]}, expect=409) == FULL
    assert full["warnings"].count("over_size_cap") == 0


def test_two_concurrent_adds_at_one_below_the_cap_give_exactly_one_success(admin, dev_db, clock):
    from conftest import _sa_url
    from wedding_api.db import create_engine
    from wedding_api.households import Households, HouseholdFull
    from wedding_api.seed_data import staff_id

    household = create(admin, names(CAP - 1))
    engine = create_engine(_sa_url(dev_db))
    module = Households(engine, clock)
    admin_id = staff_id("admin-1")
    barrier = threading.Barrier(2)
    outcomes = []

    def attempt(name):
        barrier.wait()
        try:
            module.add_guest(admin_id, uuid.UUID(household["id"]), {"name": name})
            outcomes.append("added")
        except HouseholdFull:
            outcomes.append("full")

    threads = [threading.Thread(target=attempt, args=(f"Racer {i}",)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    engine.dispose()

    assert sorted(outcomes) == ["added", "full"]
    assert len(admin.get(f"/api/households/{household['id']}").json()["guests"]) == CAP


def test_the_public_capacity_check_answers_for_n_more_guests(admin, dev_db, clock):
    from conftest import _sa_url
    from wedding_api.db import create_engine
    from wedding_api.households import Households, HouseholdFull

    household = create(admin, names(CAP - 2))
    engine = create_engine(_sa_url(dev_db))
    module = Households(engine, clock)

    with engine.begin() as conn:
        module.require_room(conn, uuid.UUID(household["id"]), 2)  # exactly fits
        with pytest.raises(HouseholdFull) as refused:
            module.require_room(conn, uuid.UUID(household["id"]), 3)
    assert (refused.value.size_cap, refused.value.guest_count) == (CAP, CAP - 2)
    engine.dispose()


def test_another_households_data_is_never_touched_by_a_refused_add(admin):
    full = create(admin, names(CAP), "Full one")
    roomy = create(admin, names(2), "Roomy one")

    add(admin, full, expect=409)

    assert len(admin.get(f"/api/households/{roomy['id']}").json()["guests"]) == 2
    history = admin.get(f"/api/households/{full['id']}/history").json()["entries"]
    assert len([e for e in history if e["action"] == "guest_added"]) == CAP  # the refusal wrote nothing
