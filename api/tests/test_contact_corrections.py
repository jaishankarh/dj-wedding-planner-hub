"""Contact correction through the Circle and its record (Spec 2.2, #130).

An Inviter fixes, adds and removes Contacts of Households in their Circle under Spec 2.1's Contact
rules; every correction is stored (who, Contact, old and new value, when), read by Admins and the
Super Admin on the Household, and never written to a log line.
"""

import json

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]  # accepted under inviter-1
OTHER = next(h for h in CAST.households if household_proposers(CAST)[h.key] == "inviter-2")
NEW_PHONE = "98450 77123"
NEW_PHONE_E164 = "+919845077123"


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def phone(view):
    return next(c for c in view["contacts"] if c["kind"] == "phone")


def record(c, household=KNOWN):
    r = c.get(f"/api/households/{household.id}/contact-corrections")
    assert r.status_code == 200, r.text
    return r.json()["corrections"]


def test_an_inviter_fixes_a_contact_in_their_circle_and_the_old_and_new_value_are_stored(who):
    inviter = who("inviter-1")
    before = phone(inviter.get(f"/api/circle/{KNOWN.id}").json())

    fixed = inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{before['id']}", json={"value": NEW_PHONE})

    assert fixed.status_code == 200, fixed.text
    assert phone(fixed.json())["value"] == NEW_PHONE_E164
    (entry,) = record(who("admin-1"))
    assert entry["action"] == "fixed" and entry["kind"] == "phone"
    assert entry["old"] == {"value": before["value"]} and entry["new"] == {"value": NEW_PHONE_E164}
    assert entry["by"] == {"id": str(staff_id("inviter-1")), "name": "Nikhil Fakename"}
    assert entry["at"] and entry["contact_id"] == phone(fixed.json())["id"]
    # the Household's own history shows it too (Spec 2.1)
    assert who("super-admin").get(f"/api/households/{KNOWN.id}/history").status_code == 200


def test_the_super_admin_reads_the_record_too_and_it_is_newest_first(who):
    inviter = who("inviter-1")
    first = phone(inviter.get(f"/api/circle/{KNOWN.id}").json())
    inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{first['id']}", json={"value": NEW_PHONE})
    added = inviter.post(f"/api/circle/{KNOWN.id}/contacts", json={"kind": "email", "value": "Fixed@Seed.Invalid"})
    assert added.status_code == 201, added.text
    assert added.json()["contact"]["value"] == "fixed@seed.invalid"

    entries = record(who("super-admin"))

    assert [e["action"] for e in entries] == ["added", "fixed"]
    assert entries[0]["old"] is None and entries[0]["new"] == {"value": "fixed@seed.invalid"}


def test_remove_is_recorded_and_unlinks_it_from_this_household_only(who):
    inviter = who("inviter-1")
    view = inviter.get(f"/api/circle/{KNOWN.id}").json()
    email = inviter.post(f"/api/circle/{KNOWN.id}/contacts", json={"kind": "email", "value": "gone@seed.invalid"}).json()["contact"]

    removed = inviter.post(f"/api/circle/{KNOWN.id}/contacts/{email['id']}/remove", json={})

    assert removed.status_code == 200, removed.text
    assert email["id"] not in [c["id"] for c in removed.json()["contacts"]]
    assert len(removed.json()["contacts"]) == len(view["contacts"])
    entry = record(who("admin-1"))[0]
    assert (entry["action"], entry["old"], entry["new"]) == ("removed", {"value": "gone@seed.invalid"}, None)


def test_a_change_of_apps_alone_is_recorded_as_changed(who):
    inviter = who("inviter-1")
    p = phone(inviter.get(f"/api/circle/{KNOWN.id}").json())

    r = inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"apps": ["signal"]})

    assert r.status_code == 200 and phone(r.json())["apps"] == ["signal"]
    entry = record(who("admin-1"))[0]
    assert entry["action"] == "changed" and entry["new"] == {"apps": ["signal"]}


def test_spec_2_1s_contact_rules_apply_unchanged(who):
    inviter = who("inviter-1")
    p = phone(inviter.get(f"/api/circle/{KNOWN.id}").json())

    bad = inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"value": "12"})
    assert (bad.status_code, bad.json()["error"]) == (422, "invalid_request") and "value" in bad.json()["fields"]
    again = inviter.post(f"/api/circle/{KNOWN.id}/contacts", json={"kind": "phone", "value": p["value"]})
    assert (again.status_code, again.json()["error"]) == (409, "already_linked")
    assert inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={}).status_code == 422
    assert record(who("admin-1")) == []  # nothing refused was recorded


def test_a_shared_contact_is_corrected_for_this_household_only(who):
    admin = who("super-admin")
    p = phone(who("inviter-1").get(f"/api/circle/{KNOWN.id}").json())
    # give another Household (inviter-2's) the same phone: it becomes a shared Contact (Spec 2.1)
    assert admin.post(f"/api/households/{OTHER.id}/contacts", json={"kind": "phone", "value": p["value"]}).status_code == 201

    fixed = who("inviter-1").patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"value": NEW_PHONE})

    assert fixed.status_code == 200
    other_phones = [c["value"] for c in who("inviter-2").get(f"/api/circle/{OTHER.id}").json()["contacts"] if c["kind"] == "phone"]
    assert p["value"] in other_phones and NEW_PHONE_E164 not in other_phones


def test_a_contact_of_another_household_cannot_be_reached_through_this_one(who):
    mine = phone(who("inviter-1").get(f"/api/circle/{KNOWN.id}").json())
    theirs = phone(who("inviter-2").get(f"/api/circle/{OTHER.id}").json())

    r = who("inviter-1").patch(f"/api/circle/{KNOWN.id}/contacts/{theirs['id']}", json={"value": NEW_PHONE})

    assert r.status_code == 404
    assert phone(who("inviter-2").get(f"/api/circle/{OTHER.id}").json())["value"] == theirs["value"] and mine["id"]


def test_the_record_is_read_by_manage_households_within_reach_only(who):
    p = phone(who("inviter-1").get(f"/api/circle/{KNOWN.id}").json())
    who("inviter-1").patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"value": NEW_PHONE})

    assert who("coordinator-1").get(f"/api/households/{KNOWN.id}/contact-corrections").status_code == 403
    assert who("inviter-1").get(f"/api/households/{KNOWN.id}/contact-corrections").status_code == 403  # no Manage Households
    who("super-admin").post(f"/api/access/people/{staff_id('inviter-2')}/grants", json={"permission": "manage_households"})
    outside = who("inviter-2").get(f"/api/households/{KNOWN.id}/contact-corrections")
    assert (outside.status_code, outside.json()) == (404, {"error": "not_found"}) and NEW_PHONE_E164 not in outside.text
    assert who("inviter-2").get(f"/api/households/{OTHER.id}/contact-corrections").json() == {"corrections": []}


def test_a_correction_and_the_known_seed_guest_never_reach_a_log_line(who):
    inviter = who("inviter-1")
    p = phone(inviter.get(f"/api/circle/{KNOWN.id}").json())

    with logs.capture() as lines:
        inviter.get("/api/circle")
        inviter.get(f"/api/circle/{KNOWN.id}")
        inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"value": NEW_PHONE})
        inviter.post(f"/api/circle/{KNOWN.id}/contacts", json={"kind": "email", "value": "secret-fix@seed.invalid"})
        inviter.patch(f"/api/circle/{KNOWN.id}/contacts/{p['id']}", json={"value": "12"})
        who("inviter-2").get(f"/api/circle/{KNOWN.id}")
        who("admin-1").get(f"/api/households/{KNOWN.id}/contact-corrections")

    text = json.dumps(lines)
    for secret in (
        NEW_PHONE, NEW_PHONE_E164, "98450 77", "9845077123", "secret-fix", p["value"], KNOWN_SEED_GUEST["name"],
        KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["phone"], KNOWN.family_name,
    ):
        assert secret not in text, secret
    corrected = [line for line in lines if line["event"] == "contact corrected"]
    assert [(line["outcome"], line["household"]) for line in corrected] == [("fixed", str(KNOWN.id)), ("added", str(KNOWN.id))]
    assert any(line["event"] == "household refused" for line in lines)
