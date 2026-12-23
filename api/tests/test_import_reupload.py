"""Re-uploading a sheet updates, never duplicates (Spec 2.3, #145). Through the HTTP API against a real
PostgreSQL with the seed wedding: Update and Skip with field-level old -> new, ambiguous matches,
blank never erases, nothing deleted, a stale preview refused, Past imports, and access."""

import json

import pytest
import sqlalchemy as sa

from conftest import roles_env  # noqa: F401
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_import_csv import FORBIDDEN, households, preview, with_proposer
from test_import_csv import upload as upload_csv
from wedding_api.seed_data import build_cast

HEAD = "Household name,Guest name,Side,phone,email,preferred language,diet"
SHEET = (
    HEAD + "\n"
    "Rao family Mysuru,Suresh Rao,bride,98450 12345,suresh@example.test,,veg\n"
    "Rao family Mysuru,Padma Rao,bride,,,,non veg\n"
    "Iyer household,Gopal Iyer,groom,09845099999,GOPAL@Example.test,,\n"
)


def upload(person, text=None, name="family.csv"):
    return upload_csv(person, SHEET if text is None else text, name)


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def apply_sheet(person, text=SHEET):
    batch = upload(person, text).json()["id"]
    done = person.post(f"/api/imports/{batch}/apply")
    assert done.status_code == 200, done.text
    return done.json()


def rows(person, batch, **params):
    return {h["name"]: h for h in preview(person, batch, **params).json()["households"]}


def snapshot(person):
    """Everything a person can read about every Household, for byte-for-byte comparisons."""
    out = {}
    for h in households(person):
        out[h["id"]] = (person.get(f"/api/households/{h['id']}").json(), person.get(f"/api/households/{h['id']}/history").json())
    return out


def household(person, name):
    found = households(person, name)
    assert len(found) == 1, found
    return person.get(f"/api/households/{found[0]['id']}").json()


def test_the_same_sheet_uploaded_twice_previews_all_skip_and_apply_changes_nothing(admin):
    apply_sheet(admin)
    before = snapshot(admin)

    second = upload(admin)

    assert second.json()["summary"] == {
        "households": {"create": 0, "update": 0, "skip": 2, "error": 0}, "guests": 3,
        "guest_actions": {"create": 0, "update": 0, "skip": 3},
    }
    shown = rows(admin, second.json()["id"])
    assert {h["action"] for h in shown.values()} == {"skip"}
    assert shown["Rao family Mysuru"]["match"]["name"] == "Rao family Mysuru"
    done = admin.post(f"/api/imports/{second.json()['id']}/apply")
    assert done.status_code == 200
    assert done.json()["households_created"] == 0 and done.json()["households_updated"] == 0 and done.json()["guests_created"] == 0
    assert snapshot(admin) == before


def test_one_edited_phone_number_is_exactly_one_update_with_that_contact(admin):
    apply_sheet(admin)
    edited = SHEET.replace("98450 12345", "98450 55555")

    batch = upload(admin, edited).json()

    assert batch["summary"]["households"] == {"create": 0, "update": 1, "skip": 1, "error": 0}
    shown = rows(admin, batch["id"])
    assert shown["Iyer household"]["action"] == "skip"
    update = shown["Rao family Mysuru"]
    assert update["action"] == "update"
    assert update["changes"]["household"] == {}
    assert [(c["kind"], c["value"]) for c in update["changes"]["contacts"]] == [("phone", "+919845055555")]
    assert update["changes"]["guests"] == []
    assert admin.post(f"/api/imports/{batch['id']}/apply").status_code == 200
    contacts = {(c["kind"], c["value"]) for c in household(admin, "Rao family")["contacts"]}
    assert contacts == {("phone", "+919845012345"), ("phone", "+919845055555"), ("email", "suresh@example.test")}  # the old one stays


def test_a_new_guest_in_an_existing_household_is_a_guest_create_inside_an_update(admin):
    apply_sheet(admin)
    more = SHEET.replace("Iyer household", "Rao family Mysuru,Kavya Rao,bride,,,,veg\nIyer household", 1)

    batch = upload(admin, more).json()

    update = rows(admin, batch["id"])["Rao family Mysuru"]
    assert update["action"] == "update"
    assert [(g["action"], g["name"]) for g in update["changes"]["guests"]] == [("create", "Kavya Rao")]
    assert batch["summary"]["guest_actions"] == {"create": 1, "update": 0, "skip": 3}
    admin.post(f"/api/imports/{batch['id']}/apply")
    assert sorted(g["name"] for g in household(admin, "Rao family")["guests"]) == ["Kavya Rao", "Padma Rao", "Suresh Rao"]


def test_a_changed_guest_field_and_household_field_show_old_and_new_and_apply_with_family_list_history(admin):
    apply_sheet(admin)
    edited = SHEET.replace("Padma Rao,bride,,,,non veg", "padma  RAO,bride,,,kn,jain")

    batch = upload(admin, edited).json()

    update = rows(admin, batch["id"])["Rao family Mysuru"]
    assert update["changes"]["household"] == {"preferred_language": ["en", "kn"]}
    guest = update["changes"]["guests"][0]
    assert (guest["action"], guest["name"], guest["changes"]) == ("update", "Padma Rao", {"diet": ["non_veg", "jain"]})
    admin.post(f"/api/imports/{batch['id']}/apply")
    rao = household(admin, "Rao family")
    assert rao["preferred_language"] == "kn"
    assert next(g for g in rao["guests"] if g["name"] == "Padma Rao")["diet"] == "jain"
    history = admin.get(f"/api/households/{rao['id']}/history").json()["entries"]
    assert {e["how"] for e in history} == {"family_list"}
    assert {e["action"] for e in history} >= {"household_changed", "guest_changed"}


def test_blank_never_erases_and_a_partial_sheet_never_deletes(admin):
    apply_sheet(admin)
    before = household(admin, "Rao family")
    partial = HEAD + "\nRao family Mysuru,Suresh Rao,,98450 12345,,,\n"

    batch = upload(admin, partial).json()

    assert batch["summary"]["households"] == {"create": 0, "update": 0, "skip": 1, "error": 0}
    admin.post(f"/api/imports/{batch['id']}/apply")
    after = household(admin, "Rao family")
    assert after["guests"] == before["guests"]  # Padma stays, Suresh keeps his diet
    assert after["contacts"] == before["contacts"]
    assert household(admin, "Iyer")["guests"]  # the other Household is untouched


def test_a_blank_row_group_matched_by_its_contact_is_a_skip_even_without_side_or_diet(admin):
    apply_sheet(admin)
    blank = HEAD + "\nRao family Mysuru,Suresh Rao,,98450 12345,,,\n"

    batch = upload(admin, blank).json()

    assert batch["summary"]["households"] == {"create": 0, "update": 0, "skip": 1, "error": 0}


def test_a_row_group_matching_more_than_one_household_is_an_error_naming_them(admin):
    apply_sheet(admin)
    twin = admin.post("/api/households", json={
        "name": "rao family  mysuru", "default_side": "bride", "guests": [{"name": "Someone"}],
        "contacts": [{"kind": "phone", "value": "+919845012345"}],
    })
    assert twin.status_code == 201, twin.text

    batch = upload(admin, SHEET).json()

    shown = rows(admin, batch["id"])["Rao family Mysuru"]
    assert shown["action"] == "error"
    error = next(e for e in shown["errors"] if e["code"] == "ambiguous_match")
    assert {m["id"] for m in error["matches"]} == {h["id"] for h in households(admin, "Rao family")}
    assert all(m["name"] for m in error["matches"])
    assert admin.post(f"/api/imports/{batch['id']}/apply").status_code == 200  # the rest of the batch still applies


def test_the_same_name_without_a_shared_contact_is_a_new_household(admin):
    apply_sheet(admin)
    other = HEAD + "\nRao family Mysuru,Someone Else,bride,90000 11111,,,\n"

    batch = upload(admin, other).json()

    assert batch["summary"]["households"]["create"] == 1
    assert rows(admin, batch["id"])["Rao family Mysuru"]["action"] == "create"


def test_new_guests_that_would_pass_the_size_cap_make_the_household_an_error(admin, dev_db):
    apply_sheet(admin)
    from wedding_api import planning_settings
    with sa.create_engine(dev_db).begin() as conn:
        size_cap = planning_settings.size_cap(conn)
    extra = "".join(f"Rao family Mysuru,Extra {i},bride,,,,\n" for i in range(size_cap))

    batch = upload(admin, SHEET + extra).json()

    errors = rows(admin, batch["id"])["Rao family Mysuru"]["errors"]
    assert any(e["code"] == "household_full" for e in errors)


def test_a_change_made_in_the_app_between_preview_and_apply_is_refused_as_stale_and_writes_nothing(admin):
    apply_sheet(admin)
    edited = SHEET.replace("Iyer household,Gopal Iyer,groom,", "Iyer household,Gopal Iyer,groom,").replace("98450 12345", "98450 55555")
    edited += "Brand New Household,Nina New,bride,91111 22222,,,\n"
    batch = upload(admin, edited).json()
    rao = household(admin, "Rao family")
    changed = admin.patch(f"/api/households/{rao['id']}", json={"default_side": "groom"})
    assert changed.status_code == 200
    before = snapshot(admin)

    refused = admin.post(f"/api/imports/{batch['id']}/apply")

    assert refused.status_code == 409
    assert refused.json() == {"error": "stale_preview"}
    assert snapshot(admin) == before
    assert households(admin, "Brand New") == []
    assert admin.get(f"/api/imports/{batch['id']}").json()["status"] == "previewed"
    # Re-previewing (running the mapping again) recomputes it, and then Apply goes through.
    again = admin.post(
        f"/api/imports/{batch['id']}/mapping", data={"mapping": json.dumps(_template_mapping())},
        files={"file": ("sheet.csv", with_proposer(admin, edited).encode(), "text/csv")},
    )
    assert again.status_code == 200, again.text
    assert admin.post(f"/api/imports/{batch['id']}/apply").status_code == 200
    assert len(households(admin, "Brand New")) == 1


def _template_mapping():
    from wedding_api.import_mapper import ImportField, suggest_mapping
    return {f.value: i for f, i in suggest_mapping([*HEAD.split(","), "proposer", "status"]).items()}


def test_a_guest_added_in_the_app_or_a_household_created_with_the_same_name_makes_the_preview_stale(admin):
    apply_sheet(admin)
    batch = upload(admin, SHEET).json()
    rao = household(admin, "Rao family")
    assert admin.post(f"/api/households/{rao['id']}/guests", json={"name": "Late Arrival", "side": "bride"}).status_code == 201

    assert admin.post(f"/api/imports/{batch['id']}/apply").json() == {"error": "stale_preview"}

    fresh = upload(admin, SHEET).json()
    admin.post("/api/households", json={
        "name": "Iyer Household", "default_side": "groom", "guests": [{"name": "Z"}],
        "contacts": [{"kind": "email", "value": "gopal@example.test"}],
    })
    assert admin.post(f"/api/imports/{fresh['id']}/apply").json() == {"error": "stale_preview"}


def test_an_update_import_changes_only_the_households_its_preview_lists(admin):
    seed = snapshot(admin)
    apply_sheet(admin)
    after_first = snapshot(admin)
    apply_sheet(admin, SHEET.replace("98450 12345", "98450 55555"))
    after_second = snapshot(admin)

    untouched = {i: v for i, v in seed.items()}
    assert all(after_second[i] == v for i, v in untouched.items())
    rao_id = next(i for i, v in after_second.items() if v[0]["name"] == "Rao family Mysuru")
    iyer_id = next(i for i, v in after_second.items() if v[0]["name"] == "Iyer household")
    assert after_second[iyer_id] == after_first[iyer_id]
    assert after_second[rao_id] != after_first[rao_id]


# --- Past imports ---------------------------------------------------------------------------------


def test_past_imports_list_who_when_file_name_counts_and_status_and_each_admin_sees_only_their_own(admin, make_client):
    first = upload(admin, name="master-list.csv").json()["id"]
    admin.post(f"/api/imports/{first}/apply")
    other = make_client()
    sign_in_as(other, "admin-2")
    second = upload(other, HEAD + "\nSharma home,Ravi Sharma,groom,95555 00000,,,\n", name="x" * 200 + ".csv").json()["id"]
    other.post(f"/api/imports/{second}/cancel")
    boss = make_client()
    sign_in_as(boss, "super-admin")

    mine = admin.get("/api/imports")
    theirs = other.get("/api/imports")
    everyone = boss.get("/api/imports")

    assert mine.status_code == 200, mine.text
    batches = mine.json()["imports"]
    assert [b["id"] for b in batches] == [first]
    assert batches[0]["file_name"] == "master-list.csv"
    assert batches[0]["status"] == "applied"
    assert batches[0]["uploaded_by"]["name"]
    assert batches[0]["created_at"] and batches[0]["applied_at"]
    assert batches[0]["summary"]["households"]["create"] == 2
    assert [b["id"] for b in theirs.json()["imports"]] == [second]
    assert len(theirs.json()["imports"][0]["file_name"]) == 120
    assert theirs.json()["imports"][0]["status"] == "cancelled"
    assert {b["id"] for b in everyone.json()["imports"]} == {first, second}


def test_the_past_imports_list_holds_no_row_content(admin):
    batch = upload(admin).json()["id"]
    admin.post(f"/api/imports/{batch}/apply")

    text = admin.get("/api/imports").text

    for secret in ("Suresh", "Rao", "98450", "example.test"):
        assert secret not in text


def test_the_past_imports_route_is_refused_to_inviters_and_signed_out(client):
    assert client.get("/api/imports").status_code == 401
    sign_in_as(client, "inviter-1")
    refused = client.get("/api/imports")
    assert (refused.status_code, refused.json()) == (403, FORBIDDEN)


def test_re_previewing_a_stale_batch_recomputes_it_with_the_same_sheet_and_mapping(admin):
    apply_sheet(admin)
    batch = upload(admin, SHEET.replace("98450 12345", "98450 55555")).json()
    rao = household(admin, "Rao family")
    admin.patch(f"/api/households/{rao['id']}", json={"preferred_channel": "email"})
    assert admin.post(f"/api/imports/{batch['id']}/apply").json() == {"error": "stale_preview"}

    again = admin.post(f"/api/imports/{batch['id']}/mapping", json={"repeat": True})

    assert again.status_code == 200, again.text
    assert again.json()["status"] == "previewed"
    assert again.json()["summary"]["households"]["update"] == 1
    assert admin.post(f"/api/imports/{batch['id']}/apply").status_code == 200


def test_re_previewing_is_the_uploaders_alone_and_refused_once_applied(admin, make_client):
    batch = upload(admin).json()["id"]
    other = make_client()
    sign_in_as(other, "admin-2")
    boss = make_client()
    sign_in_as(boss, "super-admin")

    assert other.post(f"/api/imports/{batch}/mapping", json={"repeat": True}).status_code == 404
    assert boss.post(f"/api/imports/{batch}/mapping", json={"repeat": True}).status_code == 403
    admin.post(f"/api/imports/{batch}/apply")
    assert admin.post(f"/api/imports/{batch}/mapping", json={"repeat": True}).status_code == 409


# --- review fixes: the batch reference, the fingerprint's reach, minors, same name ------------------------------


def test_every_history_entry_apply_writes_names_the_batch_and_how_family_list(admin):
    batch = upload(admin).json()["id"]
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 200

    entries = admin.get(f"/api/households/{household(admin, 'Rao family')['id']}/history").json()["entries"]

    assert {e["action"] for e in entries} >= {"household_created", "guest_added", "contact_added"}
    assert all(e["how"] == "family_list" and e["changes"]["import_batch_id"] == {"old": None, "new": batch} for e in entries)

    # An Update batch marks only its own entries; the app's later edit carries no batch.
    second = upload(admin, SHEET.replace("98450 12345", "98450 55555")).json()["id"]
    admin.post(f"/api/imports/{second}/apply")
    rao = household(admin, "Rao family")
    admin.patch(f"/api/households/{rao['id']}", json={"preferred_channel": "email"})
    newest = admin.get(f"/api/households/{rao['id']}/history").json()["entries"]
    assert "import_batch_id" not in newest[0]["changes"]  # the app's edit
    assert [e["changes"]["import_batch_id"]["new"] for e in newest[1:] if e["action"] == "contact_added"][0] == second


def test_a_contact_edited_in_place_after_the_preview_makes_it_stale(admin, dev_db):
    apply_sheet(admin)
    batch = upload(admin, SHEET.replace("98450 12345", "98450 55555")).json()
    engine = sa.create_engine(dev_db)  # the admin URL: a DB-level edit, as nothing in the app edits a Contact in place
    with engine.begin() as conn:
        conn.execute(sa.text("UPDATE contacts SET apps = ARRAY['signal'] WHERE value = '+919845012345'"))
    engine.dispose()

    refused = admin.post(f"/api/imports/{batch['id']}/apply")

    assert (refused.status_code, refused.json()) == (409, {"error": "stale_preview"})


def test_another_household_taking_a_phone_the_sheet_uses_after_the_preview_makes_it_stale(admin):
    apply_sheet(admin)
    batch = upload(admin, SHEET + "Menon family,Ravi Menon,groom,97410 11111,,,\n").json()
    assert batch["summary"]["households"]["create"] == 1
    outsider = next(h for h in households(admin) if h["name"] not in ("Rao family Mysuru", "Iyer household", "Menon family"))  # not in the sheet
    assert admin.post(f"/api/households/{outsider['id']}/contacts", json={"kind": "phone", "value": "97410 11111"}).status_code == 201

    assert admin.post(f"/api/imports/{batch['id']}/apply").json() == {"error": "stale_preview"}


def test_a_same_named_household_sharing_no_contact_is_a_create_with_a_same_name_warning(admin):
    apply_sheet(admin)
    batch = upload(admin, "Household name,Guest name,Side,phone\nRao family Mysuru,Kavya Rao,bride,90000 11111\n").json()

    shown = rows(admin, batch["id"])["Rao family Mysuru"]

    assert shown["action"] == "create"
    assert [(w["code"], w["field"]) for w in shown["warnings"]] == [("same_name_exists", "household_name")]
    # A group that matches (shares a Contact) has no such warning, and a new name has none.
    other = rows(admin, upload(admin).json()["id"])
    assert all(h["warnings"] == [] for h in other.values())


def test_a_reupload_making_a_guest_who_owns_a_contact_a_minor_is_a_row_error_not_a_failed_apply(make_client):
    admin = make_client()
    sign_in_as(admin, "super-admin")  # ages need Enter RSVPs
    apply_sheet(admin)
    rao = household(admin, "Rao family")
    suresh = next(g for g in rao["guests"] if g["name"] == "Suresh Rao")
    phone = next(c for c in rao["contacts"] if c["kind"] == "phone")
    assert admin.patch(f"/api/households/{rao['id']}/guests/{suresh['id']}", json={"stated_age": 40}).status_code == 200
    assert admin.patch(f"/api/households/{rao['id']}/contacts/{phone['id']}", json={"owner_guest_id": suresh["id"]}).status_code == 200
    head = "Household name,Guest name,Side,phone,email,preferred language,diet,age\n"
    sheet = head + "Rao family Mysuru,Suresh Rao,bride,98450 12345,suresh@example.test,,veg,9\n"

    batch = upload(admin, sheet).json()

    assert batch["summary"]["households"]["error"] == 1
    errors = rows(admin, batch["id"])["Rao family Mysuru"]["errors"]
    assert [(e["field"], e["code"]) for e in errors] == [("age", "minor_cannot_own_contact")]
    assert admin.post(f"/api/imports/{batch['id']}/apply").status_code == 200  # the errored Household is skipped, nothing fails
    assert next(g for g in household(admin, "Rao family")["guests"] if g["name"] == "Suresh Rao")["stated_age"] == 40


def test_an_accepted_household_outside_the_uploaders_reach_is_never_matched_named_or_changed(client, make_client):
    """Spec 2.2's reach (the one access check) holds for imports: for a person whose reach is their Circle, a sheet row
    with the name and phone of somebody else's accepted Household is a new Household, and nothing says there is another."""
    boss = make_client()
    sign_in_as(boss, "super-admin")
    apply_sheet(boss)
    theirs = household(boss, "Rao family")
    before = (theirs, boss.get(f"/api/households/{theirs['id']}/history").json())
    person = next(p for p in boss.get("/api/people").json()["people"] if p["email"].startswith("inviter-1@"))["id"]
    assert boss.post(f"/api/access/people/{person}/grants", json={"permission": "import_households"}).status_code in (200, 201)
    sign_in_as(client, "inviter-1")

    batch = client.post(
        "/api/imports", files={"file": ("family.csv", with_proposer(client, SHEET, status="").encode(), "text/csv")}
    ).json()
    shown = rows(client, batch["id"])["Rao family Mysuru"]

    assert shown["action"] == "create" and "match" not in shown and shown["warnings"] == []
    assert theirs["id"] not in json.dumps(shown)
    assert client.post(f"/api/imports/{batch['id']}/apply").status_code == 200
    now = boss.get(f"/api/households/{theirs['id']}").json()
    assert (now, boss.get(f"/api/households/{theirs['id']}/history").json()) == before
