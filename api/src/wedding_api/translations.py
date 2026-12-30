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
    list_strings / correct / revert / retry / history / content_hash   the translation edit screen (#167)

**Translatable text** (#170) is fixed text staff write (Ceremony names now; the Privacy Notice's
families' names, message templates and update text later). Its owner calls, never the provider:

    register(conn, owner_kind, owner_id, field, english)   in the owner's transaction; returns the key
                                                           `<owner_kind>.<owner_id>.<field>`
    translate_owner_text(engine, translator, key)          right after that transaction commits
    remove(conn, owner_kind, owner_id)                     retire it (kept for the previous Release)
    translate_owner_texts(engine, translator)              every pending one (the catalogue sync runs it)

Owner text is read only through `text()` / `render()` by link-scoped responses: never in the bundle.

Fallback is per string: an unknown language, a missing translation, a machine text made from older
English, or a translation whose placeholders differ from the English all give the English. Logs
carry keys, languages and counts only, never text or values (ADR-021).

    GET  /api/translations/{language}                  public: the bundle, with an ETag (answered no-store like every /api response, #152)
    GET  /api/staff/translations                       edit_translations: every string, filters, paged
    PUT  /api/staff/translations/{key}/{language}      edit_translations: a Translation Correction
    POST /api/staff/translations/{key}/{language}/revert   back to the machine text
    POST /api/staff/translations/{key}/{language}/retry    machine-translate a pending or failed one now
    GET  /api/staff/translations/{key}/history         corrections and reverts, newest first
    GET  /api/staff/translation-rules                  manage_permissions: Roles holding Edit Translations by default
    PUT  /api/staff/translation-rules                  change them

Strings marked `legal` are corrected (or reverted, retried) only with Edit Legal Translations too.
"""

from __future__ import annotations

import functools
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import sqlalchemy as sa
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import logs
from .providers import MAX_TRANSLATION_BATCH, ProviderError

# Fields of the translation events: Catalogue keys, languages and counts only, never text (ADR-021).
for _name, _kind in (("owner_kind", "enum"), ("owner_id", "id"), ("owner_texts", "count"),
                     ("owner_translated", "count"), ("owner_pending", "count"), ("owner_failed", "count"),
                     ("key", "enum"), ("language", "enum"), ("code", "enum"), ("texts", "count"), ("translated", "count"),
                     ("keys", "count"), ("unchanged", "count"), ("pending", "count"), ("failed", "count"),
                     ("retired", "count"), ("unretired", "count"), ("flagged", "count")):
    logs.register_field(_name, _kind)

CATALOGUE_PATH = Path(__file__).parent / "catalogue" / "en.json"
LANGUAGES = ("en", "kn", "ta", "hi")
TRANSLATED = ("kn", "ta", "hi")  # English is the source, never stored per language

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
            logs.event("translation fallback", key=key, language=language)
        return english
    return served


def fill(template: str, values: dict) -> str:
    """Fill `{name}` placeholders in one pass (a value is never filled into); a missing value is empty."""
    missing = [name for name in placeholders(template) if name not in values]
    if missing:
        logs.event("placeholder values missing", count=len(missing))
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
                logs.event("translation failed", level="warning", language=language, texts=len(batch), exc=error)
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
            logs.event("translated", language=language, texts=len(batch))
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
    logs.event("catalogue sync", **report)
    return report


# ---- Translatable text: fixed text staff write (#170) -------------------------------------------

_OWNER_PART = re.compile(r"^[a-z][a-z0-9_]*$")
OWNER_NOTES = {
    ("ceremony", "name"): "Name of a Ceremony, written by an Admin; shown to Guests on their links and in messages",
    ("invitation_message", "subject"): "Subject of the Invitation Message a family receives, sent by a person they know.",
    ("invitation_message", "greeting"): "First line of the Invitation Message. {household_name} is the family's name as staff typed it.",
    ("invitation_message", "intro"): "Introduces the Ceremonies the family is invited to; {ceremonies} is the list, on its own line.",
    ("invitation_message", "link"): "Introduces the family's private link; keep {link} on its own line.",
    ("invitation_message", "signoff"): "End of the Invitation Message, signed with the name of the person sending it.",
}


def owner_key(owner_kind: str, owner_id, field: str) -> str:
    """The generated key of one piece of owner text, e.g. `ceremony.<id>.name`. Refuses bad parts."""
    if not isinstance(owner_kind, str) or not _OWNER_PART.match(owner_kind) or owner_kind == "catalogue":
        raise ValueError("owner kind must be lowercase letters, digits and underscores")
    if not isinstance(field, str) or not _OWNER_PART.match(field):
        raise ValueError("field must be lowercase letters, digits and underscores")
    return f"{owner_kind}.{uuid.UUID(str(owner_id))}.{field}"


def register(conn: sa.Connection, owner_kind: str, owner_id, field: str, english: str, note: str | None = None) -> str:
    """Store (or update) the English of a piece of owner text, in the owner's transaction.

    New or changed English is translated by `translate_owner_text` once the transaction commits; the
    same English again changes nothing. A correction is kept, flagged `english_changed` if the English
    changed. A retired one comes back. Never calls the provider."""
    key = owner_key(owner_kind, owner_id, field)
    if not isinstance(english, str) or not english.strip():
        raise ValueError("owner text must not be empty")
    note = note if note is not None else OWNER_NOTES.get((owner_kind, field), "")
    old = conn.execute(
        sa.text("SELECT english, note, retired_at FROM translation_sources WHERE key = :key FOR UPDATE"), {"key": key}
    ).one_or_none()
    params = {"key": key, "english": english, "note": note, "placeholders": list(placeholders(english)),
              "origin": owner_kind, "owner_id": uuid.UUID(str(owner_id))}
    if old is None:
        conn.execute(
            sa.text(
                "INSERT INTO translation_sources (key, english, note, placeholders, origin, owner_id)"
                " VALUES (:key, :english, :note, :placeholders, :origin, :owner_id)"
            ),
            params,
        )
    elif (old.english, old.note, old.retired_at) != (english, note, None):
        conn.execute(
            sa.text(
                "UPDATE translation_sources SET english = :english, note = :note, placeholders = :placeholders,"
                " retired_at = NULL, updated_at = now() WHERE key = :key"
            ),
            params,
        )
        if old.english != english:
            conn.execute(
                sa.text(
                    "UPDATE translations SET english_changed = true, updated_at = now()"
                    " WHERE key = :key AND corrected_text IS NOT NULL"
                ),
                {"key": key},
            )
    return key


def remove(conn: sa.Connection, owner_kind: str, owner_id) -> int:
    """Retire every piece of an owner's text: off the edit screen, but kept for `text()`."""
    return conn.execute(
        sa.text(
            "UPDATE translation_sources SET retired_at = now(), updated_at = now()"
            " WHERE origin = :origin AND owner_id = :owner_id AND retired_at IS NULL"
        ),
        {"origin": owner_kind, "owner_id": uuid.UUID(str(owner_id))},
    ).rowcount


def _owner_work(conn: sa.Connection, keys: list[str] | None = None) -> list[tuple[str, str, str, str, str]]:
    """(key, origin, owner_id, English, language) of owner text not yet translated from its current
    English: no row, older English, or pending. A `failed` one waits for a retry or new English."""
    sql = (
        "SELECT s.key, s.origin, s.owner_id, s.english, l.language, t.source_hash, t.state"
        " FROM translation_sources s CROSS JOIN unnest(CAST(:languages AS text[])) AS l(language)"
        " LEFT JOIN translations t ON t.key = s.key AND t.language = l.language"
        " WHERE s.origin <> 'catalogue' AND s.retired_at IS NULL"
    )
    params: dict = {"languages": list(TRANSLATED)}
    if keys is not None:
        sql += " AND s.key = ANY(:keys)"
        params["keys"] = keys
    work = []
    for row in conn.execute(sa.text(sql + " ORDER BY s.key, l.language"), params):
        if row.state is None or row.state == "pending" or row.source_hash != source_hash(row.english):
            work.append((row.key, row.origin, str(row.owner_id), row.english, row.language))
    return work


def _translate_owner(engine: sa.Engine, translator, work) -> dict[str, int]:
    counts = {"owner_translated": 0, "owner_pending": 0, "owner_failed": 0}
    for key, origin, owner_id, english, language in work:
        result = machine_translate(engine, translator, {language: [(key, english)]})
        outcome = next((name for name in ("translated", "pending", "failed") if result[name]), "pending")
        counts[f"owner_{outcome}"] += 1
        logs.event("owner text translated", owner_kind=origin, owner_id=owner_id, language=language, outcome=outcome)
    return counts


def translate_owner_text(engine: sa.Engine, translator, key: str) -> dict[str, int]:
    """Machine-translate one piece of owner text where its English is new or changed. Call it after the
    owner's transaction commits; a provider failure leaves it pending (served in English), never raises."""
    with engine.connect() as conn:
        work = _owner_work(conn, [key])
    return _translate_owner(engine, translator, work)


def translate_owner_texts(engine: sa.Engine, translator) -> dict[str, int]:
    """Every piece of owner text waiting for translation (the catalogue sync's second half). Idempotent."""
    with engine.connect() as conn:
        work = _owner_work(conn)
        total = conn.execute(
            sa.text("SELECT count(*) FROM translation_sources WHERE origin <> 'catalogue' AND retired_at IS NULL")
        ).scalar_one()
    return {"owner_texts": total, **_translate_owner(engine, translator, work)}


# ---- The translation edit screen (#167) ----------------------------------------------------------

STATES = ("machine", "corrected", "missing", "english_changed", "pending", "failed")
ORIGINS = ("catalogue", "ceremony", "invitation_message")
PER_PAGE_MAX = 200


class EditError(Exception):
    def __init__(self, code: str, status: int = 422, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def _sources(conn: sa.Connection) -> dict[str, dict]:
    """Every editable string: this Release's catalogue, then registered staff-written text not retired."""
    found = {
        key: {"key": key, "english": e.english, "note": e.note, "legal": e.legal, "origin": "catalogue", "owner_id": None}
        for key, e in catalogue().items()
    }
    for row in conn.execute(
        sa.text(
            "SELECT key, english, note, legal, origin, owner_id FROM translation_sources"
            " WHERE origin <> 'catalogue' AND retired_at IS NULL ORDER BY key"
        )
    ):
        found.setdefault(row.key, {"key": row.key, "english": row.english, "note": row.note, "legal": row.legal,
                                   "origin": row.origin, "owner_id": str(row.owner_id) if row.owner_id else None})
    return found


def _source(conn: sa.Connection, key: str) -> dict:
    found = _sources(conn).get(key)
    if found is None:
        raise EditError("not_found", 404)
    return found


def content_hash(conn: sa.Connection, key: str, language: str) -> str:
    """A hash of the text Guests are served for this key and language (Spec 4.1's wording versions)."""
    return hashlib.sha256(text(conn, key, language).encode()).hexdigest()


def _language_view(row, english: str, names: dict) -> dict:
    served = _served(row, english) if row is not None else None
    if row is None:
        state = "missing"
    elif row.corrected_text is not None:
        state = "english_changed" if row.english_changed else "corrected"
    elif row.state in ("pending", "failed"):
        state = row.state
    else:
        state = "machine" if served is not None else "missing"
    shown = served if served is not None else english
    return {
        "text": served,
        "state": state,
        "machine_text": row.machine_text if row is not None else None,
        "corrected_by": names.get(row.corrected_by) if row is not None and row.corrected_by else None,
        "corrected_at": row.corrected_at.isoformat() if row is not None and row.corrected_at else None,
        "hash": hashlib.sha256(shown.encode()).hexdigest(),
    }


def _rows_for(conn: sa.Connection, keys: list[str]) -> dict:
    rows = conn.execute(
        sa.text(
            "SELECT t.key, t.language, t.machine_text, t.source_hash, t.state, t.corrected_text, t.corrected_by,"
            " t.corrected_at, t.english_changed FROM translations t WHERE t.key = ANY(:keys)"
        ),
        {"keys": keys},
    ).all()
    return {(r.key, r.language): r for r in rows}


def _names(conn: sa.Connection) -> dict:
    return dict(conn.execute(sa.text("SELECT id, name FROM users")).all())


def _view(source: dict, rows: dict, names: dict) -> dict:
    return {
        **source,
        "placeholders": list(placeholders(source["english"])),
        "languages": {
            language: _language_view(rows.get((source["key"], language)), source["english"], names)
            for language in TRANSLATED
        },
    }


def string_view(conn: sa.Connection, key: str) -> dict:
    source = _source(conn, key)
    return _view(source, _rows_for(conn, [key]), _names(conn))


def list_strings(conn: sa.Connection, *, language=None, state=None, q=None, origin=None, page=1, per_page=50) -> dict:
    if language is not None and language not in TRANSLATED:
        raise EditError("unknown_language")
    if state is not None and state not in STATES:
        raise EditError("unknown_state")
    if origin is not None and origin not in ORIGINS:
        raise EditError("unknown_origin")
    if page < 1 or not 1 <= per_page <= PER_PAGE_MAX:
        raise EditError("bad_page")
    sources = _sources(conn)
    rows, names = _rows_for(conn, list(sources)), _names(conn)
    languages = [language] if language else list(TRANSLATED)
    needle = (q or "").strip().casefold()
    found = []
    for source in sources.values():
        if origin and source["origin"] != origin:
            continue
        view = _view(source, rows, names)
        if state and not any(view["languages"][lang]["state"] == state for lang in languages):
            continue
        if needle:
            haystack = [source["english"], source["key"]] + [view["languages"][lang]["text"] or "" for lang in languages]
            if not any(needle in text_.casefold() for text_ in haystack):
                continue
        found.append(view)
    start = (page - 1) * per_page
    return {"strings": found[start : start + per_page], "total": len(found), "page": page, "per_page": per_page}


def _record(conn: sa.Connection, key: str, language: str, action: str, old: str | None, new: str | None, by) -> None:
    conn.execute(
        sa.text(
            "INSERT INTO translation_history (key, language, action, old_text, new_text, changed_by)"
            " VALUES (:key, :language, :action, :old, :new, :by)"
        ),
        {"key": key, "language": language, "action": action, "old": old, "new": new, "by": by},
    )


def _check_language(language: str) -> None:
    if language not in TRANSLATED:
        raise EditError("not_found", 404)


def correct(conn: sa.Connection, key: str, language: str, new_text, by) -> dict:
    """A Translation Correction: wins over the machine text, survives syncs, clears `english_changed`.
    Written with its history in the caller's transaction."""
    source = _source(conn, key)
    _check_language(language)
    if not isinstance(new_text, str) or not new_text.strip():
        raise EditError("empty")
    new_text = new_text.strip()
    expected = list(placeholders(source["english"]))
    if not well_formed(new_text) or list(placeholders(new_text)) != expected:
        raise EditError("placeholders_mismatch", expected=expected)
    old = text(conn, key, language, english=source["english"])
    conn.execute(
        sa.text(
            "INSERT INTO translations (key, language, state, corrected_text, corrected_by, corrected_at)"
            " VALUES (:key, :language, 'pending', :text, :by, now())"
            " ON CONFLICT (key, language) DO UPDATE SET corrected_text = EXCLUDED.corrected_text,"
            " corrected_by = EXCLUDED.corrected_by, corrected_at = now(), english_changed = false, updated_at = now()"
        ),
        {"key": key, "language": language, "text": new_text, "by": by},
    )
    _record(conn, key, language, "corrected", old, new_text, by)
    return string_view(conn, key)


def revert(conn: sa.Connection, key: str, language: str, by) -> dict:
    source = _source(conn, key)
    _check_language(language)
    row = conn.execute(
        sa.text("SELECT corrected_text FROM translations WHERE key = :key AND language = :language FOR UPDATE"),
        {"key": key, "language": language},
    ).one_or_none()
    if row is None or row.corrected_text is None:
        raise EditError("not_corrected", 409)
    conn.execute(
        sa.text(
            "UPDATE translations SET corrected_text = NULL, corrected_by = NULL, corrected_at = NULL,"
            " english_changed = false, updated_at = now() WHERE key = :key AND language = :language"
        ),
        {"key": key, "language": language},
    )
    _record(conn, key, language, "reverted", row.corrected_text, text(conn, key, language, english=source["english"]), by)
    return string_view(conn, key)


def retry(engine: sa.Engine, translator, key: str, language: str) -> dict:
    """Machine-translate one pending or failed string now (e.g. Google was down when it was written)."""
    with engine.connect() as conn:
        source = _source(conn, key)
        _check_language(language)
        state = conn.execute(
            sa.text("SELECT state FROM translations WHERE key = :key AND language = :language"),
            {"key": key, "language": language},
        ).scalar_one_or_none()
    if state not in ("pending", "failed"):
        raise EditError("not_pending", 409)
    counts = machine_translate(engine, translator, {language: [(key, source["english"])]})
    logs.event("translation retried", key=key, language=language, translated=counts["translated"])
    with engine.connect() as conn:
        return string_view(conn, key)


def history(conn: sa.Connection, key: str) -> list[dict]:
    _source(conn, key)
    rows = conn.execute(
        sa.text(
            "SELECT h.language, h.action, h.old_text, h.new_text, h.changed_at, u.name FROM translation_history h"
            " JOIN users u ON u.id = h.changed_by WHERE h.key = :key ORDER BY h.changed_at DESC, h.id DESC"
        ),
        {"key": key},
    ).all()
    return [
        {"language": r.language, "action": r.action, "old": r.old_text, "new": r.new_text, "by": r.name, "at": r.changed_at.isoformat()}
        for r in rows
    ]


EDITABLE_DEFAULT_ROLES = ("admin", "inviter", "coordinator")


def read_rules(conn: sa.Connection) -> dict:
    roles = conn.execute(sa.text("SELECT default_roles FROM edit_translations_rules WHERE id = 1")).scalar_one()
    return {"default_roles": sorted(roles)}


def write_rules(conn: sa.Connection, default_roles, by) -> dict:
    if not isinstance(default_roles, list) or any(role not in EDITABLE_DEFAULT_ROLES for role in default_roles):
        raise EditError("unknown_role")
    conn.execute(
        sa.text("UPDATE edit_translations_rules SET default_roles = :roles, updated_at = now(), updated_by = :by WHERE id = 1"),
        {"roles": sorted(set(default_roles)), "by": by},
    )
    return read_rules(conn)


class Correction(BaseModel):
    text: str | None = None


class Rules(BaseModel):
    default_roles: list[str]


# ---- Routes -------------------------------------------------------------------------------------


def translations_router(engine, translator=None) -> APIRouter:
    from .route_policy import Forbidden, refuse, require

    router = APIRouter()

    def failed(error: EditError) -> JSONResponse:
        return JSONResponse({"error": error.code, **error.extra}, status_code=error.status)

    def check_legal(request: Request, user, conn: sa.Connection, key: str) -> None:
        source = _sources(conn).get(key)
        if source and source["legal"] and not request.app.state.access.may(user, "edit_legal_translations"):
            refuse(request, user, "edit_legal_translations")
            raise Forbidden

    @router.get("/api/staff/translations")
    def get_strings(
        request: Request, language: str | None = None, state: str | None = None, q: str | None = None,
        origin: str | None = None, page: int = 1, per_page: int = 50, user=require("edit_translations"),
    ):
        try:
            with engine.connect() as conn:
                body = list_strings(conn, language=language, state=state, q=q, origin=origin, page=page, per_page=per_page)
        except EditError as error:
            return failed(error)
        body["can_edit_legal"] = request.app.state.access.may(user, "edit_legal_translations")
        return body

    @router.put("/api/staff/translations/{key}/{language}")
    def put_correction(key: str, language: str, body: Correction, request: Request, user=require("edit_translations")):
        try:
            with engine.begin() as conn:
                check_legal(request, user, conn, key)
                view = correct(conn, key, language, body.text, user.id)
        except EditError as error:
            logs.event("translation correction refused", key=key, language=language, code=error.code)
            return failed(error)
        logs.event("translation corrected", key=key, language=language, by=user.id)
        return view

    @router.post("/api/staff/translations/{key}/{language}/revert")
    def post_revert(key: str, language: str, request: Request, user=require("edit_translations")):
        try:
            with engine.begin() as conn:
                check_legal(request, user, conn, key)
                view = revert(conn, key, language, user.id)
        except EditError as error:
            return failed(error)
        logs.event("translation reverted", key=key, language=language, by=user.id)
        return view

    @router.post("/api/staff/translations/{key}/{language}/retry")
    def post_retry(key: str, language: str, request: Request, user=require("edit_translations")):
        try:
            with engine.connect() as conn:
                check_legal(request, user, conn, key)
            return retry(engine, translator or request.app.state.providers.translation, key, language)
        except EditError as error:
            return failed(error)

    @router.get("/api/staff/translations/{key}/history")
    def get_history(key: str, user=require("edit_translations")):
        try:
            with engine.connect() as conn:
                return {"key": key, "changes": history(conn, key)}
        except EditError as error:
            return failed(error)

    @router.get("/api/staff/translation-rules")
    def get_rules(user=require("manage_permissions")):
        with engine.connect() as conn:
            return read_rules(conn)

    @router.put("/api/staff/translation-rules")
    def put_rules(body: Rules, user=require("manage_permissions")):
        try:
            with engine.begin() as conn:
                rules = write_rules(conn, body.default_roles, user.id)
        except EditError as error:
            return failed(error)
        logs.event("edit translations rules changed", by=user.id)
        return rules

    @router.get("/api/translations/{language}")
    def get_bundle(language: str, request: Request):
        """Public (route policy): catalogue text only, which holds no Guest data by construction."""
        if language not in LANGUAGES:
            return JSONResponse({"error": "unknown_language"}, status_code=404)
        with engine.connect() as conn:
            body = json.dumps(bundle(conn, language), ensure_ascii=False, sort_keys=True).encode()
        etag = f'"{hashlib.sha256(body).hexdigest()[:32]}"'
        headers = {"ETag": etag}  # the API-wide middleware adds Cache-Control: no-store (#152)
        if etag in [tag.strip() for tag in request.headers.get("if-none-match", "").split(",")]:
            return Response(status_code=304, headers=headers)
        return Response(body, media_type="application/json", headers=headers)

    return router
