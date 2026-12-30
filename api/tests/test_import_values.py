"""Bulk Import values (Spec 2.3, #143): every value is checked in the preview. Through the HTTP API
against a real PostgreSQL with the seed wedding; Households are read back through Spec 2.1's endpoints."""

import pytest

from conftest import query, roles_env  # noqa: F401
from staff_harness import no_enter_rsvps_by_default, client, clock, dev_db, make_client, outbox, seed_email, sign_in_as  # noqa: F401
from test_import_csv import with_proposer
from wedding_api.seed_data import KNOWN_SEED_GUEST

BASE = "Household name,Guest name,Side,phone,email"
FULL = (
    BASE + ",phone 2,phone 3,email 2,address,city,postal code,country,"
    "preferred channel,preferred language,diet,food needs,access needs,birth date,age"
)


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


@pytest.fixture
def boss(client):
    """The Super Admin, who holds Enter RSVPs; nobody else does by default, and ages need it (Spec 2.1)."""
    sign_in_as(client, "super-admin")
    return client


def upload(person, text, name="family.csv"):
    text = with_proposer(person, text)
    return person.post("/api/imports", files={"file": (name, text.encode(), "text/csv")})


def preview(person, batch, **params):
    return person.get(f"/api/imports/{batch}/preview", params=params).json()


def one(person, row, head=FULL):
    """Upload a one-row sheet and return its single planned Household."""
    uploaded = upload(person, head + "\n" + row + "\n")
    assert uploaded.status_code == 201, uploaded.text
    return preview(person, uploaded.json()["id"])["households"][0]


def row(name="Test family", guest="Asha Test", side="bride", **cells):
    keys = FULL.split(",")
    values = {"Household name": name, "Guest name": guest, "Side": side, **cells}
    return ",".join(values.get(k, "") for k in keys)


# --- phones and emails -------------------------------------------------------------------------

INDIAN_FORMATS = [
    "9845012345", "98450 12345", "98450-12345", "(98450) 12345", "098450 12345", "09845012345",
    "919845012345", "91 98450 12345", "+91 98450 12345", "+91-98450-12345", "0091 98450 12345", "98450.12345",
]


@pytest.mark.parametrize("typed", INDIAN_FORMATS)
def test_every_indian_phone_format_is_the_same_e164_number(admin, typed):
    planned = one(admin, row(phone=f'"{typed}"'))

    assert planned["action"] == "create", planned["errors"]
    assert [(c["kind"], c["value"]) for c in planned["contacts"]] == [("phone", "+919845012345")]


def test_a_foreign_number_with_its_country_code_is_kept(admin):
    planned = one(admin, row(phone="+1 (415) 555-0132"))

    assert [c["value"] for c in planned["contacts"]] == ["+14155550132"]


@pytest.mark.parametrize("typed", ["12345", "98450", "abcdefghij", "+91 12345", "+0 123456789"])
def test_an_invalid_phone_is_an_error_naming_the_row_and_field_but_not_the_value(admin, typed):
    planned = one(admin, row(phone=typed))

    assert planned["action"] == "error"
    assert planned["errors"] == [{"row": 2, "field": "phone", "code": "invalid_phone"}]
    assert typed not in str(planned["errors"])


def test_up_to_three_phones_and_two_emails_each_name_their_own_column_when_invalid(admin):
    planned = one(admin, row(phone="98450 12345", **{"phone 2": "98450 12346", "phone 3": "nope", "email": "A@Example.test", "email 2": "bad"}))

    assert planned["errors"] == [
        {"row": 2, "field": "email_2", "code": "invalid_email"},
        {"row": 2, "field": "phone_3", "code": "invalid_phone"},
    ]
    ok = one(admin, row(phone="98450 12345", **{"phone 2": "98450 12346", "phone 3": "98450 12347", "email": " A@Example.TEST ", "email 2": "b@example.test"}))
    assert [c["value"] for c in ok["contacts"]] == ["+919845012345", "+919845012346", "+919845012347", "a@example.test", "b@example.test"]


def test_repeats_within_one_household_collapse_into_one_contact(admin):
    sheet = (
        FULL + "\n"
        + row(guest="Asha", phone="98450 12345", email="a@example.test") + "\n"
        + row(guest="Bina", phone="+91-98450-12345", email="A@EXAMPLE.test", **{"phone 2": "09845012345"}) + "\n"
    )
    batch = upload(admin, sheet).json()["id"]

    planned = preview(admin, batch)["households"][0]

    assert sorted(c["value"] for c in planned["contacts"]) == ["+919845012345", "a@example.test"]
    admin.post(f"/api/imports/{batch}/apply")
    listing = admin.get("/api/households", params={"q": "Test family"}).json()["households"][0]
    contacts = admin.get(f"/api/households/{listing['id']}").json()["contacts"]
    assert sorted(c["value"] for c in contacts) == ["+919845012345", "a@example.test"]


def test_a_contact_shared_by_two_households_in_the_sheet_is_a_warning_not_an_error(admin):
    sheet = (
        FULL + "\n"
        + row(name="One", guest="A", phone="98450 12345") + "\n"
        + row(name="Two", guest="B", phone="+919845012345", email="two@example.test") + "\n"
        + row(name="Three", guest="C", email="TWO@example.test") + "\n"
    )
    uploaded = upload(admin, sheet).json()

    assert uploaded["summary"]["households"] == {"create": 3, "update": 0, "skip": 0, "error": 0}
    shown = {h["name"]: h["warnings"] for h in preview(admin, uploaded["id"])["households"]}
    assert shown["One"] == [{"row": 2, "field": "phone", "code": "shared_contact"}]
    assert shown["Two"] == [{"row": 3, "field": "phone", "code": "shared_contact"}, {"row": 3, "field": "email", "code": "shared_contact"}]
    assert shown["Three"] == [{"row": 4, "field": "email", "code": "shared_contact"}]
    assert admin.post(f"/api/imports/{uploaded['id']}/apply").json()["households_created"] == 3


# --- postal address ----------------------------------------------------------------------------


def test_a_postal_address_becomes_one_postal_contact_defaulting_to_india(admin):
    batch = upload(admin, FULL + "\n" + row(address='"12 Temple Rd\nVV Mohalla"', city="Mysuru", **{"postal code": "570 002"}) + "\n").json()["id"]

    planned = preview(admin, batch)["households"][0]
    (postal,) = planned["contacts"]
    assert {k: postal[k] for k in ("kind", "row", "address_lines", "city", "postal_code", "country")} == {
        "kind": "postal", "row": 2, "address_lines": "12 Temple Rd\nVV Mohalla", "city": "Mysuru", "postal_code": "570002", "country": "IN",
    }
    admin.post(f"/api/imports/{batch}/apply")
    listing = admin.get("/api/households", params={"q": "Test family"}).json()["households"][0]
    postal = [c for c in admin.get(f"/api/households/{listing['id']}").json()["contacts"] if c["kind"] == "postal"]
    assert [(c["city"], c["postal_code"], c["country"]) for c in postal] == [("Mysuru", "570002", "IN")]


@pytest.mark.parametrize(
    "cells,field,code",
    [
        ({"address": "12 Temple Rd", "city": "Mysuru"}, "postal_code", "invalid_pin"),
        ({"address": "12 Temple Rd", "postal code": "570002"}, "city", "required"),
        ({"city": "Mysuru", "postal code": "570002"}, "address", "required"),
        ({"address": "1 Rd", "city": "X", "postal code": "570002", "country": "ZZ"}, "country", "invalid_country"),
    ],
)
def test_an_incomplete_or_invalid_postal_address_is_an_error_on_the_field(admin, cells, field, code):
    planned = one(admin, row(**cells))

    assert planned["errors"] == [{"row": 2, "field": field, "code": code}]


# --- choices with synonyms ---------------------------------------------------------------------


def test_diet_food_needs_access_needs_channel_and_language_are_read_with_synonyms(admin):
    batch = upload(
        admin,
        FULL + "\n"
        + row(guest="Asha", diet="Vegetarian", **{"food needs": '"Sugar free, Low-salt"', "access needs": '"Wheel chair; ground floor"',
                                                   "preferred channel": "WhatsApp", "preferred language": "Kannada"}) + "\n"
        + row(guest="Bina", diet="non-veg") + "\n"
        + row(guest="Chitra", diet="JAIN", **{"food needs": "\"Sattvic, vegan\""}) + "\n"
        + row(guest="Dev") + "\n",
    ).json()["id"]

    planned = preview(admin, batch)["households"][0]
    guests = {g["name"]: g for g in planned["guests"]}
    assert (guests["Asha"]["diet"], guests["Asha"]["food_needs"], guests["Asha"]["access_needs"]) == ("veg", ["no_sugar", "low_salt"], ["wheelchair", "no_stairs"])
    assert guests["Bina"]["diet"] == "non_veg"
    assert (guests["Chitra"]["diet"], guests["Chitra"]["food_needs"]) == ("jain", ["satvik", "vegan"])
    assert (guests["Dev"]["diet"], guests["Dev"]["food_needs"], guests["Dev"]["access_needs"]) == (None, [], [])
    assert (planned["preferred_channel"], planned["preferred_language"]) == ("whatsapp", "kn")
    admin.post(f"/api/imports/{batch}/apply")
    listing = admin.get("/api/households", params={"q": "Test family"}).json()["households"][0]
    saved = admin.get(f"/api/households/{listing['id']}").json()
    assert (saved["preferred_channel"], saved["preferred_language"]) == ("whatsapp", "kn")
    asha = next(g for g in saved["guests"] if g["name"] == "Asha")
    assert (asha["diet"], asha["food_needs"], asha["access_needs"]) == ("veg", ["no_sugar", "low_salt"], ["wheelchair", "no_stairs"])


def test_blank_cells_take_the_household_defaults(admin):
    planned = one(admin, row())

    assert (planned["preferred_channel"], planned["preferred_language"]) == (None, "en")
    assert planned["guests"][0]["diet"] is None


@pytest.mark.parametrize(
    "cells,field,code",
    [
        ({"diet": "carnivore"}, "diet", "invalid_diet"),
        ({"food needs": "\"no sugar, keto\""}, "food_needs", "invalid_food_needs"),
        ({"access needs": "jetpack"}, "access_needs", "invalid_access_needs"),
        ({"preferred channel": "pigeon"}, "preferred_channel", "invalid_channel"),
        ({"preferred language": "klingon"}, "preferred_language", "invalid_language"),
    ],
)
def test_an_unknown_value_is_an_error_naming_the_allowed_ones(admin, cells, field, code):
    planned = one(admin, row(**cells))

    assert planned["action"] == "error"
    (error,) = planned["errors"]
    assert (error["row"], error["field"], error["code"]) == (2, field, code)
    assert error["allowed"] and all(isinstance(a, str) for a in error["allowed"])
    assert "keto" not in str(planned["errors"]) and list(cells.values())[0].strip(chr(34)) not in str(planned["errors"])


def test_conflicting_household_level_values_in_one_group_are_an_error(admin):
    sheet = (
        FULL + "\n"
        + row(guest="Asha", **{"preferred language": "Tamil", "preferred channel": "email"}) + "\n"
        + row(guest="Bina", **{"preferred language": "ta"}) + "\n"
        + row(guest="Chitra", **{"preferred language": "Hindi", "preferred channel": "signal"}) + "\n"
    )

    planned = one_sheet(admin, sheet)

    assert planned["action"] == "error"
    assert planned["errors"] == [
        {"row": 4, "field": "preferred_channel", "code": "conflicting_value"},
        {"row": 4, "field": "preferred_language", "code": "conflicting_value"},
    ]


def one_sheet(person, sheet):
    return preview(person, upload(person, sheet).json()["id"])["households"][0]


# --- birth date and age ------------------------------------------------------------------------


@pytest.mark.parametrize("typed", ["2010-03-15", "15/03/2010", "15-03-2010", "15.03.2010", "5/3/2010"])
def test_a_birth_date_in_day_month_year_or_iso_gives_the_age_group(boss, typed):
    planned = one(boss, row(**{"birth date": typed}))

    guest = planned["guests"][0]
    assert planned["action"] == "create", planned["errors"]
    assert guest["birth_date"] == ("2010-03-05" if typed == "5/3/2010" else "2010-03-15")
    assert guest["age_group"] in {"teen", "child"}


def test_an_age_in_whole_years_gives_the_age_group_and_a_blank_gives_none(boss):
    planned = one(boss, row(age="4"))

    guest = planned["guests"][0]
    assert (guest["stated_age"], guest["age_group"]) == (4, "infant")
    assert one(boss, row())["guests"][0]["age_group"] is None


def test_the_age_group_comes_from_spec_2_1_and_the_saved_guest_shows_it(boss):
    batch = upload(boss, FULL + "\n" + row(guest="Kid", age="7") + "\n" + row(guest="Grown", **{"birth date": "1980-01-02"}) + "\n").json()["id"]
    shown = {g["name"]: g["age_group"] for g in preview(boss, batch)["households"][0]["guests"]}

    boss.post(f"/api/imports/{batch}/apply")

    listing = boss.get("/api/households", params={"q": "Test family"}).json()["households"][0]
    saved = {g["name"]: g["age_group"] for g in boss.get(f"/api/households/{listing['id']}").json()["guests"]}
    assert saved == shown and shown["Grown"] == "adult"


@pytest.mark.parametrize(
    "cells,code",
    [
        ({"birth date": "31/02/2010"}, "invalid_birth_date"),
        ({"birth date": "March 2010"}, "invalid_birth_date"),
        ({"birth date": "15/03/10"}, "invalid_birth_date"),
        ({"birth date": "2999-01-01"}, "birth_date_in_future"),
        ({"birth date": "1800-01-01"}, "birth_date_too_old"),
        ({"age": "-1"}, "invalid_age"),
        ({"age": "4.5"}, "invalid_age"),
        ({"age": "200"}, "invalid_age"),
        ({"age": "4", "birth date": "2010-03-15"}, "age_and_birth_date"),
    ],
)
def test_a_bad_birth_date_or_age_is_an_error(boss, cells, code):
    planned = one(boss, row(**cells))

    assert planned["action"] == "error"
    assert [e["code"] for e in planned["errors"]] == [code]
    assert planned["errors"][0]["row"] == 2


def test_ages_need_enter_rsvps_so_without_it_the_row_is_an_error(client, make_client, dev_db):
    no_enter_rsvps_by_default(dev_db)
    sign_in_as(client, "super-admin")
    inviter = make_client()
    sign_in_as(inviter, "inviter-1")
    person = next(p for p in client.get("/api/people").json()["people"] if p["email"].startswith("inviter-1@"))["id"]
    client.post(f"/api/access/people/{person}/grants", json={"permission": "import_households"})

    head, own = FULL + ",proposer", seed_email("inviter-1")  # an Inviter imports proposals of their own: they accept nobody's
    planned = one(inviter, row(age="4", phone="98450 12345") + f",{own}", head)

    assert planned["errors"] == [{"row": 2, "field": "age", "code": "needs_enter_rsvps"}]
    assert one(inviter, row(phone="98450 12345") + f",{own}", head)["action"] == "create"


# --- size cap, error rows and the rest ---------------------------------------------------------


def test_error_rows_are_left_out_and_the_rest_apply_with_every_value_checked(admin):
    sheet = (
        FULL + "\n"
        + row(name="Good", guest="Asha", phone="98450 12345") + "\n"
        + row(name="Bad diet", guest="Bina", diet="carnivore") + "\n"
        + row(name="Good two", guest="Chitra", diet="veg") + "\n"
    )
    uploaded = upload(admin, sheet).json()

    assert uploaded["summary"]["households"] == {"create": 2, "update": 0, "skip": 0, "error": 1}
    page = preview(admin, uploaded["id"])
    assert [h["action"] for h in page["households"]] == ["error", "create", "create"]
    assert admin.post(f"/api/imports/{uploaded['id']}/apply").json()["households_created"] == 2
    assert [h["name"] for h in admin.get("/api/households", params={"q": "Bad diet"}).json()["households"]] == []


def test_the_size_cap_still_makes_the_household_an_error_with_values_present(admin):
    cap = admin.get("/api/planning-rules").json()["size_cap"]
    rows = "".join(row(name="Big", guest=f"G{i}", diet="veg") + "\n" for i in range(cap + 1))

    planned = one_sheet(admin, FULL + "\n" + rows)

    assert planned["errors"] == [{"row": 2, "field": "guests", "code": "household_full"}]


def test_the_template_lists_every_column_and_a_sheet_may_leave_the_optional_ones_out(admin):
    template = admin.get("/api/imports/template.csv").text.strip("\r\n")

    assert [h.lower() for h in template.split(",")] == [h.lower() for h in FULL.split(",")] + ["proposer", "status"]
    assert upload(admin, BASE + "\nA family,Asha,bride,,\n").status_code == 201
    assert upload(admin, FULL + "\n" + row() + "\n").status_code == 201


def test_cell_values_never_appear_in_log_lines(admin):
    from wedding_api import logs

    sheet = (
        FULL + "\n"
        + row(name="Testwani annex", guest=KNOWN_SEED_GUEST["name"], phone=KNOWN_SEED_GUEST["phone"], email=KNOWN_SEED_GUEST["email"],
              address=f'"{KNOWN_SEED_GUEST["address"]}"', city="Mysuru", **{"postal code": "570002", "birth date": "1980-01-02", "food needs": "ZzUnknownFood"}) + "\n"
        + row(name="Other", guest="Second Person", phone="not a phone zzz", diet="zzdiet") + "\n"
    )
    with logs.capture() as lines:
        batch = upload(admin, sheet).json()["id"]
        preview(admin, batch)
        admin.post(f"/api/imports/{batch}/apply")

    text = "\n".join(str(line) for line in lines)
    for secret in (KNOWN_SEED_GUEST["name"], KNOWN_SEED_GUEST["phone"], KNOWN_SEED_GUEST["email"], KNOWN_SEED_GUEST["address"],
                   "Testwani", "ZzUnknownFood", "zzdiet", "not a phone zzz", "570002"):
        assert secret not in text


def test_another_admin_cannot_read_the_values_of_a_batch_that_is_not_theirs(admin, make_client):
    batch = upload(admin, FULL + "\n" + row(phone="98450 12345") + "\n").json()["id"]
    other = make_client()
    sign_in_as(other, "admin-2")

    assert other.get(f"/api/imports/{batch}/preview").status_code == 404
    assert other.get(f"/api/imports/{batch}/preview", params={"action": "error"}).status_code == 404
    assert other.post(f"/api/imports/{batch}/apply").status_code == 404
