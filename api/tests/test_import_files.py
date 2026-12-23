"""Bulk Import, Excel files and column mapping (Spec 2.3, #144): through the HTTP API against the seed
wedding. Workbooks are built here with openpyxl; Households are read back through Spec 2.1's endpoints."""

import datetime
import io
import json
import re
import zipfile

import openpyxl
import pytest

from conftest import query, roles_env  # noqa: F401
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.import_mapper import ImportField, suggest_mapping

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ME = "admin-1@seed.invalid"
HEADINGS = ["Family", "Name", "Mobile", "E-mail", "Side of family", "Health", "Proposed by", "Status"]
ROWS = [
    ["Rao family Mysuru", "Suresh Rao", "98450 12345", "suresh@example.test", "Bride's side", "Diabetic, insulin", ME, "Accepted"],
    ["Rao family Mysuru", "Padma Rao", "", "", "bride", "Asthma", ME, "Accepted"],
    ["Iyer household", "Gopal Iyer", "09845099999", "", "groom", "", ME, "Accepted"],
]
MAPPING = {"household_name": 0, "guest_name": 1, "phone": 2, "email": 3, "side": 4, "proposer": 6, "status": 7}


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def workbook(sheets, hidden=(), cached=None):
    """sheets: {name: [[cell, ...], ...]} -> .xlsx bytes. `cached` = {(sheet, cell): value} injects cached
    values into formula cells, as Excel saves them."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
        if name in hidden:
            ws.sheet_state = "hidden"
    out = io.BytesIO()
    wb.save(out)
    data = out.getvalue()
    if cached:
        src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                body = src.read(info.filename)
                for (sheet, ref), value in cached.items():
                    if info.filename == f"xl/worksheets/sheet{list(sheets).index(sheet) + 1}.xml":
                        body = re.sub(rf'(<c r="{ref}"[^>]*><f>[^<]*</f>)<v ?/>', rf"\g<1><v>{value}</v>", body.decode()).encode()
                dst.writestr(info, body)
        data = out.getvalue()
    return data


SENT: dict[str, bytes] = {}  # batch id -> the bytes uploaded for it: the mapping step sends the file again


def upload(person, data, name="family.xlsx", kind=None):
    if isinstance(data, str):
        data = data.encode()
    response = person.post("/api/imports", files={"file": (name, data, XLSX)}, data={"kind": kind} if kind else {})
    if response.status_code == 201:
        SENT[response.json()["id"]] = data
    return response


def map_sheet(person, batch, mapping=None, sheet=None, data=None):
    form = {"mapping": json.dumps(MAPPING if mapping is None else mapping)}
    if sheet is not None:
        form["sheet"] = sheet
    return person.post(
        f"/api/imports/{batch}/mapping", data=form, files={"file": ("family.xlsx", SENT[batch] if data is None else data, XLSX)}
    )


def households(person, q):
    return person.get("/api/households", params={"q": q, "limit": 200}).json()["households"]


FAMILY = workbook({"Groom": [HEADINGS, *ROWS], "Bride": [HEADINGS, ["Nair family", "Latha Nair", "9845011111", "", "bride", "", ME, "Accepted"]]})


# --- Excel: sheets, dates, formulas ------------------------------------------------------------


def test_a_workbook_with_two_sheets_lists_them_and_the_chosen_sheet_is_previewed(admin):
    uploaded = upload(admin, FAMILY)

    assert uploaded.status_code == 201, uploaded.text
    body = uploaded.json()
    assert body["status"] == "uploaded" and body["file_kind"] == "xlsx"
    assert [(s["name"], s["hidden"], s["rows"]) for s in body["sheets"]] == [("Groom", False, 3), ("Bride", False, 1)]
    assert body["sheets"][0]["headings"] == HEADINGS

    mapped = map_sheet(admin, body["id"], sheet="Bride")

    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["status"] == "previewed"
    assert mapped.json()["summary"] == {"households": {"create": 1, "update": 0, "skip": 0, "error": 0}, "guests": 1, "guest_actions": {"create": 1, "update": 0, "skip": 0}}
    shown = admin.get(f"/api/imports/{body['id']}/preview").json()
    assert [h["name"] for h in shown["households"]] == ["Nair family"]


def test_a_hidden_sheet_is_listed_and_marked_hidden(admin):
    data = workbook({"Visible": [HEADINGS, ROWS[0]], "Old list": [HEADINGS, ROWS[2]]}, hidden=("Old list",))

    sheets = upload(admin, data).json()["sheets"]

    assert [(s["name"], s["hidden"]) for s in sheets] == [("Visible", False), ("Old list", True)]


def test_a_sheet_must_be_chosen_when_there_are_several(admin):
    batch = upload(admin, FAMILY).json()["id"]

    refused = map_sheet(admin, batch)

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", "fields": {"sheet": "required"}}
    assert map_sheet(admin, batch, sheet="Nope").json() == {"error": "invalid_request", "fields": {"sheet": "unknown_sheet"}}


def test_excel_dates_read_as_dates_and_numbers_typed_as_numbers_keep_their_digits(admin):
    data = workbook({"S": [["Family", "Name", "Mobile", "Joined", "Proposer"], ["Rao", "Suresh", 9845012345, datetime.date(2026, 3, 9), ME]]})
    batch = upload(admin, data).json()
    assert batch["sheets"][0]["sample"][0] == ["Rao", "Suresh", "9845012345", "2026-03-09", ME]
    mapping = {"household_name": 0, "guest_name": 1, "phone": 2, "proposer": 4}

    shown = map_sheet(admin, batch["id"], mapping)

    assert shown.status_code == 200, shown.text
    assert shown.json()["summary"]["households"]["error"] == 1  # no Side in the sheet: a row error, not a refusal
    page = admin.get(f"/api/imports/{batch['id']}/preview").json()["households"][0]
    assert [c["value"] for c in page["contacts"]] == ["+919845012345"]


def test_a_formula_cell_gives_its_cached_value_and_is_never_evaluated(admin):
    sheet = [["Family", "Name", "Mobile", "Side"], ["Rao", "Suresh", "=1+1", "bride"]]
    data = workbook({"S": sheet}, cached={("S", "C2"): 9845012345})
    batch = upload(admin, data).json()
    assert batch["sheets"][0]["sample"][0][2] == "9845012345"

    # A formula that was never calculated has no cached value: the cell is blank, not "2".
    blank = upload(admin, workbook({"S": sheet})).json()
    assert blank["sheets"][0]["sample"][0][2] == ""


# --- the mapping step --------------------------------------------------------------------------


def test_the_mapping_is_suggested_from_english_synonyms_and_a_health_column_gets_none(admin):
    sheet = upload(admin, FAMILY).json()["sheets"][0]

    assert sheet["suggested"] == MAPPING
    assert sheet["from_saved"] is False
    assert 5 not in sheet["suggested"].values()  # "Health"


@pytest.mark.parametrize("heading", ["Health", "Medical", "Health notes", "Medical conditions", "Allergies", "Disability"])
def test_no_heading_about_health_is_ever_suggested_a_field(heading):
    assert suggest_mapping(["Family", "Name", heading]) == {ImportField.HOUSEHOLD_NAME: 0, ImportField.GUEST_NAME: 1}


def test_suggestions_ignore_capitals_punctuation_and_extra_spaces_and_use_each_column_once():
    found = suggest_mapping(["  HOUSEHOLD  name ", "guest-name", "Mobile No.", "E mail", "Bride/Groom", "Name"])
    assert found == {
        ImportField.HOUSEHOLD_NAME: 0, ImportField.GUEST_NAME: 1, ImportField.PHONE: 2, ImportField.EMAIL: 3, ImportField.SIDE: 4,
    }


def test_the_field_list_offered_has_no_health_field_and_marks_the_required_ones(admin):
    fields = upload(admin, FAMILY).json()["fields"]

    keys = [f["key"] for f in fields]
    assert not any(w in " ".join(keys + [f["label"] for f in fields]).lower() for w in ("health", "medical", "condition", "allerg", "illness"))
    assert [f["key"] for f in fields if f["required"]] == ["household_name", "guest_name", "proposer"]


def test_the_admin_can_correct_the_mapping_or_ignore_a_column_and_unmapped_columns_are_never_stored(admin, dev_db):
    batch = upload(admin, FAMILY).json()["id"]
    swapped = {"household_name": 1, "guest_name": 0, "side": 4, "proposer": 6, "status": 7}  # phone and email left out (ignored), and a wrong choice on purpose

    shown = map_sheet(admin, batch, swapped, sheet="Groom")

    assert shown.status_code == 200
    page = admin.get(f"/api/imports/{batch}/preview").json()
    assert sorted(h["name"] for h in page["households"]) == ["Gopal Iyer", "Padma Rao", "Suresh Rao"]
    assert all(h["contacts"] == [] for h in page["households"])
    # A DB-level check: nothing of an unmapped column (phones here, the Health column) is in any import table.
    for table in ("import_batches", "import_batch_rows", "import_batch_sheets", "import_mappings"):
        stored = json.dumps(query(dev_db, f"SELECT t.* FROM {table} t"), default=str)
        assert "98450" not in stored and "Diabetic" not in stored and "insulin" not in stored and "Asthma" not in stored, table


def test_uploading_stores_only_sheet_metadata_never_a_cell_and_never_a_health_sample(admin, dev_db):
    body = upload(admin, FAMILY).json()

    stored = json.dumps(query(dev_db, "SELECT t.* FROM import_batch_sheets t"), default=str)
    for value in ("Suresh", "Padma", "98450", "Diabetic", "Asthma", "Gopal", "Latha"):
        assert value not in stored
    assert query(dev_db, "SELECT count(*) FROM import_batch_sheets WHERE cells <> CAST('[]' AS jsonb)") == [(0,)]
    sample = body["sheets"][0]["sample"]
    assert sample[0][1] == "Suresh Rao" and all(row[5] == "" for row in sample)  # the Health column's sample is blank
    assert "Diabetic" not in json.dumps(body)
    # The record read later carries no sample at all (the cells are not kept).
    assert all(s["sample"] == [] for s in admin.get(f"/api/imports/{body['id']}").json()["sheets"])


def test_the_mapping_step_refuses_a_different_file_than_the_one_uploaded(admin, dev_db):
    batch = upload(admin, FAMILY).json()["id"]
    other = workbook({"Groom": [HEADINGS, ["Someone Else family", "Someone Else", "", "", "bride", "", ME, "Accepted"]]})

    refused = map_sheet(admin, batch, sheet="Groom", data=other)

    assert (refused.status_code, refused.json()) == (422, {"error": "invalid_file", "reason": "different_file"})
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "uploaded"
    assert map_sheet(admin, batch, sheet="Groom").status_code == 200


def test_the_mapping_step_needs_the_file(admin):
    batch = upload(admin, FAMILY).json()["id"]

    refused = admin.post(f"/api/imports/{batch}/mapping", data={"mapping": json.dumps(MAPPING), "sheet": "Groom"})

    assert refused.status_code == 422


def test_household_name_guest_name_and_proposer_must_be_mapped(admin):
    batch = upload(admin, FAMILY).json()["id"]

    refused = map_sheet(admin, batch, {"phone": 2}, sheet="Groom")

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", "fields": {"household_name": "not_mapped", "guest_name": "not_mapped", "proposer": "not_mapped"}}
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "uploaded"


@pytest.mark.parametrize(
    "mapping,fields",
    [
        ({**MAPPING, "health_note": 5}, {"health_note": "unknown_field"}),
        ({**MAPPING, "phone": 99}, {"phone": "invalid_column"}),
        ({**MAPPING, "phone": 1}, {"phone": "column_used_twice"}),
        ({**MAPPING, "phone": "two"}, {"phone": "invalid_column"}),
    ],
)
def test_a_mapping_naming_an_unknown_field_or_a_bad_column_is_refused(admin, mapping, fields):
    batch = upload(admin, FAMILY).json()["id"]

    refused = map_sheet(admin, batch, mapping, sheet="Groom")

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_request", "fields": fields}


def test_a_health_column_never_reaches_any_response_after_apply(admin):
    batch = upload(admin, FAMILY).json()["id"]
    map_sheet(admin, batch, sheet="Groom")
    seen = [admin.get(f"/api/imports/{batch}/preview").text, admin.post(f"/api/imports/{batch}/apply").text, admin.get(f"/api/imports/{batch}").text]
    for h in households(admin, "Rao family") + households(admin, "Iyer"):
        seen.append(json.dumps(h))
        seen.append(admin.get(f"/api/households/{h['id']}").text)
        seen.append(admin.get(f"/api/households/{h['id']}/history").text)

    everything = " ".join(seen).lower()
    assert "diabetic" not in everything and "insulin" not in everything and "asthma" not in everything
    assert "suresh rao" in everything  # the mapped columns did arrive


def test_the_mapping_is_remembered_per_uploader_by_the_exact_set_of_headings(admin, make_client):
    first = upload(admin, FAMILY).json()["id"]
    custom = {"household_name": 1, "guest_name": 0, "side": 4, "proposer": 6, "status": 7}
    map_sheet(admin, first, custom, sheet="Groom")

    again = upload(admin, FAMILY).json()["sheets"][0]
    assert again["from_saved"] is True and again["suggested"] == custom

    # The same headings in another order are the same set: the mapping follows the headings, not the positions.
    shuffled = workbook({"S": [list(reversed(HEADINGS)), list(reversed(ROWS[0]))]})
    sheet = upload(admin, shuffled).json()["sheets"][0]
    assert sheet["from_saved"] is True and sheet["suggested"] == {"household_name": 6, "guest_name": 7, "side": 3, "proposer": 1, "status": 0}

    # A different set of headings, and a different person, get the plain suggestions.
    other_headings = workbook({"S": [[*HEADINGS, "Extra"], [*ROWS[0], ""]]})
    assert upload(admin, other_headings).json()["sheets"][0]["from_saved"] is False
    other = make_client()
    sign_in_as(other, "admin-2")
    assert upload(other, FAMILY).json()["sheets"][0]["from_saved"] is False


def test_a_sheet_in_the_templates_own_headings_goes_straight_to_the_preview(admin):
    text = f"Household name,Guest name,Side,phone,email,proposer\nRao,Suresh,bride,98450 12345,,{ME}\n"

    body = upload(admin, text, name="t.csv").json()

    assert body["status"] == "previewed" and body["summary"]["guests"] == 1


def test_a_csv_with_other_headings_goes_through_the_mapping_step_too(admin):
    text = f"\ufeffFamily;Name;Mobile;Side;Invited by\nRao;Suresh;98450 12345;bride;{ME}\n"

    body = upload(admin, text, name="t.csv").json()

    assert body["status"] == "uploaded"
    assert body["sheets"][0]["suggested"] == {"household_name": 0, "guest_name": 1, "phone": 2, "side": 3, "proposer": 4}
    assert map_sheet(admin, body["id"], body["sheets"][0]["suggested"]).json()["summary"]["guests"] == 1


def test_the_mapping_can_be_changed_again_from_the_preview(admin):
    batch = upload(admin, FAMILY).json()["id"]
    map_sheet(admin, batch, sheet="Groom")

    again = map_sheet(admin, batch, {"household_name": 1, "guest_name": 0, "side": 4, "proposer": 6, "status": 7}, sheet="Bride")

    assert again.status_code == 200
    assert admin.get(f"/api/imports/{batch}/preview").json()["total"] == 1
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 200


def test_a_batch_that_was_applied_cannot_be_mapped_again(admin):
    batch = upload(admin, FAMILY).json()["id"]
    map_sheet(admin, batch, sheet="Groom")
    admin.post(f"/api/imports/{batch}/apply")

    refused = map_sheet(admin, batch, sheet="Groom")

    assert refused.status_code == 409 and refused.json() == {"error": "not_previewed", "status": "applied"}


def test_raw_sheets_are_deleted_on_apply_cancel_and_expiry_and_hold_nothing_after(admin, dev_db, clock):
    applied, cancelled, left = (upload(admin, FAMILY).json()["id"] for _ in range(3))
    assert query(dev_db, "SELECT count(*) FROM import_batch_sheets") == [(3 * 2,)]
    map_sheet(admin, applied, sheet="Groom")
    admin.post(f"/api/imports/{applied}/apply")
    admin.post(f"/api/imports/{cancelled}/cancel")
    assert query(dev_db, "SELECT count(*) FROM import_batch_sheets") == [(2,)]
    clock.advance(hours=25)

    assert admin.get(f"/api/imports/{left}").json()["status"] == "expired"
    assert query(dev_db, "SELECT count(*) FROM import_batch_sheets") == [(0,)]
    assert query(dev_db, "SELECT count(*) FROM import_batches WHERE mapped IS NOT NULL") == [(0,)]


# --- refused files -----------------------------------------------------------------------------


def with_extra(data, name, body=b"x"):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        dst.writestr(name, body)
    return out.getvalue()


def test_xlsm_xls_password_protected_and_macro_files_are_refused_with_a_reason(admin, dev_db):
    ole = bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 600
    cases = [
        (upload(admin, FAMILY, name="family.xlsm"), "macro_enabled"),
        (upload(admin, with_extra(FAMILY, "xl/vbaProject.bin"), name="family.xlsx"), "macro_enabled"),
        (upload(admin, ole, name="family.xls"), "old_excel_format"),
        (upload(admin, ole, name="family.xlsx"), "password_protected"),
        (upload(admin, b"PK\x03\x04 not a zip", name="family.xlsx"), "not_a_sheet"),
    ]
    for response, reason in cases:
        assert response.status_code == 422, response.text
        assert response.json() == {"error": "invalid_file", "reason": reason}
    assert query(dev_db, "SELECT count(*) FROM import_batches") == [(0,)]


def test_a_zip_that_expands_past_50_mb_is_refused_before_it_is_opened(admin):
    bomb = with_extra(FAMILY, "xl/worksheets/sheet9.xml", b"0" * (51 * 1024 * 1024))
    assert len(bomb) < 4 * 1024 * 1024

    refused = upload(admin, bomb)

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_file", "reason": "file_expands_too_much"}


def test_an_encrypted_zip_member_means_a_password_protected_file(admin):
    data = bytearray(FAMILY)
    # Set the "encrypted" flag (bit 0) in every central directory entry.
    start = 0
    while (at := data.find(b"PK\x01\x02", start)) != -1:
        data[at + 8] |= 1
        start = at + 4

    refused = upload(admin, bytes(data))

    assert refused.json() == {"error": "invalid_file", "reason": "password_protected"}


def test_an_over_size_workbook_is_refused(admin):
    refused = upload(admin, b"PK\x03\x04" + b"0" * (4 * 1024 * 1024 + 1))
    assert refused.status_code == 413
    assert refused.json() == {"error": "file_too_large"}


def test_the_mapping_step_refuses_an_over_size_file_too(admin):
    batch = upload(admin, FAMILY).json()["id"]
    refused = map_sheet(admin, batch, sheet="Groom", data=b"PK\x03\x04" + b"0" * (4 * 1024 * 1024 + 1))
    assert refused.status_code == 413
    assert refused.json() == {"error": "file_too_large"}


def test_a_workbook_with_over_5000_rows_or_60_columns_is_refused(admin):
    many_rows = workbook({"S": [HEADINGS, *([ROWS[0]] * 5001)]})
    many_columns = workbook({"S": [[f"c{i}" for i in range(61)], ["x"] * 61]})

    assert upload(admin, many_rows).json() == {"error": "invalid_file", "reason": "too_many_rows"}
    assert upload(admin, many_columns).json() == {"error": "invalid_file", "reason": "too_many_columns"}


def test_an_empty_workbook_is_refused(admin):
    refused = upload(admin, workbook({"S": []}))
    assert refused.json() == {"error": "invalid_file", "reason": "no_rows"}


def test_only_the_oversize_sheet_is_a_problem_when_another_sheet_is_fine(admin):
    data = workbook({"Big": [HEADINGS, *([ROWS[0]] * 5001)], "Small": [HEADINGS, ROWS[2]]})

    body = upload(admin, data).json()

    assert [(s["name"], s.get("problem")) for s in body["sheets"]] == [("Big", "too_many_rows"), ("Small", None)]
    assert map_sheet(admin, body["id"], sheet="Big").json() == {"error": "invalid_file", "reason": "too_many_rows"}
    assert map_sheet(admin, body["id"], sheet="Small").status_code == 200


# --- access ------------------------------------------------------------------------------------


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1"])
def test_inviters_and_coordinators_get_the_fixed_403_on_the_mapping_route(client, who):
    sign_in_as(client, who)
    refused = client.post("/api/imports/00000000-0000-0000-0000-000000000001/mapping", json={"mapping": MAPPING})
    assert (refused.status_code, refused.json()) == (403, FORBIDDEN)


def test_signed_out_gets_401_on_the_mapping_route(client):
    assert client.post("/api/imports/00000000-0000-0000-0000-000000000001/mapping", json={"mapping": MAPPING}).status_code == 401


def test_another_admin_gets_404_and_cannot_read_or_change_my_batch_or_its_mapping(admin, make_client):
    batch = upload(admin, FAMILY).json()["id"]
    other = make_client()
    sign_in_as(other, "admin-2")

    assert map_sheet(other, batch, sheet="Groom").status_code == 404
    assert other.get(f"/api/imports/{batch}").status_code == 404
    assert other.post(f"/api/imports/not-a-uuid/mapping", json={"mapping": MAPPING}).status_code == 404
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "uploaded"
    # And the other person's mapping never becomes a suggestion for me.
    map_sheet(other, upload(other, FAMILY).json()["id"], {"household_name": 1, "guest_name": 0, "side": 4, "proposer": 6, "status": 7}, sheet="Groom")
    assert upload(admin, FAMILY).json()["sheets"][0]["from_saved"] is False


def test_the_super_admin_reads_an_admins_uploaded_batch_but_cannot_map_it(admin, make_client):
    batch = upload(admin, FAMILY).json()["id"]
    boss = make_client()
    sign_in_as(boss, "super-admin")

    assert boss.get(f"/api/imports/{batch}").status_code == 200
    refused = map_sheet(boss, batch, sheet="Groom")

    assert (refused.status_code, refused.json()) == (403, FORBIDDEN)


def test_an_uploaded_batch_has_no_preview_yet(admin):
    batch = upload(admin, FAMILY).json()["id"]
    refused = admin.get(f"/api/imports/{batch}/preview")
    assert refused.status_code == 409 and refused.json() == {"error": "not_previewed", "status": "uploaded"}
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 409
    assert admin.post(f"/api/imports/{batch}/cancel").status_code == 200


def test_logs_carry_no_file_name_heading_or_cell_value(admin):
    from wedding_api import logs

    with logs.capture() as lines:
        batch = upload(admin, FAMILY, name="secret-family-list.xlsx").json()["id"]
        map_sheet(admin, batch, sheet="Groom")

    assert [line["event"] for line in lines if line["event"].startswith("import ")] == ["import previewed"]
    text = "\n".join(str(line) for line in lines).lower()
    for secret in ("secret-family-list", "health", "suresh", "98450", "groom", "mobile"):
        assert secret not in text


def test_the_workbook_reader_runs_with_defusedxml_so_an_xml_bomb_or_external_entity_is_refused():
    import openpyxl.xml

    assert openpyxl.xml.DEFUSEDXML is True
