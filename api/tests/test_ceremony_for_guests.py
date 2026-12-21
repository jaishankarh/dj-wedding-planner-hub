"""Ceremonies as Guests see them (Spec 3.1, #190): `ceremonies.for_guest`, the one render function, in
English, Kannada, Tamil and Hindi through Spec 4.2's translation layer and its fake translator, against
real PostgreSQL with the seed wedding. Names are translated once on save (#170); rendering never calls
the translator, and dates and times are written the way each language writes them (CLDR)."""

import json
import logging

import pytest
import sqlalchemy as sa

from conftest import query
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import ceremonies, ops
from wedding_api.providers.fake import FakeTranslator
from wedding_api.seed_ceremonies import ceremony_id

MUHURTHAM = ceremony_id("muhurtham")  # Sun 14 Feb 2027, 07:30, Seed Palace Grounds, Bengaluru
HALDI = ceremony_id("haldi")  # Date to be announced, Venue to be announced, Bengaluru
BEACH = ceremony_id("beach-party")  # given a date below, with no start time or venue (Puducherry)


@pytest.fixture
def db(dev_db):
    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    yield engine
    engine.dispose()


@pytest.fixture
def fake(tmp_path):
    return FakeTranslator(tmp_path / "fakes")


@pytest.fixture
def translated(dev_db, fake):
    """The catalogue and every Ceremony name machine-translated by the fake, and the Beach Party dated."""
    query(dev_db, f"UPDATE ceremonies SET date = '2027-02-17' WHERE id = '{BEACH}'")
    assert ops.main(["translate-catalogue"]) == 0
    return fake


def render(db, ceremony, language):
    with db.connect() as conn:
        return ceremonies.for_guest(conn, ceremony, language)


EXPECTED = {
    # (ceremony, language): (name, date, start time, venue, city)
    (MUHURTHAM, "en"): ("Muhurtham", "Sunday, 14 February 2027", "7:30\u202fAM", "Seed Palace Grounds", "Bengaluru"),
    (MUHURTHAM, "kn"): ("[ಕ] Muhurtham", "ಭಾನುವಾರ, ಫೆಬ್ರವರಿ 14, 2027", "07:30 AM", "Seed Palace Grounds", "Bengaluru"),
    (MUHURTHAM, "ta"): ("[த] Muhurtham", "ஞாயிறு, 14 பிப்ரவரி, 2027", "7:30 AM", "Seed Palace Grounds", "Bengaluru"),
    (MUHURTHAM, "hi"): ("[ह] Muhurtham", "रविवार, 14 फ़रवरी 2027", "7:30 am", "Seed Palace Grounds", "Bengaluru"),
    (HALDI, "en"): ("Haldi", "Date to be announced", None, "Venue to be announced", "Bengaluru"),
    (HALDI, "kn"): ("[ಕ] Haldi", "[ಕ] Date to be announced", None, "[ಕ] Venue to be announced", "Bengaluru"),
    (HALDI, "ta"): ("[த] Haldi", "[த] Date to be announced", None, "[த] Venue to be announced", "Bengaluru"),
    (HALDI, "hi"): ("[ह] Haldi", "[ह] Date to be announced", None, "[ह] Venue to be announced", "Bengaluru"),
    (BEACH, "en"): ("Beach Party", "Wednesday, 17 February 2027", None, "Venue to be announced", "Puducherry"),
    (BEACH, "kn"): ("[ಕ] Beach Party", "ಬುಧವಾರ, ಫೆಬ್ರವರಿ 17, 2027", None, "[ಕ] Venue to be announced", "Puducherry"),
    (BEACH, "ta"): ("[த] Beach Party", "புதன், 17 பிப்ரவரி, 2027", None, "[த] Venue to be announced", "Puducherry"),
    (BEACH, "hi"): ("[ह] Beach Party", "बुधवार, 17 फ़रवरी 2027", None, "[ह] Venue to be announced", "Puducherry"),
}


@pytest.mark.parametrize("ceremony, language", list(EXPECTED))
def test_a_ceremony_renders_for_a_guest_in_each_language(translated, db, ceremony, language):
    got = render(db, ceremony, language)
    name, day, start, venue, city = EXPECTED[(ceremony, language)]
    assert (got["name"], got["date"], got["start_time"], got["venue"], got["city"]) == (name, day, start, venue, city)
    assert got["id"] == str(ceremony) and got["dated"] == (ceremony != HALDI)


def test_before_anything_is_translated_every_language_reads_english(db):
    for language in ("kn", "ta", "hi", None, "fr"):
        got = render(db, HALDI, language)
        assert (got["name"], got["date"], got["venue"]) == ("Haldi", "Date to be announced", "Venue to be announced")
    assert render(db, MUHURTHAM, "fr")["date"] == "Sunday, 14 February 2027"  # unknown language: English


def test_an_unknown_or_removed_ceremony_renders_as_none(db, dev_db):
    assert render(db, ceremony_id("no-such-ceremony"), "en") is None
    query(dev_db, f"UPDATE ceremonies SET removed_at = now(), removed_by = created_by WHERE id = '{HALDI}'")
    assert render(db, HALDI, "kn") is None


def test_rendering_never_calls_the_translator(translated, db):
    before = len(translated.calls())
    for language in ("en", "kn", "ta", "hi"):
        for ceremony in (MUHURTHAM, HALDI, BEACH):
            render(db, ceremony, language)
    assert len(translated.calls()) == before


def test_a_correction_survives_a_rename_and_a_rename_back_and_re_translation(translated, db, make_client):
    setup_holder, admin = make_client(), make_client()
    sign_in_as(setup_holder, "admin-2")  # Manage Setup
    sign_in_as(admin, "admin-1")  # Edit Translations
    key = f"ceremony.{HALDI}.name"
    assert admin.put(f"/api/staff/translations/{key}/kn", json={"text": "ಅರಿಶಿನ ಶಾಸ್ತ್ರ"}).status_code == 200

    assert setup_holder.patch(f"/api/ceremonies/{HALDI}", json={"name": "Haldi & Pooja"}).status_code == 200
    assert render(db, HALDI, "kn")["name"] == "ಅರಿಶಿನ ಶಾಸ್ತ್ರ"
    assert render(db, HALDI, "ta")["name"] == "[த] Haldi & Pooja"

    assert setup_holder.patch(f"/api/ceremonies/{HALDI}", json={"name": "Haldi"}).status_code == 200
    assert ops.main(["translate-catalogue"]) == 0  # re-translation
    assert render(db, HALDI, "kn")["name"] == "ಅರಿಶಿನ ಶಾಸ್ತ್ರ"  # the correction still wins
    assert render(db, HALDI, "ta")["name"] == "[த] Haldi"


def test_staff_screens_stay_english_only(translated, make_client):
    staff = make_client()
    sign_in_as(staff, "admin-1")
    listing = staff.get("/api/ceremonies", headers={"Accept-Language": "kn"}).json()
    haldi = next(c for c in listing["ceremonies"] if c["id"] == str(HALDI))
    assert haldi["name"] == "Haldi"
    assert "[ಕ]" not in json.dumps(listing, ensure_ascii=False)


def test_rendering_logs_no_name_venue_or_translated_text(translated, db, caplog):
    caplog.set_level(logging.DEBUG)
    for language in ("en", "kn", "ta", "hi"):
        render(db, MUHURTHAM, language)
        render(db, HALDI, language)
    text = caplog.text
    for value in ("Muhurtham", "Haldi", "Seed Palace Grounds", "[ಕ]", "Date to be announced", "ಫೆಬ್ರವರಿ"):
        assert value not in text
