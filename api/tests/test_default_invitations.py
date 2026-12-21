"""Default Invitations (Spec 3.3, #174): a Ceremony every Household accepted from then on is invited
to, inside Spec 2.2's one Acceptance operation (single and Acceptance Queue are the same route, and
Spec 2.3's Bulk Import creates its Households through `Households.create_on`, which calls
`invitations.apply_default_invitations` in the same transaction). Turning it off ends nothing; "invite
existing" is a bulk preview then apply."""

import pytest
from staff_harness import (  # noqa: F401 (fixtures)
    client,
    clock,
    dev_db,
    make_client,
    sign_in_as,
)
from test_import_csv import households as import_households
from test_import_csv import upload as import_upload
from wedding_api.households import Invalid
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast, staff_id

CAST = build_cast("standard")
PARTY = str(ceremony_id("beach-party"))  # nobody invited in the seed


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def turn(person, on, invite_existing=False, ceremony=PARTY):
    response = person.put(f"/api/ceremonies/{ceremony}/default-invitation", json={"on": on, "invite_existing": invite_existing})
    assert response.status_code == 200, response.text
    return response.json()


def proposed_id(person):
    found = person.get("/api/acceptance-queue").json()
    return next(h["id"] for h in found["queue"] if h["name"].startswith("Iyer family"))


def invited_to_party(person, household_id):
    shown = person.get(f"/api/households/{household_id}/invitations").json()
    return next(c for c in shown["ceremonies"] if c["ceremony"]["id"] == PARTY)


def test_accepting_a_household_invites_it_to_every_default_invitation_ceremony(who):
    admin = who("admin-1")
    turned = turn(admin, True)
    assert turned["default_invitation"]["on"] is True and turned["preview"] is None
    household = proposed_id(admin)

    accepted = admin.post(f"/api/acceptance-queue/{household}/accept", json={"proposer_id": str(staff_id("inviter-1"))})

    assert accepted.status_code == 200, accepted.text
    party = invited_to_party(admin, household)
    assert party["invited"] is True and party["invitation"]["how"] == "default_invitation"
    entry = next(e for e in admin.get(f"/api/households/{household}/history").json()["entries"] if e["action"] == "invitation_added")
    assert entry["changes"]["invited_how"]["new"] == "default_invitation"


def test_a_household_an_admin_adds_directly_is_accepted_with_its_default_invitations(who):
    admin = who("admin-1")
    turn(admin, True)

    made = admin.post("/api/households", json={"name": "Direct family", "default_side": "bride", "guests": [{"name": "Direct One"}]}).json()

    assert invited_to_party(admin, made["id"])["invited"] is True


def test_if_applying_default_invitations_fails_the_acceptance_fails(who, monkeypatch):
    from wedding_api import invitations

    admin = who("admin-1")
    turn(admin, True)
    household = proposed_id(admin)

    def broken(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(invitations, "apply_default_invitations", broken)
    failed = admin.post(f"/api/acceptance-queue/{household}/accept", json={"proposer_id": str(staff_id("inviter-1"))})

    assert failed.status_code == 500

    assert household in {h["id"] for h in admin.get("/api/acceptance-queue").json()["queue"]}  # still Proposed


def test_turning_it_off_ends_no_invitation_and_new_acceptances_get_none(who):
    admin = who("admin-1")
    turn(admin, True)
    made = admin.post("/api/households", json={"name": "Early family", "default_side": "bride", "guests": [{"name": "Early One"}]}).json()

    off = turn(admin, False)

    assert off["default_invitation"]["on"] is False
    assert invited_to_party(admin, made["id"])["invited"] is True
    later = admin.post("/api/households", json={"name": "Late family", "default_side": "bride", "guests": [{"name": "Late One"}]}).json()
    assert invited_to_party(admin, later["id"])["invited"] is False


def test_invite_existing_previews_then_applies_within_reach(who):
    admin = who("admin-1")

    turned = turn(admin, True, invite_existing=True)

    preview = turned["preview"]
    assert preview["households"] == len(CAST.households) and preview["skipped"] == []
    applied = admin.post(f"/api/ceremonies/{PARTY}/invited/apply", json={"preview_token": preview["preview_token"]})
    assert applied.status_code == 200 and applied.json()["applied"] == len(CAST.households)
    shown = admin.get(f"/api/ceremonies/{PARTY}/invited").json()
    assert shown["counts"]["households"] == len(CAST.households)
    assert shown["default_invitation"]["on"] is True


def test_bad_bodies_and_unknown_ceremonies_are_refused(who):
    admin = who("admin-1")

    bad = admin.put(f"/api/ceremonies/{PARTY}/default-invitation", json={"on": "yes", "invite_existing": 1})
    missing = admin.put("/api/ceremonies/7b0f3a8e-1111-4c4c-9a9a-000000000000/default-invitation", json={"on": True})
    inviter = who("inviter-1").put(f"/api/ceremonies/{PARTY}/default-invitation", json={"on": True})

    assert bad.status_code == 422 and bad.json()["fields"] == {"on": "invalid_on", "invite_existing": "invalid_invite_existing"}
    assert missing.status_code == 404
    assert inviter.status_code == 403


def test_bulk_import_invites_a_new_household_to_every_default_invitation_ceremony(who):
    admin = who("admin-1")
    turn(admin, True)
    batch = import_upload(admin).json()["id"]

    applied = admin.post(f"/api/imports/{batch}/apply")

    assert applied.status_code == 200, applied.text
    assert applied.json()["households_created"] == 2
    household = import_households(admin, "Rao family")[0]["id"]
    party = invited_to_party(admin, household)
    assert party["invited"] is True and party["invitation"]["how"] == "default_invitation"
    entry = next(e for e in admin.get(f"/api/households/{household}/history").json()["entries"] if e["action"] == "invitation_added")
    assert entry["changes"]["invited_how"]["new"] == "default_invitation"


def test_if_applying_default_invitations_fails_the_bulk_import_rolls_the_whole_batch_back(who, monkeypatch):
    from wedding_api import invitations

    admin = who("admin-1")
    turn(admin, True)
    batch = import_upload(admin).json()["id"]
    real, calls = invitations.apply_default_invitations, []

    def second_one_fails(conn, household_id, actor_id, now, made="default_invitation"):
        calls.append(household_id)
        if len(calls) == 2:
            raise Invalid({"name": "required"})  # a refusal, as Spec 2.3 treats one: the whole batch fails
        return real(conn, household_id, actor_id, now, made)

    monkeypatch.setattr(invitations, "apply_default_invitations", second_one_fails)
    before = admin.get("/api/households", params={"limit": 200}).json()["total"]

    applied = admin.post(f"/api/imports/{batch}/apply")

    assert len(calls) == 2  # the first Household was written and invited inside the transaction, then the second refused
    assert applied.status_code == 409
    assert applied.json() == {"error": "apply_failed"}
    assert admin.get("/api/households", params={"limit": 200}).json()["total"] == before
    assert import_households(admin, "Rao family") == [] and import_households(admin, "Iyer") == []
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "previewed"
