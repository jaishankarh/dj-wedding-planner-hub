"""Proposer and status columns with Quota checks (Spec 2.3, #146). Through the HTTP API against a real
PostgreSQL with the seed wedding: imports follow Propose -> Accept, Quotas hold in sheet order, and a row
sharing a Contact with a Proposed Household merges into it. `inviter-1` and `inviter-2` report to
`admin-1`, `inviter-3` to `admin-2`; `inviter-2` has one place left of a Quota of 16."""

import json

import pytest

from conftest import query, roles_env  # noqa: F401
from staff_harness import client, clock, dev_db, make_client, seed_email, sign_in_as  # noqa: F401
from test_import_csv import households, preview
from wedding_api import logs

HEAD = "Household name,Guest name,Side,phone,email,preferred language,diet,proposer,status"
ONE, TWO, THREE = seed_email("inviter-1"), seed_email("inviter-2"), seed_email("inviter-3")
ADMIN = seed_email("admin-1")


def line(household="Kelkar family", guest="Asha Kelkar", phone="98450 12345", proposer=ONE, status="", side="bride", language="", diet=""):
    return f"{household},{guest},{side},{phone},,{language},{diet},{proposer},{status}"


def sheet(*lines):
    return "\n".join([HEAD, *lines]) + "\n"


@pytest.fixture
def person(make_client):
    """`person("inviter-1")`: a client signed in as that seeded person."""

    def signed_in(key):
        c = make_client()
        sign_in_as(c, key)
        return c

    return signed_in


@pytest.fixture
def admin(person):
    return person("admin-1")


def upload(who, *lines):
    done = who.post("/api/imports", files={"file": ("list.csv", sheet(*lines).encode(), "text/csv")})
    assert done.status_code == 201, done.text
    return done.json()


def shown(who, *lines):
    """The planned Households of a fresh upload, by name."""
    return {h["name"]: h for h in preview(who, upload(who, *lines)["id"]).json()["households"]}


def codes(household):
    return [(e["row"], e["field"], e["code"]) for e in household["errors"]]


def apply(who, *lines):
    done = who.post(f"/api/imports/{upload(who, *lines)['id']}/apply")
    assert done.status_code == 200, done.text
    return done.json()


def mine(who, name=None):
    found = who.get("/api/proposals/mine").json()["proposals"]
    return [p for p in found if name is None or p["name"] == name]


def queued(who, name):
    return [q for q in who.get("/api/acceptance-queue").json()["queue"] if q["name"] == name]


def used(who):
    return who.get("/api/proposals/mine").json()["quota"]["used"]


def propose(who, name="Kelkar family", phone="98450 12345", guests=("Asha Kelkar",), **more):
    made = who.post("/api/proposals", json={
        "name": name, "default_side": "bride", "contacts": [{"kind": "phone", "value": phone}],
        "guests": [{"name": g} for g in guests], **more,
    })
    assert made.status_code == 201, made.text
    return made.json()["id"]


# --- who proposes, and what happens to the Household ------------------------------------------------


def test_a_blank_status_proposes_the_household_for_its_proposer_and_waits_in_their_admins_queue(admin, person):
    inviter, boss = person("inviter-1"), person("super-admin")
    before = used(inviter)

    done = apply(boss, line(), line(household="Kelkar family", guest="Bina Kelkar", phone="", proposer=""), line("Pai family", "Chitra Pai", "98450 22222", THREE, "Proposed"))

    assert done["households_created"] == 2 and done["households_proposed"] == 2
    assert households(boss, "Kelkar") == []  # nobody's accepted list yet
    (proposal,) = mine(inviter, "Kelkar family")
    assert proposal["status"] == "proposed" and proposal["guest_count"] == 2
    seen = inviter.get(f"/api/proposals/{proposal['id']}").json()
    assert sorted(g["name"] for g in seen["guests"]) == ["Asha Kelkar", "Bina Kelkar"]
    assert [c["value"] for c in seen["contacts"]] == ["+919845012345"]
    assert used(inviter) == before + 1
    (waiting,) = queued(admin, "Kelkar family")
    assert [p["name"] for p in waiting["proposers"]] == ["Nikhil Fakename"]
    assert queued(admin, "Pai family") == [] and queued(person("admin-2"), "Pai family")


def test_an_inviter_never_sees_a_household_imported_for_another_proposer(admin, person):
    apply(admin, line())
    (proposal,) = mine(person("inviter-1"), "Kelkar family")
    other = person("inviter-2")

    assert mine(other, "Kelkar family") == []
    assert other.get(f"/api/proposals/{proposal['id']}").status_code == 404
    assert other.patch(f"/api/proposals/{proposal['id']}", json={"name": "Mine now"}).status_code == 404


def test_the_named_proposer_edits_an_imported_proposal_as_their_own(admin, person):
    apply(admin, line())
    inviter = person("inviter-1")
    (proposal,) = mine(inviter, "Kelkar family")
    guest = inviter.get(f"/api/proposals/{proposal['id']}").json()["guests"][0]["id"]

    edited = inviter.patch(f"/api/proposals/{proposal['id']}", json={"update_guests": [{"id": guest, "diet": "jain"}]})

    assert edited.status_code == 200, edited.text
    assert edited.json()["guests"][0]["diet"] == "jain"


def test_accepted_applies_for_the_uploader_and_their_own_inviters_under_the_right_proposer(admin, person):
    done = apply(admin, line(status="Accepted"), line("Pai family", "Chitra Pai", "98450 22222", ADMIN.upper(), "accepted"))

    assert done["households_created"] == 2 and done["households_proposed"] == 0
    kelkar = admin.get(f"/api/households/{households(admin, 'Kelkar')[0]['id']}").json()
    assert kelkar["proposer"]["name"] == "Nikhil Fakename"
    assert kelkar["accepted"]["by"]["name"] == "Arvind Seedwell"
    pai = admin.get(f"/api/households/{households(admin, 'Pai')[0]['id']}").json()
    assert pai["proposer"]["name"] == "Arvind Seedwell"
    assert mine(person("inviter-1"), "Kelkar family")[0]["status"] == "accepted"
    assert queued(admin, "Kelkar family") == []


def test_accepted_for_another_admins_inviter_or_another_admin_is_an_error_but_not_for_the_super_admin(admin, person):
    rows = (line(proposer=THREE, status="Accepted"), line("Pai family", "Chitra Pai", "98450 22222", seed_email("admin-2"), "Accepted"))

    refused = shown(admin, *rows)

    assert codes(refused["Kelkar family"]) == [(2, "status", "cannot_accept_for_proposer")]
    assert codes(refused["Pai family"]) == [(3, "status", "cannot_accept_for_proposer")]
    boss = person("super-admin")
    assert apply(boss, *rows)["households_created"] == 2
    assert households(boss, "Kelkar")[0]["proposer"]["name"] == "Rohan Makebelieve"


@pytest.mark.parametrize(
    "proposer,code",
    [
        ("", "required"),
        ("not-an-email", "invalid_email"),
        ("nobody@seed.invalid", "unknown_proposer"),
        (seed_email("inviter-deactivated"), "inactive_proposer"),
        (seed_email("coordinator-1"), "cannot_propose"),
    ],
)
def test_a_missing_unknown_deactivated_or_non_proposing_proposer_is_an_error(admin, proposer, code):
    planned = shown(admin, line(proposer=proposer))["Kelkar family"]

    assert planned["action"] == "error"
    assert codes(planned) == [(2, "proposer", code)]


def test_rows_of_one_household_naming_different_proposers_or_statuses_are_an_error(admin):
    planned = shown(admin, line(status="Accepted"), line(guest="Bina", phone="", proposer=TWO, status="Proposed"))["Kelkar family"]

    assert codes(planned) == [(3, "proposer", "conflicting_value"), (3, "status", "conflicting_value")]


def test_an_unknown_status_is_an_error_naming_the_two_allowed(admin):
    (error,) = shown(admin, line(status="Maybe"))["Kelkar family"]["errors"]

    assert error == {"row": 2, "field": "status", "code": "invalid_status", "allowed": ["proposed", "accepted"]}


def test_a_proposed_household_needs_a_contact_as_every_proposal_does(admin):
    assert codes(shown(admin, line(phone=""))["Kelkar family"]) == [(2, "contacts", "required")]


def test_the_mapping_refuses_to_start_without_a_proposer_column(admin):
    text = "Family,Name,Mobile\nKelkar family,Asha,98450 12345\n"
    batch = admin.post("/api/imports", files={"file": ("a.csv", text.encode(), "text/csv")}).json()
    assert {f["key"] for f in batch["fields"] if f["required"]} == {"household_name", "guest_name", "proposer"}

    refused = admin.post(
        f"/api/imports/{batch['id']}/mapping", data={"mapping": json.dumps({"household_name": 0, "guest_name": 1})},
        files={"file": ("a.csv", text.encode(), "text/csv")},
    )

    assert refused.status_code == 422
    assert refused.json()["fields"] == {"proposer": "not_mapped"}


# --- Quotas ----------------------------------------------------------------------------------------


def test_rows_over_the_proposers_quota_are_errors_in_sheet_order_and_an_error_row_takes_no_place(admin, person):
    left = person("inviter-2").get("/api/proposals/mine").json()["quota"]
    assert left["quota"] - left["used"] == 1

    rows = (
        line("Broken family", "A", "12345", TWO), line("First family", "B", "98450 00001", TWO),
        line("Second family", "C", "98450 00002", TWO), line("Other family", "D", "98450 00003", ONE),
    )
    planned = shown(admin, *rows)

    assert codes(planned["Broken family"]) == [(2, "phone", "invalid_phone")]
    assert planned["First family"]["action"] == "create" and planned["Other family"]["action"] == "create"
    (error,) = planned["Second family"]["errors"]
    assert error == {"row": 4, "field": "proposer", "code": "over_quota", "quota": left["quota"], "used": left["quota"]}
    assert apply(admin, *rows)["households_created"] == 2
    assert used(person("inviter-2")) == left["quota"]


def _raise_quota(dev_db):
    query(dev_db, "UPDATE person_quotas SET quota = 30 WHERE user_id = (SELECT id FROM users WHERE email = '" + TWO + "')")


def _deactivate(dev_db):
    query(dev_db, "UPDATE users SET active = false WHERE email = '" + TWO + "'")


def _move_to_another_admin(dev_db):
    query(dev_db, f"UPDATE users SET reports_to = (SELECT id FROM users WHERE email = '{seed_email('admin-2')}') WHERE email = '{TWO}'")


@pytest.mark.parametrize("change", [_raise_quota, _deactivate, _move_to_another_admin])
def test_a_change_to_the_proposer_or_their_quota_after_the_preview_makes_it_stale(admin, dev_db, change):
    batch = upload(admin, line(proposer=TWO, status="Accepted"))["id"]
    change(dev_db)

    refused = admin.post(f"/api/imports/{batch}/apply")

    assert (refused.status_code, refused.json()) == (409, {"error": "stale_preview"})
    assert households(admin, "Kelkar") == []


def test_a_proposal_that_uses_up_the_quota_after_the_preview_makes_it_stale_and_preview_again_shows_the_error(admin, person):
    batch = upload(admin, line(proposer=TWO))["id"]
    propose(person("inviter-2"), "Someone else", "98450 99999", ("Zed",))

    assert admin.post(f"/api/imports/{batch}/apply").json() == {"error": "stale_preview"}

    assert admin.post(f"/api/imports/{batch}/mapping", json={"repeat": True}).status_code == 200
    assert [e["code"] for e in preview(admin, batch).json()["households"][0]["errors"]] == ["over_quota"]


# --- an Inviter the Super Admin lets import -----------------------------------------------------------


def test_an_inviter_granted_import_households_proposes_and_updates_their_own_but_accepts_nothing(person):
    boss, inviter = person("super-admin"), person("inviter-1")
    who = next(p for p in boss.get("/api/people").json()["people"] if p["email"] == ONE)["id"]
    assert boss.post(f"/api/access/people/{who}/grants", json={"permission": "import_households"}).status_code in (200, 201)

    assert codes(shown(inviter, line(status="Accepted"))["Kelkar family"]) == [(2, "status", "cannot_accept_for_proposer")]
    assert apply(inviter, line())["households_proposed"] == 1
    assert apply(inviter, line(diet="jain"))["guests_updated"] == 1
    assert shown(inviter, line(diet="jain"))["Kelkar family"]["action"] == "skip"


# --- merging into a Proposed Household --------------------------------------------------------------


def test_a_row_sharing_a_contact_with_another_proposers_proposed_household_merges_into_it(admin, person):
    first, second = person("inviter-3"), person("inviter-1")
    hid = propose(first)
    before = used(second)

    planned = shown(admin, line("Kelkar parivar", "Bina Kelkar"), line("Kelkar parivar", "ASHA kelkar", ""))["Kelkar parivar"]

    assert planned["action"] == "update"
    assert planned["merge"] == {"name": "Kelkar family", "proposers": ["Rohan Makebelieve"], "several": False}
    assert [g["name"] for g in planned["changes"]["guests"]] == ["Bina Kelkar", "ASHA kelkar"]  # what the sheet brings
    assert hid not in json.dumps(planned)  # another Admin's queue: no way in

    done = apply(admin, line("Kelkar parivar", "Bina Kelkar"), line("Kelkar parivar", "ASHA kelkar", ""))

    assert done["households_created"] == 0 and done["households_updated"] == 1 and done["guests_created"] == 1
    (proposal,) = mine(second, "Kelkar family")
    assert proposal["id"] == hid and proposal["merged"] is True
    assert used(second) == before + 1
    (waiting,) = queued(admin, "Kelkar family")
    assert {p["name"] for p in waiting["proposers"]} == {"Rohan Makebelieve", "Nikhil Fakename"}
    assert waiting["guest_count"] == 2
    assert [g["name"] for g in first.get(f"/api/proposals/{hid}").json()["guests"]] == ["Asha Kelkar"]  # only what they added
    assert [g["name"] for g in second.get(f"/api/proposals/{hid}").json()["guests"]] == ["Bina Kelkar"]


def test_an_accepted_row_that_merges_is_accepted_under_the_rows_proposer(admin, person):
    hid = propose(person("inviter-3"))

    done = apply(admin, line(status="Accepted", guest="Bina Kelkar"))

    assert done["households_updated"] == 1
    accepted = admin.get(f"/api/households/{hid}").json()
    assert accepted["proposer"]["name"] == "Nikhil Fakename" and len(accepted["guests"]) == 2


def test_a_merge_that_would_pass_the_size_cap_is_an_error(admin, person):
    cap = admin.get("/api/planning-rules").json()["size_cap"]
    propose(person("inviter-3"), guests=[f"Guest {i}" for i in range(cap)])

    assert codes(shown(admin, line(guest="One Too Many"))["Kelkar family"]) == [(2, "guests", "household_full")]


def test_two_rows_merging_into_one_household_share_its_size_cap_and_both_apply(admin, person):
    cap = admin.get("/api/planning-rules").json()["size_cap"]
    propose(person("inviter-3"), guests=[f"Guest {i}" for i in range(cap - 1)])
    rows = (line("Fam one", "Same Person"), line("Fam two", "Same Person", proposer=ADMIN), line("Fam three", "Another", proposer=TWO))

    planned = shown(admin, *rows)

    assert [planned[n]["action"] for n in ("Fam one", "Fam two", "Fam three")] == ["update", "update", "error"]
    assert codes(planned["Fam three"]) == [(4, "guests", "household_full")]
    assert apply(admin, *rows)["households_updated"] == 2


def test_one_household_is_accepted_for_only_one_of_the_rows_merging_into_it(admin, person):
    propose(person("inviter-3"))
    rows = (line("Fam one", "One", status="Accepted"), line("Fam two", "Two", proposer=ADMIN, status="Accepted"))

    planned = shown(admin, *rows)

    assert planned["Fam one"]["action"] == "update"
    assert codes(planned["Fam two"]) == [(3, "status", "accepted_for_another")]
    assert apply(admin, *rows)["households_updated"] == 1


def test_a_merge_uses_a_place_of_the_quota(admin, person):
    propose(person("inviter-3"))

    planned = shown(admin, line("First family", "B", "98450 00001", TWO), line(proposer=TWO))

    assert [e["code"] for e in planned["Kelkar family"]["errors"]] == ["over_quota"]


# --- Accepted Households ----------------------------------------------------------------------------


def test_an_accepted_household_is_updated_but_keeps_its_proposer_and_is_never_demoted_or_counted_again(admin, person):
    apply(admin, line(status="Accepted"))
    before = used(person("inviter-1"))

    planned = shown(admin, line(proposer=TWO, status="Proposed", diet="veg"))["Kelkar family"]
    assert planned["action"] == "update" and planned["changes"]["guests"][0]["changes"] == {"diet": [None, "veg"]}
    apply(admin, line(proposer=TWO, status="Proposed", diet="veg"))

    (found,) = households(admin, "Kelkar")
    kept = admin.get(f"/api/households/{found['id']}").json()
    assert kept["planning_status"] == "accepted" and kept["proposer"]["name"] == "Nikhil Fakename"
    assert kept["guests"][0]["diet"] == "veg"
    assert used(person("inviter-1")) == before
    assert mine(person("inviter-2"), "Kelkar family") == [] and queued(admin, "Kelkar family") == []


def test_a_contact_of_an_accepted_household_with_another_name_is_a_new_household_with_a_warning(admin):
    apply(admin, line(status="Accepted"))

    planned = shown(admin, line("Kelkar parents", "Old Kelkar"))["Kelkar parents"]

    assert planned["action"] == "create"
    assert planned["warnings"] == [{"row": 2, "field": "phone", "code": "shared_with_accepted", "households": ["Kelkar family"]}]


# --- re-uploading a sheet of proposals --------------------------------------------------------------


def test_the_same_sheet_of_proposals_twice_is_all_skip_and_changes_nothing(admin, person):
    rows = (line(), line(guest="Bina", phone="", proposer=""), line("Pai family", "Chitra", "98450 22222", TWO))
    apply(admin, *rows)
    inviter = person("inviter-1")
    before = inviter.get("/api/proposals/mine").json()

    again = upload(admin, *rows)

    assert again["summary"]["households"] == {"create": 0, "update": 0, "skip": 2, "error": 0}  # inviter-2 is full, but nothing is added
    assert again["summary"]["guest_actions"] == {"create": 0, "update": 0, "skip": 3}
    assert admin.post(f"/api/imports/{again['id']}/apply").status_code == 200
    assert inviter.get("/api/proposals/mine").json() == before


def test_an_edited_sheet_updates_the_waiting_proposal_as_its_proposers_own(admin, person):
    apply(admin, line())

    done = apply(admin, line(phone="98450 12345", diet="jain", language="kn"), line(guest="New Baby", phone="98450 33333"))

    assert done["households_updated"] == 1 and done["guests_created"] == 1 and done["guests_updated"] == 1
    inviter = person("inviter-1")
    (proposal,) = mine(inviter, "Kelkar family")
    seen = inviter.get(f"/api/proposals/{proposal['id']}").json()
    assert seen["preferred_language"] == "kn"
    assert {g["name"]: g["diet"] for g in seen["guests"]} == {"Asha Kelkar": "jain", "New Baby": None}
    assert {c["value"] for c in seen["contacts"]} == {"+919845012345", "+919845033333"}


def test_changing_the_status_to_accepted_accepts_the_waiting_proposal(admin):
    apply(admin, line())

    planned = shown(admin, line(status="Accepted"))["Kelkar family"]
    assert planned["action"] == "update" and planned["accepts"] is True
    apply(admin, line(status="Accepted"))

    assert households(admin, "Kelkar")[0]["proposer"]["name"] == "Nikhil Fakename"


def test_a_sheet_that_merged_shows_skip_when_uploaded_again_before_and_after_acceptance(admin, person):
    hid = propose(person("inviter-3"), guests=("Asha Kelkar", "Old Kelkar"))
    rows = (line("Kelkar parivar", "Asha Kelkar", diet="veg"), line("Kelkar parivar", "Bina Kelkar", ""))
    apply(admin, *rows)

    assert shown(admin, *rows)["Kelkar parivar"]["action"] == "skip"

    nikhil = next(p["id"] for p in queued(admin, "Kelkar family")[0]["proposers"] if p["name"] == "Nikhil Fakename")
    assert admin.post(f"/api/acceptance-queue/{hid}/accept", json={"proposer_id": nikhil}).status_code == 200
    after = shown(admin, *rows)["Kelkar parivar"]
    assert after["match"]["name"] == "Kelkar family"  # an Update of the accepted Household, never a new proposal


def test_a_proposal_the_uploader_could_not_edit_is_left_alone_and_nothing_of_it_is_shown(admin, person):
    inviter = person("inviter-3")  # reports to admin-2
    hid = propose(inviter, guests=("Asha Kelkar", "Secret Guest"))
    before = inviter.get(f"/api/proposals/{hid}").json()

    planned = shown(admin, line(proposer=THREE, diet="jain"), line(guest="New One", phone="", proposer=THREE))["Kelkar family"]

    assert planned["action"] == "skip"
    assert [w["code"] for w in planned["warnings"]] == ["proposal_not_yours"]
    assert "Secret Guest" not in json.dumps(planned) and hid not in json.dumps(planned)
    apply(admin, line(proposer=THREE, diet="jain"))
    assert inviter.get(f"/api/proposals/{hid}").json() == before


def test_a_second_name_on_a_contact_the_same_proposer_already_proposed_is_an_error(admin, person):
    propose(person("inviter-1"))

    (error,) = shown(admin, line("Another name", "Someone Else"))["Another name"]["errors"]

    assert error == {"row": 2, "field": "household", "code": "already_proposed", "matches": [{"name": "Kelkar family"}]}


def test_two_households_of_one_sheet_sharing_a_phone_are_both_proposed_and_skip_on_re_upload(admin, person):
    rows = (line("Son family", "Son"), line("Parents family", "Mother"))

    assert {h["action"] for h in shown(admin, *rows).values()} == {"create"}
    assert apply(admin, *rows)["households_created"] == 2
    assert mine(person("inviter-1"), "Son family") and mine(person("inviter-1"), "Parents family")
    assert {h["action"] for h in shown(admin, *rows).values()} == {"skip"}


def test_a_household_added_to_the_sheet_later_with_a_shared_phone_is_a_new_household(admin):
    apply(admin, line("Parents family", "Mother"))

    planned = shown(admin, line("Parents family", "Mother"), line("Son family", "Son"))

    assert (planned["Parents family"]["action"], planned["Son family"]["action"]) == ("skip", "create")


def test_a_proposal_withdrawn_or_merged_after_the_preview_makes_it_stale(admin, person):
    inviter = person("inviter-3")
    hid = propose(inviter)
    batch = upload(admin, line())["id"]
    assert inviter.post(f"/api/proposals/{hid}/withdraw").status_code == 200

    assert admin.post(f"/api/imports/{batch}/apply").json() == {"error": "stale_preview"}


# --- logs ------------------------------------------------------------------------------------------


def test_no_proposer_email_or_name_reaches_a_log_line(admin):
    with logs.capture() as lines:
        apply(admin, line(), line("Pai family", "Chitra Pai", "98450 22222", "nobody@seed.invalid"))

    text = "\n".join(str(entry) for entry in lines)
    for secret in (ONE, "nobody@seed.invalid", "Nikhil", "Kelkar", "98450"):
        assert secret not in text


# --- found in review --------------------------------------------------------------------------------


def test_two_names_of_one_proposer_cannot_both_merge_into_one_household(admin, person):
    propose(person("inviter-3"))
    rows = (line("Fam one", "One"), line("Fam two", "Two"))

    planned = shown(admin, *rows)

    assert planned["Fam one"]["action"] == "update"
    assert codes(planned["Fam two"]) == [(3, "household", "already_proposed")]
    assert planned["Fam two"]["errors"][0]["matches"] == [{"name": "Fam one"}]
    assert apply(admin, *rows)["households_updated"] == 1
    assert codes(shown(admin, *rows)["Fam two"]) == [(3, "household", "already_proposed")]  # and again on a re-upload


def test_over_quota_shows_the_numbers_only_to_someone_who_sees_that_persons_usage(admin, person):
    """Quota usage shows an Admin their own proposers only (Spec 2.2); the import says no more."""
    rows = [line(f"Fam {i}", f"Guest {i}", f"98450 {i:05d}", THREE) for i in range(40)]

    (theirs,) = shown(admin, *rows)["Fam 39"]["errors"]
    (own,) = shown(person("admin-2"), *rows)["Fam 39"]["errors"]

    assert theirs["code"] == own["code"] == "over_quota"
    assert "quota" not in theirs and "used" not in theirs
    assert own["quota"] == own["used"]


def test_a_merge_preview_never_says_what_someone_elses_proposal_already_holds(admin, person):
    """The preview lists what the sheet brings, whether or not another Admin's proposal has it already."""
    propose(person("inviter-3"), guests=("Asha Kelkar",))

    known = shown(admin, line(guest="Asha Kelkar"))["Kelkar family"]
    other = shown(admin, line(guest="Bina Kelkar"))["Kelkar family"]

    assert [g["name"] for g in known["changes"]["guests"]] == ["Asha Kelkar"]
    assert [g["name"] for g in other["changes"]["guests"]] == ["Bina Kelkar"]
    assert len(known["changes"]["contacts"]) == len(other["changes"]["contacts"]) == 1


def test_a_waiting_proposal_with_only_a_postal_address_is_itself_on_a_re_upload(admin, person):
    text = "Household name,Guest name,Side,address,city,postal code,proposer\nPostal family,Asha,bride,12 MG Road,Mysuru,570001," + ONE + "\n"

    def send(content):
        return admin.post("/api/imports", files={"file": ("list.csv", content.encode(), "text/csv")}).json()["id"]

    assert admin.post(f"/api/imports/{send(text)}/apply").json()["households_proposed"] == 1
    before = used(person("inviter-1"))

    (again,) = preview(admin, send(text)).json()["households"]
    (elsewhere,) = preview(admin, send(text.replace("12 MG Road", "9 Other Road"))).json()["households"]
    (others,) = preview(admin, send(text.replace(ONE, ADMIN))).json()["households"]

    assert again["action"] == "skip" and used(person("inviter-1")) == before
    assert elsewhere["action"] == "create"
    assert others["action"] == "create"  # proposals never merge on a postal address (Spec 2.2)
