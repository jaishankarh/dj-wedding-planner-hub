"""Household Invitations (Spec 3.3, #169): an Admin invites a whole accepted Household to a
Ceremony and ends it again, each change one Household history entry. Through the HTTP API against
a real PostgreSQL with the seed wedding; state is set up through the endpoints or the seed."""

import logging

import pytest

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]
HALDI = str(ceremony_id("haldi"))  # Date to be announced, nobody invited in the seed
RECEPTION = str(ceremony_id("reception"))  # every seed Household is invited
MUHURTHAM = str(ceremony_id("muhurtham"))
FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
NOT_FOUND = {"error": "not_found"}


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def invitations(person, household_id=KNOWN.id):
    response = person.get(f"/api/households/{household_id}/invitations")
    assert response.status_code == 200, response.text
    return {c["ceremony"]["id"]: c for c in response.json()["ceremonies"]}


def history(person, household_id=KNOWN.id):
    return person.get(f"/api/households/{household_id}/history").json()["entries"]


def test_the_household_shows_every_ceremony_with_whether_it_is_invited_and_who_in_it_is(admin):
    shown = invitations(admin)

    assert set(shown) == {str(ceremony_id(k)) for k in ("haldi", "mehendi", "muhurtham", "reception", "beach-party")}
    assert shown[RECEPTION]["invited"] is True
    assert shown[RECEPTION]["invitation"]["how"] == "app"
    assert {g["id"] for g in shown[RECEPTION]["guests"] if g["invited"]} == {str(g.id) for g in KNOWN.guests}
    assert all(g["source"] == "household" for g in shown[RECEPTION]["guests"])
    assert shown[HALDI]["invited"] is False and shown[HALDI]["invitation"] is None
    assert not any(g["invited"] for g in shown[HALDI]["guests"])
    assert shown[HALDI]["ceremony"]["date"] is None  # Date to be announced is listed too


def test_an_admin_invites_a_household_to_a_date_to_be_announced_ceremony_and_it_is_one_history_entry(admin):
    before = len(history(admin))

    response = admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": HALDI, "how": "phone"})

    assert response.status_code == 201, response.text
    assert response.json()["already_invited"] is False
    assert invitations(admin)[HALDI]["invited"] is True
    entries = history(admin)
    assert len(entries) == before + 1
    entry = entries[0]
    assert entry["action"] == "invitation_added" and entry["how"] == "phone"
    assert entry["actor"]["id"] == str(staff_id("admin-1"))
    assert entry["changes"]["ceremony_id"]["new"] == HALDI
    assert entry["changes"]["ceremony"]["new"] == "Haldi"


def test_inviting_twice_says_already_invited_and_writes_nothing(admin):
    before = len(history(admin))

    response = admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": RECEPTION})

    assert response.status_code == 200
    assert response.json()["already_invited"] is True
    assert len(history(admin)) == before


def test_ending_an_invitation_keeps_the_record_and_inviting_again_starts_a_new_one(admin):
    ended = admin.post(f"/api/households/{KNOWN.id}/invitations/{RECEPTION}/end", json={})

    assert ended.status_code == 200, ended.text
    assert invitations(admin)[RECEPTION]["invited"] is False
    assert history(admin)[0]["action"] == "invitation_ended"
    assert history(admin)[0]["changes"]["ceremony_id"]["old"] == RECEPTION

    again = admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": RECEPTION})
    assert again.status_code == 201
    assert invitations(admin)[RECEPTION]["invited"] is True


def test_ending_an_invitation_that_is_not_live_is_refused_and_writes_nothing(admin):
    before = len(history(admin))

    response = admin.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={})

    assert (response.status_code, response.json()) == (409, {"error": "not_invited"})
    assert len(history(admin)) == before


@pytest.mark.parametrize("ceremony", ["7b0f3a8e-1111-4c4c-9a9a-000000000000", "not-a-uuid"])
def test_an_unknown_ceremony_is_not_found(admin, ceremony):
    invite = admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": ceremony})
    end = admin.post(f"/api/households/{KNOWN.id}/invitations/{ceremony}/end", json={})

    assert (invite.status_code, invite.json()) == (404, NOT_FOUND)
    assert (end.status_code, end.json()) == (404, NOT_FOUND)


def test_a_bad_body_is_refused_per_field(admin):
    response = admin.post(f"/api/households/{KNOWN.id}/invitations", json={"how": "by_pigeon"})

    assert response.status_code == 422
    assert response.json()["fields"] == {"ceremony_id": "required", "how": "invalid_how"}


def test_a_removed_household_is_not_invitable(admin):
    made = admin.post("/api/households", json={"name": "Brief family", "default_side": "bride", "guests": [{"name": "Brief One"}]}).json()
    assert admin.post(f"/api/households/{made['id']}/remove", json={}).status_code == 200

    response = admin.post(f"/api/households/{made['id']}/invitations", json={"ceremony_id": HALDI})

    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_a_proposed_household_is_outside_reach_so_not_found(make_client):
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")
    proposed = inviter.post("/api/proposals", json={
        "name": "Hopeful family", "default_side": "groom", "preferred_channel": "whatsapp",
        "contacts": [{"kind": "phone", "value": "98450 55555"}], "guests": [{"name": "Hope One"}],
    })
    assert proposed.status_code == 201, proposed.text
    boss = make_client()
    sign_in_as(boss, "super-admin")

    response = boss.post(f"/api/households/{proposed.json()['id']}/invitations", json={"ceremony_id": HALDI})

    assert (response.status_code, response.json()) == (404, NOT_FOUND)


def test_an_inviter_without_manage_invitations_gets_the_fixed_forbidden(make_client):
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")

    response = inviter.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": HALDI})

    assert (response.status_code, response.json()) == (403, FORBIDDEN)


def test_a_guest_added_later_is_invited_at_once(admin):
    added = admin.post(f"/api/households/{KNOWN.id}/guests", json={"name": "New Baby Testwani"})
    assert added.status_code == 201
    new_id = next(g["id"] for g in added.json()["guests"] if g["name"] == "New Baby Testwani")

    guest = next(g for g in invitations(admin)[RECEPTION]["guests"] if g["id"] == new_id)

    assert guest == {
        "id": new_id, "name": "New Baby Testwani", "invited": True, "source": "household", "excluded": False, "added_after_invitation": False,
        "individually_invited": False, "also_covered": False, "exclusion_override": None, "individual_override": None,
    }


def test_no_guest_name_phone_or_email_reaches_a_log_line(admin, caplog):
    caplog.set_level(logging.DEBUG)
    admin.get(f"/api/households/{KNOWN.id}/invitations")
    admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": HALDI})
    admin.post(f"/api/households/{KNOWN.id}/invitations", json={"ceremony_id": HALDI})
    admin.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={})
    admin.post(f"/api/households/{KNOWN.id}/invitations/{HALDI}/end", json={})

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "invitation" in text  # the probe is live
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["email"], "Haldi"):
        assert secret not in text


# --- Exclusions and "added after the Invitation" (#171) -------------------------------------


def family(admin, clock, names=("Asha Rao", "Ravi Rao", "Mohan Rao"), ceremony=HALDI):
    made = admin.post("/api/households", json={"name": "Rao family", "default_side": "bride", "guests": [{"name": n} for n in names]})
    assert made.status_code == 201, made.text
    household = made.json()
    clock.advance(minutes=1)
    assert admin.post(f"/api/households/{household['id']}/invitations", json={"ceremony_id": ceremony}).status_code == 201
    clock.advance(minutes=1)
    return household["id"], {g["name"]: g["id"] for g in household["guests"]}


def guest_row(admin, household_id, ceremony, guest_id):
    return next(g for g in invitations(admin, household_id)[ceremony]["guests"] if g["id"] == guest_id)


def exclude(admin, household_id, guest_id, ceremony=HALDI):
    return admin.post(f"/api/households/{household_id}/invitations/{ceremony}/exclusions", json={"guest_id": guest_id})


def test_an_excluded_guest_is_not_invited_and_the_rest_are(admin, clock):
    hid, guests = family(admin, clock)
    before = len(history(admin, hid))

    response = exclude(admin, hid, guests["Ravi Rao"])

    assert response.status_code == 201, response.text
    assert guest_row(admin, hid, HALDI, guests["Ravi Rao"])["invited"] is False
    assert guest_row(admin, hid, HALDI, guests["Ravi Rao"])["excluded"] is True
    assert guest_row(admin, hid, HALDI, guests["Asha Rao"])["invited"] is True
    entries = history(admin, hid)
    assert len(entries) == before + 1
    assert entries[0]["action"] == "exclusion_added" and entries[0]["guest_id"] == guests["Ravi Rao"]
    assert entries[0]["changes"]["ceremony"]["new"] == "Haldi"


def test_excluding_twice_changes_nothing(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])
    before = len(history(admin, hid))

    again = exclude(admin, hid, guests["Ravi Rao"])

    assert again.status_code == 200 and again.json()["already_excluded"] is True
    assert len(history(admin, hid)) == before


def test_an_exclusion_needs_a_household_invitation(admin, clock):
    hid, guests = family(admin, clock)

    response = exclude(admin, hid, guests["Ravi Rao"], ceremony=MUHURTHAM)

    assert (response.status_code, response.json()) == (409, {"error": "not_invited"})


def test_excluding_every_guest_is_refused_with_a_hint_to_end_the_invitation(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])
    exclude(admin, hid, guests["Mohan Rao"])
    before = len(history(admin, hid))

    response = exclude(admin, hid, guests["Asha Rao"])

    assert (response.status_code, response.json()) == (409, {"error": "all_excluded"})
    assert len(history(admin, hid)) == before


def test_a_guest_of_another_household_is_not_found(admin, clock):
    hid, _ = family(admin, clock)

    response = exclude(admin, hid, str(KNOWN.guests[0].id))
    ended = admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions/{KNOWN.guests[0].id}/end", json={})

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert (ended.status_code, ended.json()) == (404, NOT_FOUND)


def test_ending_an_exclusion_invites_the_guest_again(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])

    ended = admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions/{guests['Ravi Rao']}/end", json={})

    assert ended.status_code == 200, ended.text
    assert guest_row(admin, hid, HALDI, guests["Ravi Rao"])["invited"] is True
    assert history(admin, hid)[0]["action"] == "exclusion_ended"
    again = admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions/{guests['Ravi Rao']}/end", json={})
    assert (again.status_code, again.json()) == (409, {"error": "not_excluded"})


def test_ending_the_household_invitation_ends_its_exclusions_so_reinviting_starts_clean(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])

    assert admin.post(f"/api/households/{hid}/invitations/{HALDI}/end", json={}).status_code == 200
    assert history(admin, hid)[0]["changes"]["exclusions_ended"]["new"] == 1
    assert admin.post(f"/api/households/{hid}/invitations", json={"ceremony_id": HALDI}).status_code == 201

    assert guest_row(admin, hid, HALDI, guests["Ravi Rao"])["excluded"] is False
    assert guest_row(admin, hid, HALDI, guests["Ravi Rao"])["invited"] is True
    assert any(e["action"] == "exclusion_added" for e in history(admin, hid))  # the history keeps the old one


def test_a_guest_added_after_an_invitation_with_exclusions_is_invited_and_flagged_until_reviewed(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])
    clock.advance(minutes=1)
    added = admin.post(f"/api/households/{hid}/guests", json={"name": "Kiran Rao"})
    kiran = next(g["id"] for g in added.json()["guests"] if g["name"] == "Kiran Rao")

    row = guest_row(admin, hid, HALDI, kiran)
    assert row["invited"] is True and row["added_after_invitation"] is True
    assert guest_row(admin, hid, HALDI, guests["Asha Rao"])["added_after_invitation"] is False

    reviewed = admin.post(f"/api/households/{hid}/guests/{kiran}/invitation-review", json={"ceremony_id": HALDI})

    assert reviewed.status_code == 200, reviewed.text
    assert guest_row(admin, hid, HALDI, kiran)["added_after_invitation"] is False
    assert history(admin, hid)[0]["action"] == "invitation_reviewed"
    again = admin.post(f"/api/households/{hid}/guests/{kiran}/invitation-review", json={"ceremony_id": HALDI})
    assert (again.status_code, again.json()) == (409, {"error": "not_flagged"})


def test_a_guest_added_after_an_invitation_without_exclusions_is_not_flagged(admin, clock):
    hid, _ = family(admin, clock)
    clock.advance(minutes=1)
    added = admin.post(f"/api/households/{hid}/guests", json={"name": "Kiran Rao"})
    kiran = next(g["id"] for g in added.json()["guests"] if g["name"] == "Kiran Rao")

    assert guest_row(admin, hid, HALDI, kiran)["added_after_invitation"] is False


def test_the_seed_has_an_exclusion(admin):
    seeded = [
        (hid, c)
        for hid in [h.id for h in CAST.households[:10]]
        for c in invitations(admin, hid).values()
        if any(g["excluded"] for g in c["guests"])
    ]
    assert len(seeded) == 1


def test_no_guest_name_reaches_a_log_line_through_the_exclusion_routes(admin, clock, caplog):
    hid, guests = family(admin, clock, names=(KNOWN_SEED_GUEST["name"] + " Two", "Other Rao"))
    caplog.set_level(logging.DEBUG)
    exclude(admin, hid, guests["Other Rao"])
    exclude(admin, hid, guests[KNOWN_SEED_GUEST["name"] + " Two"])  # all_excluded
    admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions/{guests['Other Rao']}/end", json={})
    admin.post(f"/api/households/{hid}/guests/{guests['Other Rao']}/invitation-review", json={"ceremony_id": HALDI})

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "exclusion" in text
    for secret in (KNOWN_SEED_GUEST["name"], "Other Rao", "Haldi"):
        assert secret not in text


# --- Individual Invitations (#172) ----------------------------------------------------------


def individually(admin, household_id, guest_id, ceremony=HALDI):
    return admin.post(f"/api/households/{household_id}/guests/{guest_id}/individual-invitations", json={"ceremony_id": ceremony})


def uninvited_family(admin, names=("Ravi Kumar", "Sita Kumar")):
    made = admin.post("/api/households", json={"name": "Kumar family", "default_side": "groom", "guests": [{"name": n} for n in names]}).json()
    return made["id"], {g["name"]: g["id"] for g in made["guests"]}


def test_one_guest_is_invited_alone_and_the_rest_of_the_household_is_not(admin):
    hid, guests = uninvited_family(admin)
    before = len(history(admin, hid))

    response = individually(admin, hid, guests["Ravi Kumar"])

    assert response.status_code == 201, response.text
    ravi = guest_row(admin, hid, HALDI, guests["Ravi Kumar"])
    assert (ravi["invited"], ravi["source"], ravi["individually_invited"]) == (True, "individual", True)
    assert guest_row(admin, hid, HALDI, guests["Sita Kumar"])["invited"] is False
    assert invitations(admin, hid)[HALDI]["invited"] is False  # the Household isn't
    entries = history(admin, hid)
    assert len(entries) == before + 1
    assert (entries[0]["action"], entries[0]["guest_id"]) == ("individual_invitation_added", guests["Ravi Kumar"])


def test_an_individual_invitation_is_refused_where_the_household_invitation_covers_the_guest(admin, clock):
    hid, guests = family(admin, clock)
    before = len(history(admin, hid))

    response = individually(admin, hid, guests["Ravi Rao"])

    assert (response.status_code, response.json()) == (409, {"error": "already_invited"})
    assert len(history(admin, hid)) == before


def test_an_individual_invitation_is_refused_for_an_excluded_guest(admin, clock):
    hid, guests = family(admin, clock)
    exclude(admin, hid, guests["Ravi Rao"])

    response = individually(admin, hid, guests["Ravi Rao"])

    assert (response.status_code, response.json()) == (409, {"error": "excluded"})


def test_an_exclusion_is_refused_for_a_guest_invited_alone(admin):
    hid, guests = uninvited_family(admin)
    individually(admin, hid, guests["Ravi Kumar"])
    assert admin.post(f"/api/households/{hid}/invitations", json={"ceremony_id": HALDI}).status_code == 201
    before = len(history(admin, hid))

    response = exclude(admin, hid, guests["Ravi Kumar"])

    assert (response.status_code, response.json()) == (409, {"error": "individually_invited"})
    assert len(history(admin, hid)) == before


def test_an_earlier_individual_invitation_stays_also_covered_and_survives_the_household_invitation_ending(admin):
    hid, guests = uninvited_family(admin)
    individually(admin, hid, guests["Ravi Kumar"])
    admin.post(f"/api/households/{hid}/invitations", json={"ceremony_id": HALDI})

    ravi = guest_row(admin, hid, HALDI, guests["Ravi Kumar"])
    assert (ravi["invited"], ravi["individually_invited"], ravi["also_covered"]) == (True, True, True)

    admin.post(f"/api/households/{hid}/invitations/{HALDI}/end", json={})
    ravi = guest_row(admin, hid, HALDI, guests["Ravi Kumar"])
    assert (ravi["invited"], ravi["source"], ravi["also_covered"]) == (True, "individual", False)
    assert guest_row(admin, hid, HALDI, guests["Sita Kumar"])["invited"] is False


def test_ending_an_individual_invitation(admin):
    hid, guests = uninvited_family(admin)
    individually(admin, hid, guests["Ravi Kumar"])

    ended = admin.post(f"/api/households/{hid}/guests/{guests['Ravi Kumar']}/individual-invitations/{HALDI}/end", json={})

    assert ended.status_code == 200, ended.text
    assert guest_row(admin, hid, HALDI, guests["Ravi Kumar"])["invited"] is False
    assert history(admin, hid)[0]["action"] == "individual_invitation_ended"
    again = admin.post(f"/api/households/{hid}/guests/{guests['Ravi Kumar']}/individual-invitations/{HALDI}/end", json={})
    assert (again.status_code, again.json()) == (409, {"error": "not_invited"})


def test_inviting_alone_twice_changes_nothing_and_another_households_guest_is_not_found(admin):
    hid, guests = uninvited_family(admin)
    individually(admin, hid, guests["Ravi Kumar"])
    before = len(history(admin, hid))

    again = individually(admin, hid, guests["Ravi Kumar"])
    other = individually(admin, hid, str(KNOWN.guests[0].id))

    assert again.status_code == 200 and again.json()["already_individually_invited"] is True
    assert len(history(admin, hid)) == before
    assert (other.status_code, other.json()) == (404, NOT_FOUND)


def test_the_seed_has_an_individual_invitation(admin):
    found = [g for hid in [h.id for h in CAST.households[:10]] for c in invitations(admin, hid).values() for g in c["guests"] if g["individually_invited"]]
    assert len(found) == 1


def test_no_guest_name_reaches_a_log_line_through_the_individual_invitation_routes(admin, caplog):
    hid, guests = uninvited_family(admin, names=(KNOWN_SEED_GUEST["name"] + " Three", "Sita Kumar"))
    caplog.set_level(logging.DEBUG)
    gid = guests[KNOWN_SEED_GUEST["name"] + " Three"]
    individually(admin, hid, gid)
    individually(admin, hid, gid)
    admin.post(f"/api/households/{hid}/guests/{gid}/individual-invitations/{HALDI}/end", json={})

    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "individual invitation" in text
    for secret in (KNOWN_SEED_GUEST["name"], "Haldi"):
        assert secret not in text


# --- Inviters see their Circle's Invitations, read-only (#175) ------------------------------


@pytest.fixture
def who(make_client):
    cache = {}

    def get(key):
        if key not in cache:
            cache[key] = make_client()
            sign_in_as(cache[key], key)
        return cache[key]

    return get


def test_an_inviter_reads_the_invitations_of_a_household_in_their_circle(who):
    shown = invitations(who("inviter-1"))  # the Known Seed Guest's Household is accepted under inviter-1

    assert shown[RECEPTION]["invited"] is True
    assert shown[MUHURTHAM]["invited"] is True
    text = who("inviter-1").get(f"/api/households/{KNOWN.id}/invitations").text
    for kept_out in ("staff_note", "cost", "booking", "id_proof"):
        assert kept_out not in text


def test_an_inviter_sees_who_is_excluded_or_invited_alone(who):
    from wedding_api.seed_data import household_proposers

    owners = household_proposers(CAST)
    household = next(h for h in CAST.households[:-1] if owners[h.key] == "inviter-1" and len(h.guests) >= 2)
    admin = who("admin-1")
    left_out, alone = household.guests[0].id, household.guests[1].id
    assert exclude(admin, household.id, str(left_out), ceremony=RECEPTION).status_code == 201
    assert individually(admin, household.id, str(alone), ceremony=HALDI).status_code == 201

    shown = invitations(who("inviter-1"), household.id)

    assert next(g for g in shown[RECEPTION]["guests"] if g["id"] == str(left_out))["excluded"] is True
    assert next(g for g in shown[HALDI]["guests"] if g["id"] == str(alone))["individually_invited"] is True


def test_a_household_outside_the_inviters_circle_is_not_found_with_none_of_its_data(who):
    response = who("inviter-2").get(f"/api/households/{KNOWN.id}/invitations")

    assert (response.status_code, response.json()) == (404, NOT_FOUND)
    assert KNOWN_SEED_GUEST["name"] not in response.text


def test_an_inviter_is_refused_every_invitation_write_with_the_fixed_forbidden(who):
    inviter = who("inviter-1")
    guest = KNOWN.guests[0].id
    writes = [
        (f"/api/households/{KNOWN.id}/invitations", {"ceremony_id": HALDI}),
        (f"/api/households/{KNOWN.id}/invitations/{RECEPTION}/end", {}),
        (f"/api/households/{KNOWN.id}/invitations/{RECEPTION}/exclusions", {"guest_id": str(guest)}),
        (f"/api/households/{KNOWN.id}/invitations/{RECEPTION}/exclusions/{guest}/end", {}),
        (f"/api/households/{KNOWN.id}/guests/{guest}/individual-invitations", {"ceremony_id": HALDI}),
        (f"/api/households/{KNOWN.id}/guests/{guest}/individual-invitations/{HALDI}/end", {}),
        (f"/api/households/{KNOWN.id}/guests/{guest}/invitation-review", {"ceremony_id": RECEPTION}),
    ]

    for path, body in writes:
        response = inviter.post(path, json=body)
        assert (response.status_code, response.json()) == (403, FORBIDDEN), path


def test_a_reach_change_applies_to_the_inviters_view_on_the_next_request(who):
    boss, inviter = who("super-admin"), who("inviter-2")
    assert inviter.get(f"/api/households/{KNOWN.id}/invitations").status_code == 404

    made = boss.post(f"/api/access/people/{staff_id('inviter-2')}/grants", json={"permission": "reach_every_household"})
    assert inviter.get(f"/api/households/{KNOWN.id}/invitations").status_code == 200

    boss.post(f"/api/access/grants/{made.json()['id']}/revoke", json={"note": "done"})
    assert inviter.get(f"/api/households/{KNOWN.id}/invitations").status_code == 404


def test_a_coordinator_reaches_nothing_here(who):
    response = who("coordinator-1").get(f"/api/households/{KNOWN.id}/invitations")

    assert (response.status_code, response.json()) == (403, FORBIDDEN)
