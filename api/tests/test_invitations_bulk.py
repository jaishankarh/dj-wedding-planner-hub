"""A Ceremony's Invited screen and bulk invite (Spec 3.3, #173): counts and the invited Households
within reach, a preview that names what will change, and an all-or-nothing apply with one Household
history entry each. Through the HTTP API against a real PostgreSQL with the seed wedding."""

import logging

import pytest
import sqlalchemy as sa

from conftest import _sa_url
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import invitations as resolver
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, household_proposers, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]
BIG = CAST.households[1]  # five Guests, invited to the Reception, not the Haldi
THIRD = CAST.households[2]
BIG_HOUSEHOLD = f"{BIG.family_name} family, {BIG.city}"  # the Household name the Households screen shows
THIRD_HOUSEHOLD = f"{THIRD.family_name} family, {THIRD.city}"
PROPOSERS = household_proposers(CAST)
HALDI = str(ceremony_id("haldi"))
RECEPTION = str(ceremony_id("reception"))
MUHURTHAM = str(ceremony_id("muhurtham"))
NOT_FOUND = {"error": "not_found"}
OVERRIDDEN = {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}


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
def admin(who):
    return who("admin-1")


def invited(person, ceremony, **params):
    response = person.get(f"/api/ceremonies/{ceremony}/invited", params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()


def preview(person, ceremony, **body):
    response = person.post(f"/api/ceremonies/{ceremony}/invited/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def apply(person, ceremony, token):
    return person.post(f"/api/ceremonies/{ceremony}/invited/apply", json={"preview_token": token})


def test_the_invited_screen_counts_agree_with_the_resolver_for_the_seed(admin, dev_db):
    shown = invited(admin, MUHURTHAM)

    engine = sa.create_engine(_sa_url(dev_db))
    with engine.connect() as conn:
        sql, params = resolver.invited_guests(ceremony_id("muhurtham"))
        guests = conn.execute(sa.text(f"SELECT x.guest_id, g.side FROM ({sql}) x JOIN guests g ON g.id = x.guest_id"), params).all()
        sql, params = resolver.invited_households(ceremony_id("muhurtham"))
        households = conn.execute(sa.text(sql), params).all()
    engine.dispose()
    counts = shown["counts"]
    assert counts["households"] == len(households) == shown["total"]
    assert counts["guests"] == len(guests)
    assert counts["by_side"] == {"bride": sum(g.side == "bride" for g in guests), "groom": sum(g.side == "groom" for g in guests)}
    assert counts["excluded"] == 1 and counts["individual"] == 1  # the seed's Exclusion and Individual Invitation
    row = next(h for h in shown["households"] if h["id"] == str(KNOWN.id))
    assert row["guests_invited"] == len(KNOWN.guests)


def test_an_unknown_ceremony_is_not_found(admin):
    response = admin.get("/api/ceremonies/7b0f3a8e-1111-4c4c-9a9a-000000000000/invited")

    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_a_bulk_invite_previews_then_applies_exactly_that_with_one_history_entry_each(admin):
    seen = preview(admin, HALDI, action="invite", side="bride")

    brides = [h for h in CAST.households if h.side == "bride"]
    assert seen["households"] == len(brides) and seen["skipped"] == []
    assert seen["guests"] > 0
    done = apply(admin, HALDI, seen["preview_token"])
    assert done.status_code == 200, done.text
    assert done.json()["applied"] == seen["households"]
    assert invited(admin, HALDI)["counts"]["households"] == seen["households"]
    entries = admin.get(f"/api/households/{brides[0].id}/history").json()["entries"]
    assert entries[0]["action"] == "invitation_added"
    assert entries[0]["changes"]["invited_how"]["new"] == "bulk"
    assert sum(e["action"] == "invitation_added" and e["changes"]["ceremony"]["new"] == "Haldi" for e in entries) == 1


def test_already_invited_households_are_skipped_and_listed(admin):
    seen = preview(admin, MUHURTHAM, action="invite", household_ids=[str(CAST.households[0].id), str(CAST.households[1].id)])

    assert seen["households"] == 1  # the second isn't invited to the Muhurtham
    assert seen["skipped"] == [{"id": str(KNOWN.id), "name": "Testwani family, Bengaluru", "reason": "already_invited"}]


def test_a_bulk_uninvite_ends_exclusions_like_a_single_one(admin):
    excluded = CAST.households[6]  # the seed's Exclusion from the Muhurtham
    seen = preview(admin, MUHURTHAM, action="end", household_ids=[str(excluded.id)])
    assert seen["households"] == 1

    assert apply(admin, MUHURTHAM, seen["preview_token"]).status_code == 200

    entry = admin.get(f"/api/households/{excluded.id}/history").json()["entries"][0]
    assert entry["action"] == "invitation_ended" and entry["changes"]["exclusions_ended"]["new"] == 1
    admin.post(f"/api/households/{excluded.id}/invitations", json={"ceremony_id": MUHURTHAM})
    shown = admin.get(f"/api/households/{excluded.id}/invitations").json()
    assert not any(g["excluded"] for c in shown["ceremonies"] for g in c["guests"])


def test_a_stale_preview_is_refused_and_nothing_changes(admin):
    seen = preview(admin, HALDI, action="invite", side="groom")
    groom = next(h for h in CAST.households if h.side == "groom")
    assert admin.post(f"/api/households/{groom.id}/invitations", json={"ceremony_id": HALDI}).status_code == 201

    response = apply(admin, HALDI, seen["preview_token"])

    assert (response.status_code, response.json()) == (409, {"error": "preview_stale"})
    assert invited(admin, HALDI)["counts"]["households"] == 1  # only the one invited by hand


def test_a_preview_applies_once_and_only_for_whoever_made_it(who):
    seen = preview(who("admin-1"), HALDI, action="invite", household_ids=[str(KNOWN.id)])

    other = apply(who("admin-2"), HALDI, seen["preview_token"])
    assert (other.status_code, other.json()) == (404, NOT_FOUND)
    assert apply(who("admin-1"), HALDI, seen["preview_token"]).status_code == 200
    again = apply(who("admin-1"), HALDI, seen["preview_token"])
    assert (again.status_code, again.json()) == (409, {"error": "preview_stale"})


def test_a_bad_preview_is_refused_per_field(admin):
    response = admin.post(f"/api/ceremonies/{HALDI}/invited/preview", json={"action": "shout", "side": "middle", "household_ids": "x"})

    assert response.status_code == 422
    assert response.json()["fields"] == {"action": "invalid_action", "side": "invalid_side", "household_ids": "invalid_household_ids"}


def test_bulk_never_counts_lists_or_touches_a_household_outside_reach(who):
    boss = who("super-admin")
    assert boss.post(f"/api/access/people/{staff_id('inviter-2')}/grants", json={"permission": "manage_invitations"}).status_code in (200, 201)
    inviter = who("inviter-2")
    circle = [h for h in CAST.households if PROPOSERS[h.key] == "inviter-2"]

    shown = invited(inviter, RECEPTION)
    seen = preview(inviter, HALDI, action="invite", household_ids=[str(KNOWN.id), str(circle[0].id)])
    everyone = preview(inviter, HALDI, action="invite")

    assert {h["id"] for h in shown["households"]} == {str(h.id) for h in circle}
    assert shown["counts"]["households"] == len(circle)
    assert seen["households"] == 1 and str(KNOWN.id) not in str(seen)
    assert everyone["households"] == len(circle)
    assert apply(inviter, HALDI, everyone["preview_token"]).status_code == 200
    assert invited(who("admin-1"), HALDI)["counts"]["households"] == len(circle)


def test_an_inviter_without_manage_invitations_gets_the_fixed_forbidden(who):
    response = who("inviter-1").get(f"/api/ceremonies/{RECEPTION}/invited")

    assert (response.status_code, response.json()) == (403, FORBIDDEN)


def test_the_household_list_finds_households_invited_to_no_ceremony(admin):
    made = admin.post("/api/households", json={"name": "Nowhere family", "default_side": "bride", "guests": [{"name": "Lone One"}]}).json()

    found = admin.get("/api/households", params={"not_invited": "true", "limit": 200}).json()
    assert [h["id"] for h in found["households"]] == [made["id"]]
    preview_nowhere = preview(admin, HALDI, action="invite", not_invited_anywhere=True)
    assert preview_nowhere["households"] == 1
    assert admin.get("/api/households", params={"not_invited": "maybe"}).status_code == 422


def test_no_guest_name_reaches_a_log_line_through_the_bulk_routes(who, caplog):
    caplog.set_level(logging.DEBUG)
    boss, admin = who("super-admin"), who("admin-1")
    invited(admin, MUHURTHAM)
    seen = preview(admin, HALDI, action="invite", household_ids=[str(KNOWN.id)])
    apply(admin, HALDI, seen["preview_token"])
    apply(admin, HALDI, seen["preview_token"])
    # the Invited screen again, then the Default Invitation on (with invite_existing) and off
    invited(admin, HALDI)
    on = admin.put(f"/api/ceremonies/{RECEPTION}/default-invitation", json={"on": True, "invite_existing": True})
    assert on.status_code == 200, on.text
    off = admin.put(f"/api/ceremonies/{RECEPTION}/default-invitation", json={"on": False})
    assert off.status_code == 200, off.text
    # the Super Admin overrides BIG's Haldi Invitation: an Admin's write is 409 overridden, a bulk apply skips it
    made = boss.post("/api/overrides", json={"kind": "household_invitation", "target": f"{BIG.id}:{HALDI}", "value": {"invited": False}, "reason": "the families agreed"})
    assert made.status_code == 201, made.text
    refused = admin.post(f"/api/households/{BIG.id}/invitations/{HALDI}/end", json={})
    assert (refused.status_code, refused.json()) == (409, OVERRIDDEN)
    seen_overridden = preview(admin, HALDI, action="invite", household_ids=[str(BIG.id), str(THIRD.id)])
    assert seen_overridden["households"] == 1
    assert [s["reason"] for s in seen_overridden["skipped"]] == ["overridden"]
    assert apply(admin, HALDI, seen_overridden["preview_token"]).status_code == 200

    text = "\n".join([*(r.getMessage() for r in caplog.records), *(repr(vars(r)) for r in caplog.records)])
    assert "bulk invitations" in text and "default invitation set" in text and "override refused" in text
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["email"], "Testwani", "Haldi", "Reception", "Muhurtham", BIG_HOUSEHOLD, THIRD_HOUSEHOLD):
        assert secret not in text
