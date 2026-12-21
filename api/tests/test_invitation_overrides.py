"""Super Admin Override on Invitations and Exclusions (Spec 3.3, #176): three kinds in Spec 1.2's
registry (its contract test in test_overrides.py runs over them by itself). Here: the value is set
through the Invitations module, an Admin's write to it is `409 overridden` with nothing written, the
read carries the marker, ending a Household Invitation never ends an overridden Exclusion, bulk
skips overridden Households, and lifting makes it editable again."""

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast

CAST = build_cast("standard")
KNOWN = CAST.households[0]
BIG = CAST.households[1]  # five Guests, invited to the Reception, not the Muhurtham or the Haldi
HALDI = str(ceremony_id("haldi"))
RECEPTION = str(ceremony_id("reception"))
OVERRIDDEN = {"error": "overridden", "message": "The Super Admin set this. Only they can change it."}


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def override(boss, kind, target, value):
    made = boss.post("/api/overrides", json={"kind": kind, "target": target, "value": value, "reason": "the families agreed"})
    assert made.status_code == 201, made.text
    return made.json()


def view(person, household_id):
    response = person.get(f"/api/households/{household_id}/invitations")
    assert response.status_code == 200, response.text
    return {c["ceremony"]["id"]: c for c in response.json()["ceremonies"]}


def history(person, household_id):
    return person.get(f"/api/households/{household_id}/history").json()["entries"]


def test_the_three_kinds_are_registered(who):
    kinds = {k["name"] for k in who("super-admin").get("/api/overrides/kinds").json()["kinds"]}

    assert {"household_invitation", "exclusion", "individual_invitation"} <= kinds


def test_overriding_a_household_invitation_sets_it_through_the_module_and_locks_it_for_admins(who):
    boss, admin = who("super-admin"), who("admin-1")

    override(boss, "household_invitation", f"{KNOWN.id}:{HALDI}", {"invited": True})

    shown = view(admin, KNOWN.id)[HALDI]
    assert shown["invited"] is True and shown["override"]["since"]
    assert "the families agreed" not in admin.get(f"/api/households/{KNOWN.id}/invitations").text
    assert history(admin, KNOWN.id)[0]["action"] == "invitation_added"
    before = len(history(admin, KNOWN.id))
    ended = admin.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={})
    assert (ended.status_code, ended.json()) == (409, OVERRIDDEN)
    assert len(history(admin, KNOWN.id)) == before
    assert boss.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={}).status_code == 200  # binds the Super Admin only where overriding


def test_lifting_makes_it_editable_again_and_the_override_history_keeps_the_earlier_value(who):
    boss, admin = who("super-admin"), who("admin-1")
    target = f"{KNOWN.id}:{RECEPTION}"
    override(boss, "household_invitation", target, {"invited": False})
    assert view(admin, KNOWN.id)[RECEPTION]["invited"] is False

    assert boss.post(f"/api/overrides/household_invitation/{target}/lift", json={}).status_code == 200

    assert view(admin, KNOWN.id)[RECEPTION]["override"] is None
    assert admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": RECEPTION}).status_code == 201
    events = boss.get("/api/overrides/history", params={"kind": "household_invitation"}).json()["events"]
    assert [e["event"] for e in events][:2] == ["lifted", "overridden"]
    assert events[1]["old"] == {"invited": True}


def test_an_overridden_exclusion_is_locked_and_ending_its_household_invitation_is_refused(who):
    boss, admin = who("super-admin"), who("admin-1")
    guest = BIG.guests[1].id
    override(boss, "exclusion", f"{guest}:{RECEPTION}", {"excluded": True})

    row = next(g for g in view(admin, BIG.id)[RECEPTION]["guests"] if g["id"] == str(guest))
    assert row["excluded"] is True and row["exclusion_override"]["since"]
    undo = admin.post(f"/api/households/{BIG.id}/invitations/{RECEPTION}/exclusions/{guest}/end", json={})
    assert (undo.status_code, undo.json()) == (409, OVERRIDDEN)
    ended = admin.post(f"/api/households/{BIG.id}/invitations/{RECEPTION}/end", json={})
    assert (ended.status_code, ended.json()) == (409, OVERRIDDEN)
    assert view(admin, BIG.id)[RECEPTION]["invited"] is True


def test_an_overridden_individual_invitation_is_locked(who):
    boss, admin = who("super-admin"), who("admin-1")
    guest = BIG.guests[0].id
    override(boss, "individual_invitation", f"{guest}:{HALDI}", {"invited": True})

    row = next(g for g in view(admin, BIG.id)[HALDI]["guests"] if g["id"] == str(guest))
    assert row["individually_invited"] is True and row["individual_override"]["since"]
    ended = admin.post(f"/api/households/{BIG.id}/guests/{guest}/individual-invitations/{HALDI}/end", json={})
    assert (ended.status_code, ended.json()) == (409, OVERRIDDEN)


def test_an_override_that_breaks_the_rules_is_refused_and_changes_nothing(who):
    boss = who("super-admin")

    made = boss.post("/api/overrides", json={"kind": "exclusion", "target": f"{BIG.guests[0].id}:{HALDI}", "value": {"excluded": True}})
    bad_target = boss.post("/api/overrides", json={"kind": "exclusion", "target": "nonsense", "value": {"excluded": True}})
    bad_value = boss.post("/api/overrides", json={"kind": "household_invitation", "target": f"{KNOWN.id}:{HALDI}", "value": {"invited": "yes"}})

    assert (made.status_code, made.json()["error"]) == (409, "not_invited")  # no Household Invitation to the Haldi
    assert bad_target.status_code == 404
    assert bad_value.status_code == 422
    assert boss.get("/api/overrides", params={"kind": "exclusion"}).json()["overrides"] == []


def invited_rows(person, ceremony):
    response = person.get(f"/api/ceremonies/{ceremony}/invited", params={"limit": 200})
    assert response.status_code == 200, response.text
    return {h["id"]: h for h in response.json()["households"]}


def test_the_invited_screen_shows_the_override_marker_on_that_row_only_and_read_only_for_admins(who):
    boss, admin = who("super-admin"), who("admin-1")
    override(boss, "household_invitation", f"{KNOWN.id}:{HALDI}", {"invited": True})

    rows = invited_rows(admin, HALDI)
    assert rows[str(KNOWN.id)]["override"] == view(admin, KNOWN.id)[HALDI]["override"]
    assert rows[str(KNOWN.id)]["override"]["since"]
    assert "the families agreed" not in admin.get(f"/api/ceremonies/{HALDI}/invited").text
    assert all(h["override"] is None for hid, h in rows.items() if hid != str(KNOWN.id))
    assert invited_rows(admin, RECEPTION)[str(BIG.id)]["override"] is None  # the same Household, another Ceremony
    ended = admin.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={})
    assert (ended.status_code, ended.json()) == (409, OVERRIDDEN)
    assert invited_rows(boss, HALDI)[str(KNOWN.id)]["override"]["since"]  # the Super Admin sees the same marker


def test_bulk_skips_and_lists_overridden_households_for_an_admin(who):
    boss, admin = who("super-admin"), who("admin-1")
    override(boss, "household_invitation", f"{BIG.id}:{HALDI}", {"invited": False})

    seen = admin.post(f"/api/ceremonies/{HALDI}/invited/preview", json={"action": "invite", "household_ids": [str(KNOWN.id), str(BIG.id)]}).json()

    assert seen["households"] == 1
    assert {"id": str(BIG.id), "name": seen["skipped"][0]["name"], "reason": "overridden"} == seen["skipped"][0]
    assert admin.post(f"/api/ceremonies/{HALDI}/invited/apply", json={"preview_token": seen["preview_token"]}).status_code == 200
    assert view(admin, BIG.id)[HALDI]["invited"] is False
