"""Bulk Import, the thin slice (Spec 2.3, #142): upload a template CSV, read the dry-run preview,
Apply or Cancel. Through the HTTP API against a real PostgreSQL with the seed wedding; Households are
read back through Spec 2.1's endpoints. Nothing here reads the import tables except to prove that
a preview leaves nothing behind."""

import csv
import io

import pytest

from conftest import query, roles_env  # noqa: F401
from staff_harness import client, clock, dev_db, make_client, outbox, seed_email, sign_in_as  # noqa: F401
from wedding_api.import_mapper import ImportField
from wedding_api.seed_data import KNOWN_SEED_GUEST, build_cast

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
HEADINGS = "Household name,Guest name,Side,phone,email"
SHEET = (
    HEADINGS + "\n"
    "Rao family Mysuru,Suresh Rao,bride,98450 12345,suresh@example.test\n"
    "Rao family Mysuru,Padma Rao,Bride,+91-98450-12345,\n"
    "Rao family Mysuru,Anil Rao,groom,,\n"
    "Iyer household,Gopal Iyer,Groom,09845099999,GOPAL@Example.test\n"
)
KNOWN_HOUSEHOLD = build_cast("standard").households[0]


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


def with_proposer(person, text, status="Accepted"):
    """The sheet with the proposer and status columns of #146 filled in: the person uploading, their Households accepted
    at once. These suites are about everything else; `test_import_proposers.py` is about those two columns."""
    if not isinstance(text, str) or not text.startswith("Household name,") or ",proposer" in text.split("\n", 1)[0]:
        return text
    rows = list(csv.reader(io.StringIO(text)))
    width, who = len(rows[0]), seed_email(getattr(person, "seed_key", "admin-1"))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([*rows[0], "proposer", "status"])
    for cells in rows[1:]:
        writer.writerow([*cells, *[""] * (width - len(cells)), who, status] if any(cells) else cells)
    return out.getvalue()


def upload(person, text=SHEET, name="family.csv", kind=None):
    text = with_proposer(person, text)
    data = text if isinstance(text, bytes) else text.encode()
    return person.post("/api/imports", files={"file": (name, data, "text/csv")}, data={"kind": kind} if kind else {})


def preview(person, batch, **params):
    return person.get(f"/api/imports/{batch}/preview", params=params)


def households(person, q=None):
    return person.get("/api/households", params={"q": q or "", "limit": 200}).json()["households"]


def test_an_admin_uploads_the_template_csv_and_sees_every_household_as_create_with_a_summary(admin):
    before = admin.get("/api/households", params={"limit": 200}).json()["total"]

    uploaded = upload(admin)

    assert uploaded.status_code == 201, uploaded.text
    body = uploaded.json()
    assert body["status"] == "previewed"
    assert body["summary"] == {"households": {"create": 2, "update": 0, "skip": 0, "error": 0}, "guests": 4, "guest_actions": {"create": 4, "update": 0, "skip": 0}}
    shown = preview(admin, body["id"])
    assert shown.status_code == 200
    page = shown.json()
    assert page["summary"] == body["summary"]
    assert page["total"] == 2
    rao = next(h for h in page["households"] if h["name"] == "Rao family Mysuru")
    assert rao["action"] == "create"
    assert rao["default_side"] == "bride"
    assert [(g["name"], g["side"], g["row"]) for g in rao["guests"]] == [
        ("Suresh Rao", "bride", 2), ("Padma Rao", "bride", 3), ("Anil Rao", "groom", 4),
    ]
    assert sorted((c["kind"], c["value"]) for c in rao["contacts"]) == [("email", "suresh@example.test"), ("phone", "+919845012345")]
    # A preview writes no Household.
    assert admin.get("/api/households", params={"limit": 200}).json()["total"] == before


def test_apply_creates_the_households_readable_through_the_households_endpoints(admin):
    batch = upload(admin).json()["id"]

    applied = admin.post(f"/api/imports/{batch}/apply")

    assert applied.status_code == 200, applied.text
    assert applied.json() == {"id": batch, "status": "applied", "households_created": 2, "households_proposed": 0, "households_updated": 0, "guests_created": 4, "guests_updated": 0}
    listing = households(admin, "Rao family")
    assert [h["name"] for h in listing] == ["Rao family Mysuru"]
    rao = admin.get(f"/api/households/{listing[0]['id']}").json()
    assert rao["default_side"] == "bride"
    assert [(g["name"], g["side"]) for g in rao["guests"]] == [("Anil Rao", "groom"), ("Padma Rao", "bride"), ("Suresh Rao", "bride")]
    assert sorted((c["kind"], c["value"]) for c in rao["contacts"]) == [("email", "suresh@example.test"), ("phone", "+919845012345")]
    iyer = admin.get(f"/api/households/{households(admin, 'Iyer')[0]['id']}").json()
    assert sorted((c["kind"], c["value"]) for c in iyer["contacts"]) == [("email", "gopal@example.test"), ("phone", "+919845099999")]
    history = admin.get(f"/api/households/{rao['id']}/history").json()["entries"]
    assert {e["how"] for e in history} == {"family_list"}
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "applied"


def test_a_batch_applies_once(admin):
    batch = upload(admin).json()["id"]
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 200

    again = admin.post(f"/api/imports/{batch}/apply")

    assert again.status_code == 409
    assert again.json() == {"error": "not_previewed", "status": "applied"}
    assert len(households(admin, "Rao family")) == 1
    assert preview(admin, batch).status_code == 409


def test_cancel_leaves_nothing_behind(admin, dev_db):
    before = admin.get("/api/households", params={"limit": 200}).json()["total"]
    batch = upload(admin).json()["id"]

    cancelled = admin.post(f"/api/imports/{batch}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json() == {"id": batch, "status": "cancelled"}
    assert admin.get("/api/households", params={"limit": 200}).json()["total"] == before
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 409
    assert query(dev_db, "SELECT count(*) FROM import_batch_rows") == [(0,)]


def test_preview_rows_are_deleted_on_apply_and_on_expiry_after_24_hours(admin, dev_db, clock):
    applied = upload(admin).json()["id"]
    left = upload(admin, SHEET.replace("Iyer", "Zzyzx")).json()["id"]
    assert query(dev_db, "SELECT count(*) FROM import_batch_rows") != [(0,)]

    admin.post(f"/api/imports/{applied}/apply")
    clock.advance(hours=23)
    assert preview(admin, left).status_code == 200
    clock.advance(hours=2)

    expired = preview(admin, left)

    assert expired.status_code == 409
    assert expired.json() == {"error": "not_previewed", "status": "expired"}
    assert admin.post(f"/api/imports/{left}/apply").status_code == 409
    assert query(dev_db, "SELECT count(*) FROM import_batch_rows") == [(0,)]
    assert admin.get(f"/api/imports/{left}").json()["status"] == "expired"
    assert len(households(admin, "Zzyzx")) == 0


def test_the_file_is_never_written_to_storage_and_the_batch_record_holds_no_names(admin, dev_db, tmp_path):
    batch = upload(admin).json()["id"]
    admin.post(f"/api/imports/{batch}/apply")

    stored = [p for p in (tmp_path / "fakes").rglob("*") if p.is_file()]
    assert not [p for p in stored if b"Suresh Rao" in p.read_bytes()]
    record = admin.get(f"/api/imports/{batch}").json()
    assert "Suresh" not in str(record) and "family.csv" not in str(record)
    assert set(record) == {"id", "status", "file_kind", "uploaded_by", "created_at", "applied_at", "summary"}
    assert record["file_kind"] == "csv"


def test_an_import_changes_only_the_households_its_preview_lists(admin):
    known = admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json()
    history = admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}/history").json()
    batch = upload(admin).json()["id"]

    admin.post(f"/api/imports/{batch}/apply")

    assert admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}").json() == known
    assert admin.get(f"/api/households/{KNOWN_HOUSEHOLD.id}/history").json() == history


def test_error_rows_are_listed_first_with_row_numbers_and_codes_and_are_never_applied(admin):
    sheet = (
        HEADINGS + "\n"
        "Good household,Asha Good,groom,98450 12345,\n"
        "Bad phone household,Bina Bad,groom,12345,\n"
        "Bad phone household,Chitra Bad,groom,,not-an-email\n"
        "Odd side household,Dev Odd,sideways,,\n"
        "No side household,Esha None,,,\n"
        ",Nameless Household,groom,,\n"
        "No guest household,,groom,,\n"
    )
    uploaded = upload(admin, sheet).json()

    assert uploaded["summary"] == {"households": {"create": 1, "update": 0, "skip": 0, "error": 5}, "guests": 1, "guest_actions": {"create": 1, "update": 0, "skip": 0}}
    page = preview(admin, uploaded["id"]).json()
    assert [h["action"] for h in page["households"]] == ["error"] * 5 + ["create"]
    errors = {h["name"]: h["errors"] for h in page["households"] if h["action"] == "error"}
    assert errors["Bad phone household"] == [
        {"row": 3, "field": "phone", "code": "invalid_phone"},
        {"row": 4, "field": "email", "code": "invalid_email"},
    ]
    assert errors["Odd side household"] == [{"row": 5, "field": "side", "code": "invalid_side"}]
    assert errors["No side household"] == [{"row": 6, "field": "side", "code": "required"}]
    assert errors[""] == [{"row": 7, "field": "household_name", "code": "required"}]
    assert errors["No guest household"] == [{"row": 8, "field": "guest_name", "code": "required"}]
    only_errors = preview(admin, uploaded["id"], action="error").json()
    assert only_errors["total"] == 5
    assert [h["name"] for h in preview(admin, uploaded["id"], action="create").json()["households"]] == ["Good household"]

    applied = admin.post(f"/api/imports/{uploaded['id']}/apply")

    assert applied.json()["households_created"] == 1
    assert [h["name"] for h in households(admin, "household")] == ["Good household"]


def test_a_household_over_the_size_cap_is_an_error_row_not_a_failed_apply(admin, dev_db):
    cap = admin.get("/api/planning-rules").json()["size_cap"]
    rows = "".join(f"Big family,Guest {i},groom,,\n" for i in range(cap + 1))

    uploaded = upload(admin, HEADINGS + "\n" + rows).json()

    assert uploaded["summary"]["households"]["error"] == 1
    error = preview(admin, uploaded["id"]).json()["households"][0]["errors"]
    assert error == [{"row": 2, "field": "guests", "code": "household_full"}]


def test_apply_is_all_or_nothing_when_a_household_cannot_be_written(admin, monkeypatch):
    from wedding_api.households import Invalid
    from wedding_api.planning import Planning

    batch = upload(admin).json()["id"]
    real, calls = Planning.propose_on, []

    def second_one_fails(self, conn, actor_id, proposer_id, body, *args, **kwargs):
        calls.append(body["name"])
        if len(calls) == 2:
            raise Invalid({"name": "required"})
        return real(self, conn, actor_id, proposer_id, body, *args, **kwargs)

    monkeypatch.setattr(Planning, "propose_on", second_one_fails)

    applied = admin.post(f"/api/imports/{batch}/apply")

    assert len(calls) == 2  # the first was written inside the transaction, then the second refused
    assert applied.status_code == 409
    assert applied.json() == {"error": "apply_failed"}
    assert households(admin, "Rao family") == [] and households(admin, "Iyer") == []
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "previewed"


def test_lowering_the_size_cap_after_the_preview_makes_it_stale_and_writes_nothing(admin, dev_db):
    batch = upload(admin).json()["id"]
    query(dev_db, "UPDATE planning_settings SET household_size_cap = 2")

    applied = admin.post(f"/api/imports/{batch}/apply")

    assert (applied.status_code, applied.json()) == (409, {"error": "stale_preview"})
    assert households(admin, "Rao family") == [] and households(admin, "Iyer") == []


@pytest.mark.parametrize(
    "text,code",
    [
        (b"\xff\xfe\x00bad", "not_utf8"),
        ("", "empty_file"),
        (HEADINGS + "\n", "no_rows"),
        (HEADINGS + "\n" + "A,B,groom,,\n" * 5001, "too_many_rows"),
        (",".join(f"c{i}" for i in range(61)) + "\n", "too_many_columns"),
    ],
)
def test_a_file_that_is_not_the_template_is_refused_with_a_reason_and_nothing_is_kept(admin, dev_db, text, code):
    refused = upload(admin, text)

    assert refused.status_code == 422
    assert refused.json() == {"error": "invalid_file", "reason": code}
    assert query(dev_db, "SELECT count(*) FROM import_batches") == [(0,)]


def test_a_csv_with_a_bom_and_semicolons_reads_like_the_template(admin):
    text = "\ufeff" + with_proposer(admin, SHEET).replace(",", ";")

    assert upload(admin, text).json()["summary"]["guests"] == 4


def test_the_template_is_the_headings_and_nothing_else(admin):
    template = admin.get("/api/imports/template.csv")

    assert template.status_code == 200
    assert template.headers["content-type"].startswith("text/csv")
    assert template.text.strip("\r\n").startswith(HEADINGS + ",")
    assert "Household name" in template.text and "\n" not in template.text.strip("\r\n")


def test_no_import_field_is_about_health():
    names = " ".join(f.value for f in ImportField).lower()
    assert not any(word in names for word in ("health", "medical", "condition", "allerg", "note"))


# --- who may import ----------------------------------------------------------------------------

ROUTES = [
    ("POST", "/api/imports"),
    ("GET", "/api/imports/{id}"),
    ("GET", "/api/imports/{id}/preview"),
    ("POST", "/api/imports/{id}/apply"),
    ("POST", "/api/imports/{id}/cancel"),
    ("GET", "/api/imports/template.csv"),
]


def call(person, method, path, batch="00000000-0000-0000-0000-000000000001"):
    url = path.replace("{id}", batch)
    if method == "POST" and path == "/api/imports":
        return upload(person)
    return person.request(method, url)


@pytest.mark.parametrize("who", ["inviter-1", "coordinator-1"])
@pytest.mark.parametrize("method,path", ROUTES)
def test_inviters_and_coordinators_get_the_fixed_403_on_every_import_route(client, who, method, path):
    sign_in_as(client, who)

    refused = call(client, method, path)

    assert refused.status_code == 403
    assert refused.json() == FORBIDDEN


@pytest.mark.parametrize("method,path", ROUTES)
def test_signed_out_gets_401_on_every_import_route(client, method, path):
    assert call(client, method, path).status_code == 401


def test_the_super_admin_grants_import_households_to_a_person_who_then_can_import(client, make_client):
    sign_in_as(client, "super-admin")
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")
    assert upload(inviter).status_code == 403
    people = client.get("/api/people").json()["people"]
    person = next(p for p in people if p["email"].startswith("inviter-1@"))["id"]

    granted = client.post(f"/api/access/people/{person}/grants", json={"permission": "import_households"})

    assert granted.status_code in (200, 201), granted.text
    assert upload(inviter).status_code == 201


def test_another_admin_gets_404_on_a_batch_that_is_not_theirs_and_it_stays_applicable_by_its_uploader(admin, make_client):
    batch = upload(admin).json()["id"]
    other = make_client()
    sign_in_as(other, "admin-2")

    assert other.get(f"/api/imports/{batch}").status_code == 404
    assert preview(other, batch).status_code == 404
    assert other.post(f"/api/imports/{batch}/apply").status_code == 404
    assert other.post(f"/api/imports/{batch}/cancel").status_code == 404
    assert other.get("/api/imports/not-a-uuid").status_code == 404
    assert households(other, "Rao family") == []
    assert admin.post(f"/api/imports/{batch}/apply").status_code == 200


def test_the_super_admin_reads_an_admins_batch_but_cannot_apply_or_cancel_it(admin, make_client):
    batch = upload(admin).json()["id"]
    boss = make_client()
    sign_in_as(boss, "super-admin")

    assert boss.get(f"/api/imports/{batch}").status_code == 200
    assert preview(boss, batch).status_code == 200
    applied = boss.post(f"/api/imports/{batch}/apply")
    cancelled = boss.post(f"/api/imports/{batch}/cancel")

    assert (applied.status_code, applied.json()) == (403, FORBIDDEN)
    assert (cancelled.status_code, cancelled.json()) == (403, FORBIDDEN)
    assert households(admin, "Rao family") == []
    assert admin.get(f"/api/imports/{batch}").json()["status"] == "previewed"


def test_the_super_admin_imports_like_an_admin(make_client):
    boss = make_client()
    sign_in_as(boss, "super-admin")

    batch = upload(boss).json()["id"]

    assert boss.post(f"/api/imports/{batch}/apply").status_code == 200


# --- logs ----------------------------------------------------------------------------------------


def test_logs_carry_the_batch_the_uploader_and_counts_but_never_a_name_phone_email_or_the_file_name(admin):
    from wedding_api import logs

    sheet = (
        HEADINGS + "\n"
        f"Testwani annex,{KNOWN_SEED_GUEST['name']},groom,{KNOWN_SEED_GUEST['phone']},{KNOWN_SEED_GUEST['email']}\n"
        "Testwani annex,Second Person,groom,,\n"
        f"Odd household,Third Person,groom,{KNOWN_SEED_GUEST['address']},\n"
    )
    with logs.capture() as lines:
        first = upload(admin, sheet, name="Priya Testwani guest list.csv").json()["id"]
        preview(admin, first)
        admin.post(f"/api/imports/{first}/apply")
        second = upload(admin, sheet.replace("annex", "annex two")).json()["id"]
        admin.post(f"/api/imports/{second}/cancel")
        upload(admin, "garbage," + KNOWN_SEED_GUEST["name"] + "\n1,2\n", name="Priya Testwani.csv")  # refused

    mine = [line for line in lines if line["event"].startswith("import ")]
    assert [line["event"] for line in mine] == ["import previewed", "import applied", "import previewed", "import cancelled"]
    previewed, applied = mine[0], mine[1]
    assert previewed["batch"] == first and previewed["kind"] == "csv" and previewed["households"] == 2 and previewed["guests"] == 2 and previewed["errors"] == 1
    assert applied["batch"] == first and applied["households"] == 1 and applied["by"] == previewed["by"]
    text = "\n".join(str(line) for line in lines)
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["address"], "guest list.csv", "Testwani"):
        assert secret not in text


def test_a_file_between_4_and_5_mb_is_refused_with_413_and_nothing_is_kept(admin, dev_db):
    over = "x" * (4 * 1024 * 1024 + 1)

    refused = upload(admin, over)

    assert refused.status_code == 413
    assert refused.json() == {"error": "file_too_large"}
    assert query(dev_db, "SELECT count(*) FROM import_batches") == [(0,)]


def test_a_file_just_under_4_mb_is_read(admin):
    filler = "x" * 100
    text = with_proposer(admin, SHEET) + "".join(f"# {filler}\n" for _ in range((4 * 1024 * 1024 - len(SHEET) - 1000) // 104))
    assert len(text) < 4 * 1024 * 1024

    response = upload(admin, text)

    assert response.status_code != 413
    assert response.json().get("reason") != "file_too_large"


def test_the_import_cap_is_the_shared_upload_cap():
    from wedding_api import import_sheet, uploads

    assert import_sheet.MAX_BYTES == uploads.MAX_UPLOAD_BYTES == 4 * 1024 * 1024
