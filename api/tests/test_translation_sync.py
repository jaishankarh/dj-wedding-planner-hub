"""Machine translation of the Catalogue (Spec 4.2, #165): the fake translator, the catalogue sync
(`wedding-ops translate-catalogue`), its states, and the privacy and import guards."""

import ast
import json
from pathlib import Path

import pytest
import sqlalchemy as sa

import wedding_api
from staff_harness import client, clock, dev_db, make_client  # noqa: F401
from wedding_api import logs, ops, translations
from wedding_api.providers import ProviderError
from wedding_api.providers.fake import FakeTranslator
from wedding_api.seed_data import KNOWN_SEED_GUEST, KNOWN_SEED_STAFF, build_cast
from wedding_api.translations import Entry

PACKAGE = Path(wedding_api.__file__).parent


@pytest.fixture
def db(dev_db):
    engine = sa.create_engine(dev_db.replace("postgresql://", "postgresql+psycopg://", 1))
    yield engine
    engine.dispose()


@pytest.fixture
def fake(tmp_path):
    return FakeTranslator(tmp_path / "translator")


class Counting:
    """Wraps a translator and counts the texts sent to it."""

    def __init__(self, inner):
        self.inner, self.sent = inner, []

    def translate(self, texts, target_language):
        self.sent.append((list(texts), target_language))
        return self.inner.translate(texts, target_language)


class Down:
    def translate(self, texts, target_language):
        raise ProviderError("translator unreachable")


class DropsPlaceholders:
    def translate(self, texts, target_language):
        return [f"[x] {text}".replace("{", "(").replace("}", ")") for text in texts]


def entries(**english):
    return {key: Entry(key, text, f"note for {key}") for key, text in english.items()}


A = entries(**{"t.a": "Attending", "t.b": "Hello {guest_name}", "t.c": "Save"})


def text(db, key, language, english=None):
    with db.connect() as conn:
        return translations.text(conn, key, language, english=english)


# ---- The fake translator ------------------------------------------------------------------------


def test_the_fake_marks_each_text_with_the_target_scripts_first_letter_and_keeps_placeholders(fake):
    assert fake.translate(["Attending", "Hello {guest_name}"], "kn") == ["[ಕ] Attending", "[ಕ] Hello {guest_name}"]
    assert fake.translate(["Save"], "ta") == ["[த] Save"]
    assert fake.translate(["Save"], "hi") == ["[ह] Save"]


def test_the_fake_keeps_a_log_of_what_it_was_sent(fake):
    fake.translate(["Attending"], "kn")

    assert fake.calls() == [{"language": "kn", "texts": ["Attending"]}]


# ---- The sync ----------------------------------------------------------------------------------


def test_the_first_sync_translates_every_key_into_each_language(db, fake):
    report = translations.sync_catalogue(db, fake, A)

    assert report["translated"] == 9 and report["pending"] == 0 and report["failed"] == 0
    assert text(db, "t.a", "kn", "Attending") == "[ಕ] Attending"
    assert text(db, "t.b", "hi", "Hello {guest_name}") == "[ह] Hello {guest_name}"


def test_a_second_sync_calls_the_provider_zero_times(db, fake):
    translations.sync_catalogue(db, fake, A)
    counting = Counting(fake)

    report = translations.sync_catalogue(db, counting, A)

    assert counting.sent == []
    assert report["translated"] == 0 and report["unchanged"] == 9


def test_only_keys_whose_english_changed_are_translated_again(db, fake):
    translations.sync_catalogue(db, fake, A)
    counting = Counting(fake)
    changed = {**A, "t.c": Entry("t.c", "Save answers", "note")}

    report = translations.sync_catalogue(db, counting, changed)

    assert sorted(counting.sent) == [(["Save answers"], "hi"), (["Save answers"], "kn"), (["Save answers"], "ta")]
    assert report["translated"] == 3 and report["unchanged"] == 6
    assert text(db, "t.c", "ta", "Save answers") == "[த] Save answers"


def test_a_new_key_is_translated_and_a_gone_key_is_retired_but_kept(db, fake):
    translations.sync_catalogue(db, fake, A)
    without_c = {k: v for k, v in A.items() if k != "t.c"}

    report = translations.sync_catalogue(db, fake, {**without_c, "t.d": Entry("t.d", "Bye", "n")})

    assert report["retired"] == 1 and report["translated"] == 3
    # The previous Release still asks for t.c with its English and still gets its translation.
    assert text(db, "t.c", "kn", "Save") == "[ಕ] Save"

    counting = Counting(fake)
    again = translations.sync_catalogue(db, counting, A)  # back to the older catalogue: its translation was kept
    assert again["unretired"] == 1 and again["retired"] == 1  # t.c back, t.d retired
    assert counting.sent == []


def test_texts_go_to_the_provider_in_batches_of_at_most_128(db, fake):
    many = entries(**{f"t.n{i}": f"Line {i}" for i in range(300)})
    counting = Counting(fake)

    translations.sync_catalogue(db, counting, many)

    assert sorted(len(texts) for texts, _ in counting.sent) == [44, 44, 44, 128, 128, 128, 128, 128, 128]


def test_a_provider_failure_leaves_strings_pending_and_still_finishes(db, fake):
    report = translations.sync_catalogue(db, Down(), A)

    assert report["pending"] == 9 and report["translated"] == 0
    assert text(db, "t.a", "kn", "Attending") == "Attending"

    later = translations.sync_catalogue(db, fake, A)  # the next deploy retries pending strings
    assert later["translated"] == 9
    assert text(db, "t.a", "kn", "Attending") == "[ಕ] Attending"


def test_a_result_that_lost_a_placeholder_is_rejected_and_the_string_stays_english(db):
    report = translations.sync_catalogue(db, DropsPlaceholders(), A)

    assert report["failed"] == 3  # t.b in each language
    assert text(db, "t.b", "kn", "Hello {guest_name}") == "Hello {guest_name}"
    assert text(db, "t.a", "kn", "Attending") == "[x] Attending"


def test_a_result_with_the_wrong_number_of_texts_leaves_the_batch_pending(db):
    class Short:
        def translate(self, texts, target_language):
            return texts[:-1]

    report = translations.sync_catalogue(db, Short(), A)

    assert report["pending"] == 9


def test_the_sync_logs_counts_and_languages_never_text(db, fake):
    with logs.capture() as lines:
        translations.sync_catalogue(db, fake, A)
        translations.sync_catalogue(db, Down(), entries(**{"t.z": "Secret wording"}))

    text = json.dumps(lines, ensure_ascii=False)
    assert "Attending" not in text and "Secret wording" not in text and "[ಕ]" not in text
    assert any(line["event"] == "catalogue sync" for line in lines)


# ---- The ops command, the dev session and the bundle --------------------------------------------


def test_translate_catalogue_translates_the_real_catalogue_with_the_fake_in_dev(dev_db, client, capsys):
    capsys.readouterr()
    assert ops.main(["translate-catalogue"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["command"] == "translate-catalogue" and report["result"] == "synced"
    assert report["translated"] == 3 * len(translations.catalogue())

    assert client.get("/api/translations/kn").json()["rsvp.attending"] == "[ಕ] Attending"
    assert client.get("/api/translations/ta").json()["rsvp.save"] == "[த] Save answers"
    assert client.get("/api/translations/hi").json()["guest.preview.greeting"] == "[ह] Namaste, {guest_name}!"

    assert ops.main(["translate-catalogue"]) == 0
    assert json.loads(capsys.readouterr().out)["translated"] == 0


def test_the_ops_function_runs_translate_catalogue(dev_db, monkeypatch):
    from wedding_api import ops_lambda

    report = ops_lambda.handler({"command": "translate-catalogue"})

    assert report["result"] == "synced"


def test_privacy_guard_no_seed_person_reaches_the_translator(dev_db, tmp_path):
    assert ops.main(["translate-catalogue"]) == 0
    calls = json.dumps(FakeTranslator(tmp_path / "fakes").calls(), ensure_ascii=False)

    assert calls != "[]"
    guests = [guest for household in build_cast("standard").households for guest in household.guests]
    forbidden = [KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"], *KNOWN_SEED_GUEST.values()]
    forbidden += [value for guest in guests for value in (guest.name, guest.email, guest.phone, guest.address)]
    for value in filter(None, forbidden):
        assert str(value) not in calls, value


# ---- Only the translation store uses the provider ----------------------------------------------

STORE = "translations.py"
PROVIDER_MODULES = {"providers/__init__.py", "providers/registry.py", "providers/fake.py", "providers/google.py"}


def _uses_translator(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "translate":
            found.append(f"calls .translate() at line {node.lineno}")
        if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith(("providers.fake", "providers.google", "fake", "google")):
            names = {alias.name for alias in node.names}
            if names & {"FakeTranslator", "GoogleTranslator", "build_google_translator"}:
                found.append(f"imports a translator at line {node.lineno}")
    return found


def test_only_the_translation_store_calls_the_provider():
    offenders = {
        rel: uses
        for path in PACKAGE.rglob("*.py")
        if (rel := str(path.relative_to(PACKAGE))) not in {STORE, *PROVIDER_MODULES} and (uses := _uses_translator(path))
    }

    assert offenders == {}
