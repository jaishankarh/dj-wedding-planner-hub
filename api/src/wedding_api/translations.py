"""The translation layer for Guest-facing text (Spec 4.2): the Catalogue and the translation store.

The **Catalogue** is `catalogue/en.json`, the English source of every fixed Guest-facing string, in
this package so the API image carries it; the web build imports the same file. Each entry:

    "rsvp.attending": {"en": "Attending", "note": "Button under each Ceremony ...", "legal": false}

Keys are dotted lowercase by area; `{placeholders}` (lowercase names) stand for anything that
comes from data and are filled in only after the text is chosen, so names and answers never reach
a translator. `legal` (optional) marks Privacy Notice and consent wording (Spec 4.1).

The store's interface (everything else is private to this module):

    text(conn, key, language)            correction, else current machine text, else English
    render(conn, key, language, values)  text(), then placeholders filled (missing values: empty)
    render_message(conn, name, language, values) -> Message(subject, body)   message.<name>.subject/body
    bundle(conn, language)               {key: text} for the web (catalogue keys only, omitted = English)
    save_machine(conn, key, language, text)   machine text made from the current English
    sync_catalogue(engine, translator)   the catalogue sync (`wedding-ops translate-catalogue`, a deploy step)

Fallback is per string: an unknown language, a missing translation, a machine text made from older
English, or a translation whose placeholders differ from the English all give the English. Logs
carry keys, languages and counts only, never text or values (ADR-021).

    GET /api/translations/{language}   public: the bundle, ETag, cacheable for 5 minutes
"""

from __future__ import annotations

import functools
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import sqlalchemy as sa
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from .providers import MAX_TRANSLATION_BATCH, ProviderError

log = logging.getLogger("wedding_api.translations")

CATALOGUE_PATH = Path(__file__).parent / "catalogue" / "en.json"
LANGUAGES = ("en", "kn", "ta", "hi")
TRANSLATED = ("kn", "ta", "hi")  # English is the source, never stored per language
BUNDLE_MAX_AGE = 300

_PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_CATALOGUE_KEY = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)+$")
_FIELDS = {"en", "note", "legal"}


class UnknownKey(KeyError):
    """A key that is neither in the Catalogue nor a registered source: a programming error."""


@dataclass(frozen=True)
class Entry:
    key: str
    english: str
    note: str
    legal: bool = False

    @property
    def placeholders(self) -> tuple[str, ...]:
        return placeholders(self.english)


@dataclass(frozen=True)
class Message:
    subject: str
    body: str


def placeholders(text: str) -> tuple[str, ...]:
    """The distinct placeholder names in a text, sorted."""
    return tuple(sorted(set(_PLACEHOLDER.findall(text))))


def well_formed(text: str) -> bool:
    """No brace outside a `{lowercase_name}` placeholder."""
    stripped = _PLACEHOLDER.sub("", text)
    return "{" not in stripped and "}" not in stripped


def source_hash(english: str) -> str:
    return hashlib.sha256(english.encode()).hexdigest()


# ---- The Catalogue ------------------------------------------------------------------------------


def lint_catalogue(source: str) -> list[str]:
    """Problems in a catalogue file's text, one line each; empty means it is fine."""
    problems: list[str] = []

    def pairs(items):
        seen = set()
        for key, _ in items:
            if key in seen:
                problems.append(f"{key}: duplicate key")
            seen.add(key)
        return dict(items)

    try:
        data = json.loads(source, object_pairs_hook=pairs)
    except json.JSONDecodeError as exc:
        return [f"not valid JSON: {exc}"]
    if not isinstance(data, dict):
        return ["the catalogue must be one JSON object of keys"]
    for key, entry in data.items():
        if not _CATALOGUE_KEY.match(key):
            problems.append(f"{key}: key must be dotted lowercase (area.name)")
        if not isinstance(entry, dict):
            problems.append(f"{key}: entry must be an object with en and note")
            continue
        for extra in sorted(set(entry) - _FIELDS):
            problems.append(f"{key}: unknown field {extra}")
        english = entry.get("en")
        if not isinstance(english, str) or not english.strip():
            problems.append(f"{key}: English text missing")
        elif not well_formed(english):
            problems.append(f"{key}: malformed placeholder (use {{lowercase_name}})")
        note = entry.get("note")
        if not isinstance(note, str) or not note.strip():
            problems.append(f"{key}: context note missing")
        if "legal" in entry and not isinstance(entry["legal"], bool):
            problems.append(f"{key}: legal must be true or false")
    return problems


@functools.cache
def catalogue() -> dict[str, Entry]:
    """The Catalogue, read once per process."""
    data = json.loads(CATALOGUE_PATH.read_text())
    return {
        key: Entry(key, entry["en"], entry["note"], bool(entry.get("legal", False))) for key, entry in data.items()
    }


# ---- The store ----------------------------------------------------------------------------------


def _english(conn: sa.Connection, key: str) -> str:
    entry = catalogue().get(key)
    if entry is not None:
        return entry.english
    english = conn.execute(
        sa.text("SELECT english FROM translation_sources WHERE key = :key AND origin <> 'catalogue'"), {"key": key}
    ).scalar_one_or_none()
    if english is None:
        raise UnknownKey(key)
    return english


def _served(row, english: str) -> str | None:
    """The text a row serves for this English, or None (fall back to English)."""
    if row.corrected_text is not None:
        text = row.corrected_text
    elif row.state == "machine" and row.machine_text is not None and row.source_hash == source_hash(english):
        text = row.machine_text
    else:
        return None
    return text if placeholders(text) == placeholders(english) and well_formed(text) else None


def _rows(conn: sa.Connection, language: str, keys: list[str] | None = None):
    sql = "SELECT key, machine_text, source_hash, state, corrected_text FROM translations WHERE language = :language"
    params: dict = {"language": language}
    if keys is not None:
        sql += " AND key = ANY(:keys)"
        params["keys"] = keys
    return conn.execute(sa.text(sql), params).all()


def text(conn: sa.Connection, key: str, language: str | None, *, english: str | None = None) -> str:
    """The text Guests see for `key` in `language`: correction, else current machine text, else English.

    `english` overrides where the English comes from (the catalogue, else the registered source)."""
    english = english if english is not None else _english(conn, key)
    if language not in TRANSLATED:
        return english
    rows = _rows(conn, language, [key])
    served = _served(rows[0], english) if rows else None
    if served is None:
        if rows:  # there is a translation, but it can't be used: say which, never what it says
            log.info("translation fallback key=%s language=%s", key, language)
        return english
    return served


def fill(template: str, values: dict) -> str:
    """Fill `{name}` placeholders in one pass (a value is never filled into); a missing value is empty."""
    missing = [name for name in placeholders(template) if name not in values]
    if missing:
        log.info("placeholder values missing names=%s", ",".join(missing))
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), template)


def render(conn: sa.Connection, key: str, language: str | None, values: dict | None = None) -> str:
    """Choose the text for the language, then fill the placeholders (never the other way round)."""
    return fill(text(conn, key, language), values or {})


def render_message(conn: sa.Connection, name: str, language: str | None, values: dict | None = None) -> Message:
    """A catalogue message, `message.<name>.subject` and `.body`, for a Household's Preferred Language."""
    return Message(
        render(conn, f"message.{name}.subject", language, values),
        render(conn, f"message.{name}.body", language, values),
    )


def bundle(conn: sa.Connection, language: str) -> dict[str, str]:
    """{key: text} for every current catalogue key that has usable text in `language`."""
    entries = catalogue()
    if language == "en":
        return {key: entry.english for key, entry in entries.items()}
    served = {}
    for row in _rows(conn, language, list(entries)):
        text_ = _served(row, entries[row.key].english)
        if text_ is not None:
            served[row.key] = text_
    return dict(sorted(served.items()))


def save_machine(conn: sa.Connection, key: str, language: str, machine_text: str, english: str | None = None) -> None:
    """Record machine text made from `english` (default: the key's current English), state `machine`.
    A correction is untouched."""
    conn.execute(
        sa.text(
            "INSERT INTO translations (key, language, machine_text, source_hash, state)"
            " VALUES (:key, :language, :text, :hash, 'machine')"
            " ON CONFLICT (key, language) DO UPDATE SET machine_text = EXCLUDED.machine_text,"
            " source_hash = EXCLUDED.source_hash, state = 'machine', updated_at = now()"
        ),
        {"key": key, "language": language, "text": machine_text, "hash": source_hash(english if english is not None else _english(conn, key))},
    )


def usable(translated: object, english: str) -> bool:
    """A machine result can be served: text, well formed, the same placeholders as its English."""
    return (
        isinstance(translated, str)
        and bool(translated.strip())
        and well_formed(translated)
        and placeholders(translated) == placeholders(english)
    )


def _mark(conn: sa.Connection, key: str, language: str, state: str, english: str | None = None) -> None:
    """Set a row's state (`pending`, `failed`), keeping its machine text and any correction.
    `failed` records the English it failed on, so the sync doesn't retry the same English."""
    conn.execute(
        sa.text(
            "INSERT INTO translations (key, language, state, source_hash) VALUES (:key, :language, :state, :hash)"
            " ON CONFLICT (key, language) DO UPDATE SET state = EXCLUDED.state,"
            " source_hash = COALESCE(EXCLUDED.source_hash, translations.source_hash), updated_at = now()"
        ),
        {"key": key, "language": language, "state": state, "hash": source_hash(english) if english else None},
    )


def machine_translate(engine: sa.Engine, translator, work: dict[str, list[tuple[str, str]]]) -> dict[str, int]:
    """Translate (key, English) pairs per language in batches; save usable results, mark the rest.

    A provider failure (or a result of the wrong length) leaves its batch `pending`; a result
    that lost a placeholder is `failed` and the string stays English. Never raises for either."""
    counts = {"translated": 0, "pending": 0, "failed": 0}
    for language, items in work.items():
        for start in range(0, len(items), MAX_TRANSLATION_BATCH):
            batch = items[start : start + MAX_TRANSLATION_BATCH]
            try:
                results = translator.translate([english for _, english in batch], language)
                if not isinstance(results, list) or len(results) != len(batch):
                    raise ProviderError("the translator returned the wrong number of texts")
            except Exception as error:  # noqa: BLE001 - any failure leaves the batch pending
                log.warning("translation failed language=%s texts=%d error=%s", language, len(batch), type(error).__name__)
                with engine.begin() as conn:
                    for key, _ in batch:
                        _mark(conn, key, language, "pending")
                counts["pending"] += len(batch)
                continue
            with engine.begin() as conn:
                for (key, english), result in zip(batch, results):
                    if usable(result, english):
                        save_machine(conn, key, language, result, english)
                        counts["translated"] += 1
                    else:
                        _mark(conn, key, language, "failed", english)
                        counts["failed"] += 1
            log.info("translated language=%s texts=%d", language, len(batch))
    return counts


def sync_catalogue(engine: sa.Engine, translator, entries: dict[str, Entry] | None = None) -> dict:
    """Bring the store in line with the Catalogue and translate what is new or changed. Idempotent.

    New keys and keys whose English changed are translated into kn, ta and hi; unchanged ones are
    skipped (a second run calls the provider zero times); keys gone from the catalogue are marked
    retired but kept, so the previous Release still finds its text. A correction is never touched,
    but one whose English changed is flagged `english_changed`. Pending strings (an earlier
    provider failure) are retried; failed ones (a lost placeholder) wait for a retry or new English."""
    entries = catalogue() if entries is None else entries
    report = {"keys": len(entries), "translated": 0, "unchanged": 0, "pending": 0, "failed": 0,
              "retired": 0, "unretired": 0, "flagged": 0}
    work: dict[str, list[tuple[str, str]]] = {language: [] for language in TRANSLATED}
    with engine.begin() as conn:
        conn.execute(sa.text("SELECT pg_advisory_xact_lock(hashtext('translate-catalogue'))"))
        existing = {
            row.key: row
            for row in conn.execute(
                sa.text("SELECT key, english, note, legal, retired_at FROM translation_sources WHERE origin = 'catalogue'")
            )
        }
        for key, entry in entries.items():
            old = existing.get(key)
            params = {"key": key, "english": entry.english, "note": entry.note,
                      "placeholders": list(entry.placeholders), "legal": entry.legal}
            if old is None:
                conn.execute(
                    sa.text(
                        "INSERT INTO translation_sources (key, english, note, placeholders, legal, origin)"
                        " VALUES (:key, :english, :note, :placeholders, :legal, 'catalogue')"
                    ),
                    params,
                )
                continue
            if old.retired_at is not None:
                report["unretired"] += 1
            if (old.english, old.note, old.legal, old.retired_at) != (entry.english, entry.note, entry.legal, None):
                conn.execute(
                    sa.text(
                        "UPDATE translation_sources SET english = :english, note = :note, placeholders = :placeholders,"
                        " legal = :legal, retired_at = NULL, updated_at = now() WHERE key = :key"
                    ),
                    params,
                )
            if old.english != entry.english:
                report["flagged"] += conn.execute(
                    sa.text(
                        "UPDATE translations SET english_changed = true, updated_at = now()"
                        " WHERE key = :key AND corrected_text IS NOT NULL"
                    ),
                    {"key": key},
                ).rowcount
        report["retired"] = conn.execute(
            sa.text(
                "UPDATE translation_sources SET retired_at = now(), updated_at = now()"
                " WHERE origin = 'catalogue' AND retired_at IS NULL AND NOT (key = ANY(:keys))"
            ),
            {"keys": list(entries)},
        ).rowcount
        rows = {
            (row.key, row.language): row
            for row in conn.execute(
                sa.text("SELECT key, language, source_hash, state FROM translations WHERE key = ANY(:keys)"),
                {"keys": list(entries)},
            )
        }
    for key, entry in entries.items():
        current = source_hash(entry.english)
        for language in TRANSLATED:
            row = rows.get((key, language))
            if row is not None and row.source_hash == current and row.state in ("machine", "failed"):
                report["unchanged"] += 1
            else:
                work[language].append((key, entry.english))
    for name, count in machine_translate(engine, translator, work).items():
        report[name] += count
    log.info("catalogue sync %s", " ".join(f"{name}={value}" for name, value in report.items()))
    return report


# ---- Routes -------------------------------------------------------------------------------------


def translations_router(engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/translations/{language}")
    def get_bundle(language: str, request: Request):
        """Public (route policy): catalogue text only, which holds no Guest data by construction."""
        if language not in LANGUAGES:
            return JSONResponse({"error": "unknown_language"}, status_code=404)
        with engine.connect() as conn:
            body = json.dumps(bundle(conn, language), ensure_ascii=False, sort_keys=True).encode()
        etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
        headers = {"ETag": etag, "Cache-Control": f"public, max-age={BUNDLE_MAX_AGE}"}
        if etag in [tag.strip() for tag in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        return Response(body, media_type="application/json", headers=headers)

    return router
