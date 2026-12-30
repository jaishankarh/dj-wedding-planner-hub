"""Sealed Health Note storage (Spec 2.4, #147): the Health Notes module is the only code that
touches Health Note data. Notes are sealed with the sealed data provider (purpose `health_notes`,
bound to the Guest), stored with their Consent, opened only by a call that writes a Health Note
view, and deleted when their Guest (or Household) is removed.

No endpoint exists yet (#150 and #153 add them), so these tests call the module against a real
PostgreSQL with the seed wedding and the fake sealer. The one ciphertext test reads the table's
raw contents, as the spec allows."""

import pathlib
import re
import uuid

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import health_notes as hn
from wedding_api.db import create_engine
from wedding_api.providers import SealRefused
from wedding_api.providers.registry import build_providers
from wedding_api.seed_data import build_cast, staff_id
from wedding_api.seed_health_notes import NOTES as SEED_NOTES
from wedding_api.settings import load_settings

from conftest import query, role_url

MARKER = "zz-health-marker-7f3a"  # unique text: found anywhere means the note leaked
CAST = build_cast("standard")
HOUSEHOLD = CAST.households[0]
GUEST = HOUSEHOLD.guests[0]
OTHER_GUEST = CAST.households[1].guests[0]
ADMIN = staff_id("admin-1")
SUPER_ADMIN = staff_id("super-admin")


@pytest.fixture
def notes(dev_db, clock):
    settings = load_settings()
    engine = create_engine(role_url(dev_db, "wedding_app"))
    yield hn.HealthNotes(engine, build_providers(settings).sealed_data, clock)
    engine.dispose()


def consent(guest=GUEST, given_as="self"):
    return hn.ConsentGiven(
        given_by_guest_id=guest.id, given_as=given_as, relayed_by=ADMIN, given_via="staff_on_behalf",
        wording_key="health_note", wording_version=1,
    )


def record(notes, guest=GUEST, conditions=("diabetic",), note=MARKER):
    notes.store(guest.id, list(conditions), note, consent(guest), entered_by=ADMIN)


def test_a_stored_note_opens_with_its_conditions_and_consent_and_every_opening_is_a_view(notes, dev_db):
    record(notes, conditions=("high_bp", "diabetic"), note=MARKER)

    shown = notes.open_note(GUEST.id, viewer_id=SUPER_ADMIN, via="guest_page")

    assert shown["guest"] == {"id": str(GUEST.id), "name": GUEST.name}
    assert shown["household"]["id"] == str(HOUSEHOLD.id)
    assert (shown["conditions"], shown["note"]) == (["diabetic", "high_bp"], MARKER)
    assert shown["entered_by"]["id"] == str(ADMIN)
    assert shown["on_behalf"] is True
    consent_shown = shown["consent"]
    assert consent_shown["given_by"]["id"] == str(GUEST.id)
    assert (consent_shown["given_as"], consent_shown["given_via"]) == ("self", "staff_on_behalf")
    assert (consent_shown["relayed_by"]["id"], consent_shown["wording_version"]) == (str(ADMIN), 1)
    assert [(v["viewer_id"], v["guest_id"], v["via"]) for v in notes.views()] == [(str(SUPER_ADMIN), str(GUEST.id), "guest_page")]


def test_opening_a_guest_without_a_note_is_none_and_logs_nothing(notes):
    assert notes.open_note(GUEST.id, viewer_id=SUPER_ADMIN, via="guest_page") is None
    assert notes.views() == []


def test_the_stored_bytes_are_ciphertext_with_no_plaintext_columns(notes, dev_db):
    record(notes, conditions=("other",), note=MARKER)

    raw = query(dev_db, f"SELECT t::text FROM health_notes t WHERE guest_id = '{GUEST.id}'")
    everything = " ".join(r[0] for r in query(dev_db, "SELECT t::text FROM health_notes t"))
    columns = {r[0] for r in query(dev_db, "SELECT column_name FROM information_schema.columns WHERE table_name = 'health_notes'")}

    assert len(raw) == 1
    assert MARKER not in raw[0][0] and MARKER.encode().hex() not in raw[0][0]
    assert "other" not in raw[0][0]
    assert not any(note in everything for _, note in SEED_NOTES)  # the seed's notes are sealed too
    assert columns == {"guest_id", "sealed", "consent_id", "entered_by", "entered_at"}


def test_sealed_bytes_moved_to_another_guest_do_not_open(notes, dev_db):
    record(notes)
    record(notes, guest=OTHER_GUEST, note="something else")
    query(dev_db, f"UPDATE health_notes SET sealed = (SELECT sealed FROM health_notes WHERE guest_id = '{GUEST.id}') WHERE guest_id = '{OTHER_GUEST.id}'")

    with pytest.raises(SealRefused):
        notes.open_note(OTHER_GUEST.id, viewer_id=SUPER_ADMIN, via="guest_page")


def test_a_guest_has_one_live_note_and_replacing_it_marks_the_old_consent_replaced(notes, dev_db):
    record(notes, note="first")
    record(notes, note="second")

    assert notes.open_note(GUEST.id, viewer_id=SUPER_ADMIN, via="list")["note"] == "second"
    consents = query(dev_db, f"SELECT withdrawn_how FROM consents WHERE kind = 'health_note' AND subject_guest_id = '{GUEST.id}' ORDER BY given_at, withdrawn_how NULLS LAST")
    assert sorted(c[0] or "live" for c in consents) == ["live", "replaced"]


@pytest.mark.parametrize(
    ("conditions", "note"),
    [([], "x"), (["other"], " "), (["diabetic", "cancer"], "x"), (["diabetic"], "x" * 4097), (["diabetic", "diabetic"], "x"), (["other"], 7)],
)
def test_conditions_must_be_known_and_the_note_at_most_4096_characters(notes, conditions, note):
    with pytest.raises(hn.Invalid):
        notes.store(GUEST.id, conditions, note, consent(), entered_by=ADMIN)


def test_a_note_up_to_4096_characters_with_an_empty_text_is_fine(notes):
    record(notes, conditions=("diabetic",), note="")
    record(notes, conditions=("other",), note="x" * 4096)
    assert len(notes.open_note(GUEST.id, viewer_id=SUPER_ADMIN, via="guest_page")["note"]) == 4096


def test_removing_a_guest_deletes_their_note_and_marks_its_consent_withdrawn_but_keeps_the_view_log(notes, client, dev_db):
    record(notes)
    notes.open_note(GUEST.id, viewer_id=SUPER_ADMIN, via="guest_page")
    sign_in_as(client, "admin-1")

    response = client.post(f"/api/households/{HOUSEHOLD.id}/guests/{GUEST.id}/remove", json={"how": "phone"})

    assert response.status_code == 200, response.text
    assert query(dev_db, f"SELECT count(*) FROM health_notes WHERE guest_id = '{GUEST.id}'") == [(0,)]
    assert query(dev_db, f"SELECT withdrawn_how, withdrawn_by FROM consents WHERE kind = 'health_note' AND subject_guest_id = '{GUEST.id}'") == [("guest_removed", ADMIN)]
    assert len(notes.views()) == 1


def test_removing_a_household_deletes_its_guests_notes_only(notes, client, dev_db):
    record(notes)
    record(notes, guest=OTHER_GUEST)
    sign_in_as(client, "admin-1")

    response = client.post(f"/api/households/{HOUSEHOLD.id}/remove", json={"how": "phone"})

    assert response.status_code == 200, response.text
    kept = query(dev_db, f"SELECT guest_id FROM health_notes WHERE guest_id IN ('{GUEST.id}', '{OTHER_GUEST.id}')")
    assert kept == [(OTHER_GUEST.id,)]


def test_the_database_refuses_a_note_without_a_consent_and_unknown_consent_values(dev_db):
    bad = [
        f"INSERT INTO health_notes (guest_id, sealed, consent_id, entered_by) VALUES ('{GUEST.id}', '\\x00', NULL, '{ADMIN}')",
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via, wording_key, wording_version)"
        f" VALUES (gen_random_uuid(), 'health_note', '{GUEST.id}', '{GUEST.id}', 'aunt', '{ADMIN}', 'staff_on_behalf', 'health_note', 1)",
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via, wording_key, wording_version)"
        f" VALUES (gen_random_uuid(), 'health_note', '{GUEST.id}', '{GUEST.id}', 'self', NULL, 'staff_on_behalf', 'health_note', 1)",
        f"INSERT INTO health_note_views (viewer_id, guest_id, via) VALUES ('{ADMIN}', '{GUEST.id}', 'peek')",
    ]
    for sql in bad:
        with pytest.raises(sa.exc.IntegrityError):
            query(dev_db, sql)


# --- The module boundary -----------------------------------------------------------------

SRC = pathlib.Path(hn.__file__).resolve().parent
OWNERS = {SRC / "health_notes.py"}  # the only code that names the Health Notes tables in SQL
SQL_NAMING = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE|DELETE\s+FROM)\s+(?:public\.)?(health_notes|health_note_views)\b", re.I)


def test_no_other_module_names_the_health_notes_tables_in_sql():
    offenders = [
        str(path.relative_to(SRC))
        for path in SRC.rglob("*.py")
        if path not in OWNERS and "migrations" not in path.parts and SQL_NAMING.search(path.read_text())
    ]
    assert offenders == []


def test_the_boundary_check_would_catch_a_module_reading_the_table():
    assert SQL_NAMING.search('sa.text("SELECT sealed FROM health_notes WHERE guest_id = :g")')
    assert SQL_NAMING.search("SELECT * FROM health_note_views")
    assert not SQL_NAMING.search('seal("health_notes", context, data)')


def test_the_health_notes_module_never_imports_a_cloud_sdk():
    text = (SRC / "health_notes.py").read_text()
    assert not re.search(r"^\s*(import|from)\s+(boto3|botocore)", text, re.M)


def test_storing_a_note_for_an_unknown_guest_is_not_found(notes):
    with pytest.raises(hn.NotFound):
        notes.store(uuid.uuid4(), ["diabetic"], "x", consent(), entered_by=ADMIN)
