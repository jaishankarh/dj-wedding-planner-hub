"""Birth date or age, and the derived Age Group (Spec 2.1, #140), through the HTTP API against real
PostgreSQL and the seed wedding."""

import logging
from datetime import timedelta

import pytest

from conftest import query
from staff_harness import no_enter_rsvps_by_default, client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts

KNOWN_HOUSEHOLD = build_cast("standard").households[0]
OTHER_HOUSEHOLD = build_cast("standard").households[1]
KNOWN_GUEST_ID = str(next(g.id for g in KNOWN_HOUSEHOLD.guests if g.key == KNOWN_SEED_GUEST["key"]))
OTHER_GUEST_ID = str(OTHER_HOUSEHOLD.guests[0].id)
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
TODAY = "2027-01-04"  # the test clock


@pytest.fixture
def admin(client, dev_db):
    no_enter_rsvps_by_default(dev_db)
    sign_in_as(client, "admin-1")
    return client


@pytest.fixture
def boss(make_client):
    c = make_client()
    sign_in_as(c, "super-admin")
    return c


def create(person, guests=({"name": "Suresh Rao"}, {"name": "Padma Rao"})):
    response = person.post("/api/households", json={"name": "Rao family", "default_side": "bride", "guests": list(guests)})
    assert response.status_code == 201, response.text
    return response.json()


def guest(household, name):
    return next(g for g in household["guests"] if g["name"] == name)


def read(person, household_id):
    return person.get(f"/api/households/{household_id}").json()


def patch(person, household, who, **body):
    return person.patch(f"/api/households/{household['id']}/guests/{guest(household, who)['id']}", json=body)


# --- Age Group on read -------------------------------------------------------------------------


def test_every_guest_shows_an_age_group_and_neither_birth_date_nor_age_is_an_adult(admin):
    household = create(admin)
    assert [g["age_group"] for g in household["guests"]] == ["adult", "adult"]
    assert household["guests"][0]["birth_date"] is None and household["guests"][0]["stated_age"] is None


@pytest.mark.parametrize("age, group", [(0, "infant"), (4, "infant"), (5, "child"), (12, "child"), (13, "teen"), (17, "teen"), (18, "adult"), (120, "adult")])
def test_a_stated_age_gives_the_age_group_at_each_band_edge(boss, age, group):
    household = create(boss)
    assert patch(boss, household, "Padma Rao", stated_age=age).status_code == 200
    padma = guest(read(boss, household["id"]), "Padma Rao")
    assert (padma["stated_age"], padma["age_group"]) == (age, group)


@pytest.mark.parametrize(
    "birth, group",
    [("2027-01-04", "infant"), ("2022-01-05", "infant"), ("2022-01-04", "child"), ("2014-01-05", "child"),
     ("2014-01-04", "teen"), ("2009-01-05", "teen"), ("2009-01-04", "adult")],
)
def test_a_birth_date_gives_the_age_group_as_of_today_while_every_ceremony_is_date_to_be_announced(boss, dev_db, birth, group):
    query(dev_db, "UPDATE ceremonies SET date = NULL, start_time = NULL")  # no first Ceremony date: the reference date is today
    household = create(boss)
    assert patch(boss, household, "Padma Rao", birth_date=birth).status_code == 200
    padma = guest(read(boss, household["id"]), "Padma Rao")
    assert (padma["birth_date"], padma["age_group"]) == (birth, group)


@pytest.mark.parametrize(
    "birth, group",  # the seed's first Ceremony is 2027-02-13 (C), 40 days after the test clock's today
    [("2022-02-14", "infant"), ("2022-02-13", "child"), ("2014-01-05", "teen"), ("2014-02-14", "child"), ("2009-02-13", "adult")],
)
def test_a_birth_date_gives_the_age_group_as_of_the_first_ceremonys_date(boss, birth, group):
    household = create(boss)
    assert patch(boss, household, "Padma Rao", birth_date=birth).status_code == 200
    assert guest(read(boss, household["id"]), "Padma Rao")["age_group"] == group


def test_changing_the_band_edges_changes_age_groups_on_the_next_read_with_no_guest_write(boss):
    household = create(boss)
    patch(boss, household, "Padma Rao", stated_age=15)
    assert guest(read(boss, household["id"]), "Padma Rao")["age_group"] == "teen"
    updated = read(boss, household["id"])["guests"]
    assert boss.put("/api/settings", json={"child_from": 5, "teen_from": 16, "adult_from": 20}).status_code == 200
    after = read(boss, household["id"])
    assert guest(after, "Padma Rao")["age_group"] == "child"
    assert [g["id"] for g in after["guests"]] == [g["id"] for g in updated]
    assert guest(after, "Padma Rao")["details_entered"] == guest(household | {"guests": updated}, "Padma Rao")["details_entered"]
    boss.put("/api/settings", json={"child_from": 4, "teen_from": 10, "adult_from": 15})
    assert guest(read(boss, household["id"]), "Padma Rao")["age_group"] == "adult"


# --- Entering ages -----------------------------------------------------------------------------


def test_the_super_admin_enters_an_age_with_provenance_and_history(boss):
    household = create(boss)
    response = patch(boss, household, "Padma Rao", stated_age=9, how="phone")
    assert response.status_code == 200
    padma = guest(response.json(), "Padma Rao")
    assert padma["details_entered"]["how"] == "phone" and padma["details_entered"]["by"]["name"]
    entries = boss.get(f"/api/households/{household['id']}/history").json()["entries"]
    assert entries[0]["action"] == "guest_changed" and entries[0]["changes"]["stated_age"] == {"old": None, "new": 9}


def test_an_admin_without_enter_rsvps_is_refused_age_fields_and_nothing_changes(admin):
    household = create(admin)
    for body in ({"stated_age": 30}, {"birth_date": "1990-01-01"}):
        response = patch(admin, household, "Padma Rao", **body)
        assert (response.status_code, response.json()) == (403, FORBIDDEN)
    added = admin.post(f"/api/households/{household['id']}/guests", json={"name": "Kid Rao", "stated_age": 6})
    assert (added.status_code, added.json()) == (403, FORBIDDEN)
    made = admin.post("/api/households", json={"name": "New", "default_side": "bride", "guests": [{"name": "Kid", "stated_age": 6}]})
    assert (made.status_code, made.json()) == (403, FORBIDDEN)
    after = read(admin, household["id"])
    assert [g["name"] for g in after["guests"]] == ["Padma Rao", "Suresh Rao"] and guest(after, "Padma Rao")["stated_age"] is None
    assert "New" not in [h["name"] for h in admin.get("/api/households").json()["households"]]


def test_an_admin_may_still_edit_an_adults_details_and_may_add_a_guest_without_an_age(admin):
    household = create(admin)
    assert patch(admin, household, "Padma Rao", diet="veg", staff_note="Helper").status_code == 200
    assert admin.post(f"/api/households/{household['id']}/guests", json={"name": "Ravi Rao"}).status_code == 201


def test_a_minors_diet_needs_and_age_need_enter_rsvps_but_name_side_and_note_do_not(admin, boss):
    household = create(boss, guests=({"name": "Suresh Rao"}, {"name": "Kid Rao", "stated_age": 7}))
    for body in ({"diet": "veg"}, {"food_needs": ["vegan"]}, {"access_needs": ["wheelchair"]}, {"stated_age": 8}, {"birth_date": "2020-01-01"}):
        assert patch(admin, household, "Kid Rao", **body).status_code == 403, body
    assert patch(admin, household, "Kid Rao", name="Kiddo Rao", side="groom", staff_note="Needs a booster seat").status_code == 200
    kid = guest(read(admin, household["id"]), "Kiddo Rao")
    assert (kid["diet"], kid["stated_age"]) == (None, 7)
    assert admin.patch(f"/api/households/{household['id']}/guests/{kid['id']}", json={"stated_age": 7, "name": "Kiddo Rao"}).status_code == 200  # no change
    assert boss.patch(f"/api/households/{household['id']}/guests/{kid['id']}", json={"diet": "veg", "how": "in_person"}).status_code == 200


def test_an_admin_whose_role_holds_enter_rsvps_may_enter_ages(make_client, boss):
    assert boss.put("/api/rsvp-access/rules", json={"default_roles": ["admin"]}).status_code == 200
    admin = make_client()
    sign_in_as(admin, "admin-1")
    household = create(admin)
    response = patch(admin, household, "Padma Rao", stated_age=11, how="family_list")
    assert response.status_code == 200
    assert guest(response.json(), "Padma Rao")["details_entered"]["how"] == "family_list"
    assert guest(response.json(), "Padma Rao")["details_entered"]["by"]["name"]


# --- Validation --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body, field, code",
    [
        ({"birth_date": "2027-01-05"}, "birth_date", "birth_date_in_future"),
        ({"birth_date": "2026-12-31", "stated_age": 1}, "stated_age", "age_and_birth_date"),
        ({"birth_date": "1906-12-31"}, "birth_date", "birth_date_too_old"),
        ({"birth_date": "not a date"}, "birth_date", "invalid_birth_date"),
        ({"birth_date": 5}, "birth_date", "invalid_birth_date"),
        ({"stated_age": -1}, "stated_age", "invalid_age"),
        ({"stated_age": 121}, "stated_age", "invalid_age"),
        ({"stated_age": "9"}, "stated_age", "invalid_age"),
        ({"stated_age": 9.5}, "stated_age", "invalid_age"),
        ({"stated_age": True}, "stated_age", "invalid_age"),
    ],
)
def test_bad_ages_are_refused_without_echoing_the_value(boss, body, field, code):
    household = create(boss)
    response = patch(boss, household, "Padma Rao", **body)
    assert response.status_code == 422
    assert response.json() == {"error": "invalid_request", "fields": {field: code}}
    assert guest(read(boss, household["id"]), "Padma Rao")["stated_age"] is None


def test_the_edges_of_the_valid_range_are_accepted(boss):
    household = create(boss)
    for body in ({"stated_age": 0}, {"stated_age": 120}, {"birth_date": TODAY}, {"birth_date": "1907-01-04"}):
        assert patch(boss, household, "Padma Rao", **body).status_code == 200, body


def test_setting_one_replaces_the_other_and_null_clears(boss):
    household = create(boss)
    patch(boss, household, "Padma Rao", birth_date="2015-05-05")
    padma = guest(patch(boss, household, "Padma Rao", stated_age=40).json(), "Padma Rao")
    assert (padma["birth_date"], padma["stated_age"]) == (None, 40)
    padma = guest(patch(boss, household, "Padma Rao", stated_age=None).json(), "Padma Rao")
    assert (padma["stated_age"], padma["age_group"]) == (None, "adult")


def test_a_guest_added_with_an_age_through_create_and_add(boss):
    household = create(boss, guests=({"name": "Suresh Rao"}, {"name": "Baby Rao", "stated_age": 1}))
    assert guest(household, "Baby Rao")["age_group"] == "infant"
    added = boss.post(f"/api/households/{household['id']}/guests", json={"name": "Teen Rao", "birth_date": "2012-01-01", "how": "phone"})
    assert added.status_code == 201
    assert guest(added.json(), "Teen Rao")["age_group"] == "teen"
    bad = boss.post(f"/api/households/{household['id']}/guests", json={"name": "Odd Rao", "stated_age": 200})
    assert bad.status_code == 422


# --- Minors can't own a Contact ----------------------------------------------------------------


def test_linking_a_contact_to_a_minor_is_refused(boss):
    household = create(boss, guests=({"name": "Suresh Rao"}, {"name": "Kid Rao", "stated_age": 10}))
    kid = guest(household, "Kid Rao")
    response = boss.post(f"/api/households/{household['id']}/contacts", json={"kind": "phone", "value": "9811122233", "owner_guest_id": kid["id"]})
    assert response.status_code == 422
    assert response.json() == {"error": "invalid_request", "fields": {"owner_guest_id": "minor_cannot_own_contact"}}
    assert read(boss, household["id"])["contacts"] == []
    adult = guest(household, "Suresh Rao")
    assert boss.post(f"/api/households/{household['id']}/contacts", json={"kind": "phone", "value": "9811122233", "owner_guest_id": adult["id"]}).status_code == 201


def test_changing_a_contacts_owner_to_a_minor_is_refused(boss):
    household = create(boss, guests=({"name": "Suresh Rao"}, {"name": "Kid Rao", "birth_date": "2020-02-02"}))
    contact = boss.post(f"/api/households/{household['id']}/contacts", json={"kind": "phone", "value": "9811122233"}).json()["contact"]
    response = boss.patch(f"/api/households/{household['id']}/contacts/{contact['id']}", json={"owner_guest_id": guest(household, "Kid Rao")["id"]})
    assert (response.status_code, response.json()["fields"]) == (422, {"owner_guest_id": "minor_cannot_own_contact"})


@pytest.mark.parametrize("body, field", [({"stated_age": 9}, "stated_age"), ({"birth_date": "2018-05-05"}, "birth_date")])
def test_entering_an_age_that_makes_a_contacts_owner_a_minor_is_refused(boss, body, field):
    household = create(boss)
    suresh = guest(household, "Suresh Rao")
    boss.post(f"/api/households/{household['id']}/contacts", json={"kind": "phone", "value": "9811122233", "owner_guest_id": suresh["id"]})
    response = patch(boss, household, "Suresh Rao", **body)
    assert (response.status_code, response.json()["fields"]) == (422, {field: "minor_cannot_own_contact"})
    after = guest(read(boss, household["id"]), "Suresh Rao")
    assert after["stated_age"] is None and after["birth_date"] is None
    assert patch(boss, household, "Suresh Rao", stated_age=40).status_code == 200  # an adult age is fine


def test_the_band_edges_decide_who_is_a_minor_for_a_new_contact_link(boss):
    household = create(boss, guests=({"name": "Suresh Rao"}, {"name": "Young Rao", "stated_age": 17}))
    young = guest(household, "Young Rao")
    path = f"/api/households/{household['id']}/contacts"
    body = {"kind": "email", "value": "young@example.com", "owner_guest_id": young["id"]}
    assert boss.post(path, json=body).status_code == 422
    boss.put("/api/settings", json={"adult_from": 16})
    assert boss.post(path, json=body).status_code == 201


# --- Access ------------------------------------------------------------------------------------


def test_another_households_guest_through_this_path_is_not_found_and_nothing_changes(boss):
    other = boss.get(f"/api/households/{OTHER_HOUSEHOLD.id}").json()
    response = boss.patch(f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{OTHER_GUEST_ID}", json={"stated_age": 4})
    assert response.status_code == 404
    assert boss.get(f"/api/households/{OTHER_HOUSEHOLD.id}").json() == other


def test_inviter_coordinator_and_signed_out_are_refused(make_client):
    path = f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{KNOWN_GUEST_ID}"
    for key in ("inviter-1", "coordinator-1"):
        c = make_client()
        sign_in_as(c, key)
        r = c.patch(path, json={"stated_age": 4})
        assert (r.status_code, r.json()) == (403, FORBIDDEN), key
    assert make_client().patch(path, json={"stated_age": 4}).status_code == 401


def test_ages_never_reach_a_log_line(boss, caplog):
    caplog.set_level(logging.DEBUG)
    household = create(boss)
    patch(boss, household, "Padma Rao", birth_date="1987-03-21", how="phone")
    patch(boss, household, "Suresh Rao", stated_age=47)
    patch(boss, household, "Suresh Rao", stated_age=470)
    boss.get(f"/api/households/{household['id']}")
    lines = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "guest changed" in lines
    for secret in ("1987", "03-21", "stated_age", "birth", "Padma", "Suresh"):
        assert secret not in lines, secret
