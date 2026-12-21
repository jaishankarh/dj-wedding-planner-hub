"""Staff-written fixed text translated on save, starting with Ceremony names (Spec 4.2, #170): the
translatable text interface (`register`, `remove`, `translate_owner_text`, `translate_owner_texts`),
through the Ceremony endpoints and the translation edit screen against a real PostgreSQL with the seed
wedding and the fake translator."""

import json

import pytest
import sqlalchemy as sa

from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from wedding_api import logs, ops, translations
from wedding_api.providers import ProviderError
from wedding_api.providers.fake import FakeTranslator
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import KNOWN_SEED_GUEST, KNOWN_SEED_STAFF, build_cast


@pytest.fixture
def db(dev_db):
    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    yield engine
    engine.dispose()


@pytest.fixture
def fake(tmp_path):
    """The same fake the app uses in these tests (its call log is under the fake provider dir)."""
    return FakeTranslator(tmp_path / "fakes")


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def setup_holder(make_client):
    return signed_in(make_client, "admin-2")  # holds Manage Setup in the seed


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")  # holds Edit Translations by default


def key_of(ceremony: str) -> str:
    return f"ceremony.{ceremony}.name"


def served(db, key, language):
    with db.connect() as conn:
        return translations.text(conn, key, language)


def sent(fake) -> list[str]:
    return [text for call in fake.calls() for text in call["texts"]]


class Down:
    def translate(self, texts, target_language):
        raise ProviderError("translator unreachable")


class Outage:
    """Makes the app's fake translator fail until `end()`."""

    def __init__(self, monkeypatch):
        self.down, real = True, FakeTranslator.translate

        def translate(fake, texts, target_language):
            if self.down:
                return Down().translate(texts, target_language)
            return real(fake, texts, target_language)

        monkeypatch.setattr(FakeTranslator, "translate", translate)

    def end(self):
        self.down = False


def provider_down(monkeypatch):
    return Outage(monkeypatch)


def add(person, name="Sangeet night", kind="marriage"):
    made = person.post("/api/ceremonies", json={"name": name, "kind": kind})
    assert made.status_code == 201, made.text
    return made.json()["id"]


# ---- Translated on save ------------------------------------------------------------------------


def test_adding_a_ceremony_translates_its_name_into_kannada_tamil_and_hindi_once(setup_holder, db, fake):
    made = add(setup_holder, "Sangeet night")

    assert sorted((c["language"], c["texts"]) for c in fake.calls()) == [
        ("hi", ["Sangeet night"]), ("kn", ["Sangeet night"]), ("ta", ["Sangeet night"]),
    ]
    assert served(db, key_of(made), "kn") == "[ಕ] Sangeet night"
    assert served(db, key_of(made), "ta") == "[த] Sangeet night"
    assert served(db, key_of(made), "hi") == "[ह] Sangeet night"
    assert served(db, key_of(made), "en") == "Sangeet night"


def test_renaming_a_ceremony_translates_the_new_name(setup_holder, db, fake):
    made = add(setup_holder, "Sangeet night")

    renamed = setup_holder.patch(f"/api/ceremonies/{made}", json={"name": "Sangeet & dinner"})

    assert renamed.status_code == 200
    assert sent(fake).count("Sangeet & dinner") == 3
    assert served(db, key_of(made), "ta") == "[த] Sangeet & dinner"


def test_saving_the_same_name_again_or_changing_only_the_kind_calls_the_provider_zero_times(setup_holder, fake):
    made = add(setup_holder, "Sangeet night")
    before = len(fake.calls())

    assert setup_holder.patch(f"/api/ceremonies/{made}", json={"name": "Sangeet night"}).status_code == 200
    assert setup_holder.patch(f"/api/ceremonies/{made}", json={"kind": "reception_party"}).status_code == 200

    assert len(fake.calls()) == before


def test_a_correction_survives_a_rename_and_is_flagged_english_changed(setup_holder, admin, db):
    made = add(setup_holder, "Sangeet night")
    assert admin.put(f"/api/staff/translations/{key_of(made)}/kn", json={"text": "ಸಂಗೀತ ರಾತ್ರಿ"}).status_code == 200

    setup_holder.patch(f"/api/ceremonies/{made}", json={"name": "Sangeet & dinner"})

    assert served(db, key_of(made), "kn") == "ಸಂಗೀತ ರಾತ್ರಿ"
    listing = admin.get("/api/staff/translations?origin=ceremony&state=english_changed").json()
    flagged = next(s for s in listing["strings"] if s["key"] == key_of(made))
    assert flagged["english"] == "Sangeet & dinner"
    assert flagged["languages"]["kn"]["state"] == "english_changed"
    assert flagged["languages"]["ta"]["state"] == "machine"


# ---- A provider failure never fails the save ----------------------------------------------------


def test_a_provider_failure_never_fails_the_save_and_leaves_the_name_pending_in_english(setup_holder, admin, db, monkeypatch):
    provider_down(monkeypatch)

    made = add(setup_holder, "Sangeet night")

    assert served(db, key_of(made), "kn") == "Sangeet night"
    listing = admin.get("/api/staff/translations?origin=ceremony&state=pending").json()
    row = next(s for s in listing["strings"] if s["key"] == key_of(made))
    assert {lang: view["state"] for lang, view in row["languages"].items()} == {"kn": "pending", "ta": "pending", "hi": "pending"}


def test_retry_from_the_edit_screen_fills_a_pending_name(setup_holder, admin, db, monkeypatch):
    outage = provider_down(monkeypatch)
    made = add(setup_holder, "Sangeet night")
    outage.end()

    retried = admin.post(f"/api/staff/translations/{key_of(made)}/hi/retry")

    assert retried.status_code == 200, retried.text
    assert retried.json()["languages"]["hi"]["state"] == "machine"
    assert served(db, key_of(made), "hi") == "[ह] Sangeet night"


def test_the_next_catalogue_sync_fills_pending_names_and_a_second_run_sends_nothing(setup_holder, db, fake, monkeypatch, capsys):
    outage = provider_down(monkeypatch)
    made = add(setup_holder, "Sangeet night")
    outage.end()

    assert ops.main(["translate-catalogue"]) == 0
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

    assert served(db, key_of(made), "ta") == "[த] Sangeet night"
    assert report["owner_texts"] >= 1 and report["owner_pending"] == 0
    before = len(fake.calls())
    assert ops.main(["translate-catalogue"]) == 0
    assert len(fake.calls()) == before


def test_the_seed_ceremonies_are_registered_and_translated_by_the_sync(db, dev_db):
    assert ops.main(["translate-catalogue"]) == 0

    assert served(db, key_of(str(ceremony_id("reception"))), "ta") == "[த] Reception"


# ---- Owner text stays out of the public bundle -------------------------------------------------


def test_owner_text_never_appears_in_the_public_bundle(setup_holder, client):
    made = add(setup_holder, "Sangeet night")

    for language in ("en", "kn", "ta", "hi"):
        body = client.get(f"/api/translations/{language}").json()
        assert key_of(made) not in body
        assert not any("Sangeet night" in text for text in body.values())


# ---- The edit screen lists Ceremony names ------------------------------------------------------


def test_the_edit_screen_lists_ceremony_names_with_their_ceremony_under_the_origin_filter(setup_holder, admin):
    made = add(setup_holder, "Sangeet night")

    listing = admin.get("/api/staff/translations?origin=ceremony&per_page=200").json()

    row = next(s for s in listing["strings"] if s["key"] == key_of(made))
    assert row["origin"] == "ceremony" and row["owner_id"] == made
    assert row["english"] == "Sangeet night" and row["note"]
    assert all(s["origin"] == "ceremony" for s in listing["strings"])
    catalogue_only = admin.get("/api/staff/translations?origin=catalogue&per_page=200").json()
    assert all(s["origin"] == "catalogue" and s["owner_id"] is None for s in catalogue_only["strings"])


# ---- remove() ----------------------------------------------------------------------------------


def test_remove_retires_owner_text_but_keeps_it_for_text(setup_holder, db):
    made = add(setup_holder, "Sangeet night")

    with db.begin() as conn:
        translations.remove(conn, "ceremony", made)

    with db.connect() as conn:
        assert key_of(made) not in [s["key"] for s in translations.list_strings(conn, per_page=200)["strings"]]
    assert served(db, key_of(made), "kn") == "[ಕ] Sangeet night"  # the previous Release still reads it


def test_register_refuses_an_unknown_owner_kind_or_field(db):
    with db.begin() as conn, pytest.raises(ValueError):
        translations.register(conn, "Bad Kind", "x", "name", "Haldi")
    with db.begin() as conn, pytest.raises(ValueError):
        translations.register(conn, "ceremony", "x", "Name!", "Haldi")


# ---- Privacy and logs --------------------------------------------------------------------------


def test_privacy_guard_only_fixed_text_reaches_the_translator_after_seeding_and_renaming(setup_holder, fake):
    assert ops.main(["translate-catalogue"]) == 0
    setup_holder.patch(f"/api/ceremonies/{ceremony_id('haldi')}", json={"name": "Haldi & Pooja"})
    calls = json.dumps(fake.calls(), ensure_ascii=False)

    assert "Haldi & Pooja" in calls
    guests = [guest for household in build_cast("standard").households for guest in household.guests]
    forbidden = [KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], *KNOWN_SEED_GUEST.values()]
    forbidden += [value for guest in guests for value in (guest.name, guest.email, guest.phone, guest.address)]
    forbidden += [household.family_name for household in build_cast("standard").households]
    for value in filter(None, forbidden):
        assert str(value) not in calls, value


def test_logs_carry_owner_kind_id_language_and_outcome_only(setup_holder):
    with logs.capture() as lines:
        made = add(setup_holder, "Sangeet night")

    owner = [line for line in lines if line.get("event") == "owner text translated"]
    assert owner and owner[0]["owner_kind"] == "ceremony" and owner[0]["owner_id"] == made
    assert {line["language"] for line in owner} == {"kn", "ta", "hi"}
    assert all(line["outcome"] == "translated" for line in owner)
    assert "Sangeet night" not in json.dumps(lines, ensure_ascii=False)
