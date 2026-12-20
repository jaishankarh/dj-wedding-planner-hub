"""Guest details and removal (Spec 2.1, #138): Diet, Food Needs, Access Needs, Staff Note, who last
entered them and how, and removing a Guest or a Household added by mistake. Through the HTTP API
against a real PostgreSQL with the seed wedding; nothing here reads or writes the tables directly."""

import logging

import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_contacts

KNOWN_HOUSEHOLD = build_cast("standard").households[0]
OTHER_HOUSEHOLD = build_cast("standard").households[1]
KNOWN_GUEST_ID = str(next(g.id for g in KNOWN_HOUSEHOLD.guests if g.key == KNOWN_SEED_GUEST["key"]))
OTHER_GUEST_ID = str(OTHER_HOUSEHOLD.guests[0].id)
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def create(person, name="Rao family, Mysuru", guests=({"name": "Suresh Rao"}, {"name": "Padma Rao"})):
    response = person.post("/api/households", json={"name": name, "default_side": "bride", "guests": list(guests)})
    assert response.status_code == 201, response.text
    return response.json()


def guest(household, name):
    return next(g for g in household["guests"] if g["name"] == name)


def read(person, household_id):
    response = person.get(f"/api/households/{household_id}")
    assert response.status_code == 200
    return response.json()


def history(person, household_id):
    response = person.get(f"/api/households/{household_id}/history")
    assert response.status_code == 200
    return response.json()["entries"]


def listed(person, **params):
    return [h["name"] for h in person.get("/api/households", params={"limit": 200, **params}).json()["households"]]


# --- details ---------------------------------------------------------------------------------------


def test_a_new_guests_diet_is_not_answered_and_their_needs_and_note_are_empty(admin):
    suresh = guest(create(admin), "Suresh Rao")

    assert (suresh["diet"], suresh["food_needs"], suresh["access_needs"], suresh["staff_note"]) == (None, [], [], None)
    assert suresh["origin"] == "staff"


def test_an_admin_sets_diet_food_and_access_needs_and_a_staff_note(admin):
    rao = create(admin)
    padma = guest(rao, "Padma Rao")

    changed = admin.patch(
        f"/api/households/{rao['id']}/guests/{padma['id']}",
        json={
            "diet": "jain", "food_needs": ["vegan", "no_sugar"], "access_needs": ["wheelchair", "walking_help"],
            "staff_note": "  Travels with a helper  ", "how": "phone",
        },
    )

    assert changed.status_code == 200, changed.text
    padma = guest(read(admin, rao["id"]), "Padma Rao")
    assert padma["diet"] == "jain"
    assert padma["food_needs"] == ["no_sugar", "vegan"]  # always in the fixed order
    assert padma["access_needs"] == ["wheelchair", "walking_help"]
    assert padma["staff_note"] == "Travels with a helper"


def test_diet_can_be_set_back_to_not_answered_which_is_never_veg(admin):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")
    path = f"/api/households/{rao['id']}/guests/{suresh['id']}"

    assert admin.patch(path, json={"diet": "veg"}).status_code == 200
    assert guest(read(admin, rao["id"]), "Suresh Rao")["diet"] == "veg"
    assert admin.patch(path, json={"diet": None, "food_needs": [], "staff_note": ""}).status_code == 200

    suresh = guest(read(admin, rao["id"]), "Suresh Rao")
    assert (suresh["diet"], suresh["food_needs"], suresh["staff_note"]) == (None, [], None)
    assert history(admin, rao["id"])[0]["changes"] == {"diet": {"old": "veg", "new": None}}


def test_details_can_be_given_when_the_guest_is_added(admin):
    rao = create(admin)

    added = admin.post(
        f"/api/households/{rao['id']}/guests",
        json={"name": "Anil Rao", "diet": "non_veg", "food_needs": ["low_salt"], "access_needs": ["no_stairs"],
              "staff_note": "Prefers lower berth", "how": "in_person"},
    )

    assert added.status_code == 201, added.text
    anil = guest(added.json(), "Anil Rao")
    assert (anil["diet"], anil["food_needs"], anil["access_needs"], anil["staff_note"]) == (
        "non_veg", ["low_salt"], ["no_stairs"], "Prefers lower berth",
    )
    entry = history(admin, rao["id"])[0]
    assert (entry["action"], entry["how"]) == ("guest_added", "in_person")
    assert entry["changes"]["staff_note"] == {"old": None, "new": "Prefers lower berth"}
    assert entry["changes"]["food_needs"] == {"old": None, "new": ["low_salt"]}


def test_bad_details_are_refused_per_field_without_echoing_and_nothing_changes(admin):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")

    bad = admin.patch(
        f"/api/households/{rao['id']}/guests/{suresh['id']}",
        json={"diet": "Pescatarian Secret", "food_needs": ["satvik", "keto-secret"], "access_needs": "wheelchair",
              "staff_note": "n" * 201},
    )

    assert bad.status_code == 422
    assert bad.json()["fields"] == {
        "diet": "invalid_diet", "food_needs": "invalid_food_needs", "access_needs": "invalid_access_needs",
        "staff_note": "too_long",
    }
    assert "Secret" not in bad.text and "keto" not in bad.text
    assert read(admin, rao["id"]) == rao
    assert admin.patch(
        f"/api/households/{rao['id']}/guests/{suresh['id']}", json={"staff_note": "n" * 200}
    ).status_code == 200  # 200 is allowed


def test_each_guest_shows_who_last_entered_their_details_when_and_how(admin, make_client, clock):
    rao = create(admin)
    padma = guest(rao, "Padma Rao")
    assert padma["details_entered"]["by"]["name"] == "Arvind Seedwell"
    assert padma["details_entered"]["how"] == "app"

    boss = make_client()
    sign_in_as(boss, "super-admin")
    clock.advance(minutes=5)
    boss.patch(f"/api/households/{rao['id']}/guests/{padma['id']}", json={"diet": "veg", "how": "family_list"})

    padma_now = guest(read(admin, rao["id"]), "Padma Rao")
    entered = padma_now["details_entered"]
    assert (entered["by"]["name"], entered["how"]) == ("Meera Seedwell", "family_list")
    assert entered["at"] > padma["details_entered"]["at"]
    newest = history(admin, rao["id"])[0]
    assert (newest["action"], newest["how"], newest["actor"]["name"]) == ("guest_changed", "family_list", "Meera Seedwell")
    assert guest(read(admin, rao["id"]), "Suresh Rao")["details_entered"]["by"]["name"] == "Arvind Seedwell"


def test_a_change_that_changes_nothing_leaves_provenance_and_history_alone(admin, clock):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")
    clock.advance(minutes=5)

    admin.patch(f"/api/households/{rao['id']}/guests/{suresh['id']}", json={"diet": None, "how": "phone"})

    assert guest(read(admin, rao["id"]), "Suresh Rao")["details_entered"] == suresh["details_entered"]
    assert len(history(admin, rao["id"])) == 3


def test_seeded_guests_were_entered_from_the_familys_list(admin):
    known = guest(read(admin, KNOWN_HOUSEHOLD.id), KNOWN_SEED_GUEST["name"])

    assert known["details_entered"]["how"] == "family_list"


# --- removing a Guest -------------------------------------------------------------------------------


def remove_guest(person, household_id, guest_id, expect=200, **body):
    response = person.post(f"/api/households/{household_id}/guests/{guest_id}/remove", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def test_a_removed_guest_disappears_from_the_household_its_counts_and_searches(admin):
    rao = create(admin, guests=({"name": "Suresh Rao"}, {"name": "Mistaken Uniqueguest"}))
    mistaken = guest(rao, "Mistaken Uniqueguest")

    after = remove_guest(admin, rao["id"], mistaken["id"], how="phone")

    assert [g["name"] for g in after["guests"]] == ["Suresh Rao"]
    assert listed(admin, q="Uniqueguest") == []
    row = admin.get("/api/households", params={"q": "Rao family, Mysuru"}).json()["households"][0]
    assert row["guest_count"] == 1
    entry = history(admin, rao["id"])[0]
    assert (entry["action"], entry["how"], entry["guest_id"]) == ("guest_removed", "phone", mistaken["id"])
    assert entry["changes"] == {"removed": {"old": False, "new": True}}
    assert len(history(admin, rao["id"])) == 4  # the Household, two Guests, the removal: nothing lost


def test_a_removed_guests_id_is_not_found_for_writes(admin):
    rao = create(admin)
    padma = guest(rao, "Padma Rao")
    remove_guest(admin, rao["id"], padma["id"])

    again = admin.post(f"/api/households/{rao['id']}/guests/{padma['id']}/remove", json={})
    edit = admin.patch(f"/api/households/{rao['id']}/guests/{padma['id']}", json={"diet": "veg"})
    owner = admin.post(f"/api/households/{rao['id']}/contacts", json={"kind": "phone", "value": "9845012399", "owner_guest_id": padma["id"]})

    assert (again.status_code, again.json()) == (404, {"error": "not_found"})
    assert (edit.status_code, edit.json()) == (404, {"error": "not_found"})
    assert (owner.status_code, owner.json()["fields"]) == (422, {"owner_guest_id": "invalid_owner"})
    assert len(history(admin, rao["id"])) == 4


def test_contacts_a_removed_guest_owned_become_the_households(admin):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")
    added = admin.post(f"/api/households/{rao['id']}/contacts", json={"kind": "phone", "value": "9845012388", "owner_guest_id": suresh["id"]})
    contact_id = added.json()["contact"]["id"]

    after = remove_guest(admin, rao["id"], suresh["id"], how="in_person")

    assert [(c["id"], c["owner_guest_id"]) for c in after["contacts"]] == [(contact_id, None)]
    owner_change, removal = history(admin, rao["id"])[:2]
    assert (owner_change["action"], owner_change["contact_id"], owner_change["how"]) == ("contact_changed", contact_id, "in_person")
    assert owner_change["changes"] == {"owner_guest_id": {"old": suresh["id"], "new": None}}
    assert removal["action"] == "guest_removed"


def test_a_removed_households_guests_cant_be_removed_or_changed(admin):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")
    assert admin.post(f"/api/households/{rao['id']}/remove", json={}).status_code == 200

    gone = admin.post(f"/api/households/{rao['id']}/guests/{suresh['id']}/remove", json={})

    assert (gone.status_code, gone.json()) == (404, {"error": "not_found"})
    assert "Rao family, Mysuru" not in listed(admin, q="Suresh Rao")
    assert history(admin, rao["id"])[0]["action"] == "household_removed"  # history stays readable


def test_removing_with_a_bad_how_is_refused_and_nothing_changes(admin):
    rao = create(admin)
    suresh = guest(rao, "Suresh Rao")

    bad = admin.post(f"/api/households/{rao['id']}/guests/{suresh['id']}/remove", json={"how": "telepathy"})

    assert (bad.status_code, bad.json()["fields"]) == (422, {"how": "invalid_how"})
    assert read(admin, rao["id"]) == rao


# --- who may: cross-Household and cross-person ------------------------------------------------------


def test_another_households_guest_cant_be_removed_through_this_households_path(admin):
    before_other = read(admin, OTHER_HOUSEHOLD.id)
    before_known = read(admin, KNOWN_HOUSEHOLD.id)
    before_history = history(admin, OTHER_HOUSEHOLD.id)

    through_known = admin.post(f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{OTHER_GUEST_ID}/remove", json={})
    detail_edit = admin.patch(f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{OTHER_GUEST_ID}", json={"staff_note": "x"})

    assert (through_known.status_code, through_known.json()) == (404, {"error": "not_found"})
    assert (detail_edit.status_code, detail_edit.json()) == (404, {"error": "not_found"})
    assert read(admin, OTHER_HOUSEHOLD.id) == before_other
    assert read(admin, KNOWN_HOUSEHOLD.id) == before_known
    assert history(admin, OTHER_HOUSEHOLD.id) == before_history


def test_inviters_coordinators_and_signed_out_callers_cant_set_details_or_remove_a_guest(client, make_client):
    path = f"/api/households/{KNOWN_HOUSEHOLD.id}/guests/{KNOWN_GUEST_ID}"
    calls = (("PATCH", path, {"staff_note": "Sneaky", "diet": "veg"}), ("POST", f"{path}/remove", {}))
    for key in ("inviter-1", "coordinator-1"):
        person = make_client()
        sign_in_as(person, key)
        for method, url, body in calls:
            response = person.request(method, url, json=body)
            assert (response.status_code, response.json()) == (403, FORBIDDEN), (key, url)
    for method, url, body in calls:
        response = client.request(method, url, json=body)
        assert (response.status_code, response.content) == (401, b""), url
    admin = make_client()
    sign_in_as(admin, "admin-1")
    known = guest(read(admin, KNOWN_HOUSEHOLD.id), KNOWN_SEED_GUEST["name"])
    assert known["staff_note"] != "Sneaky"
    assert known["details_entered"]["how"] == "family_list"


# --- logs (ADR-021) -------------------------------------------------------------------------------


def test_a_staff_note_and_the_known_seed_guests_details_never_reach_a_log_line(admin, caplog):
    caplog.set_level(logging.DEBUG)
    known = KNOWN_HOUSEHOLD.id
    note = "Lognote helper arrives by the Shatabdi"
    path = f"/api/households/{known}/guests/{KNOWN_GUEST_ID}"
    admin.patch(path, json={"staff_note": note, "diet": "jain", "food_needs": ["satvik"], "access_needs": ["wheelchair"], "how": "phone"})
    admin.patch(path, json={"staff_note": note + "x" * 200})  # too long: refused
    admin.patch(path, json={"diet": KNOWN_SEED_GUEST["name"]})  # invalid: refused
    admin.post(f"/api/households/{known}/guests", json={"name": "Lognot Second", "staff_note": note, "diet": "veg"})
    admin.get(f"/api/households/{known}")
    admin.get(f"/api/households/{known}/history")
    phone_id = next(str(c.id) for c in household_contacts(build_cast("standard"))[KNOWN_HOUSEHOLD.key] if c.kind == "phone")
    admin.post(f"{path}/remove", json={"how": "in_person"})
    admin.post(f"{path}/remove", json={})  # already removed: not found
    admin.post(f"/api/households/{known}/contacts/{phone_id}/remove", json={})
    admin.post(f"/api/households/{known}/remove", json={})

    lines = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "guest changed" in lines and "guest removed" in lines and "household removed" in lines  # the routes did log
    for secret in (note, "Lognote", "Shatabdi", "Lognot", "jain", "satvik", "wheelchair",
                   *(KNOWN_SEED_GUEST[k] for k in ("name", "email", "phone", "address"))):
        assert secret not in lines, secret
