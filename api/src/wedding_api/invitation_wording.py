"""The Invitation Message wording (Spec 4.4, #219): the English an Admin may change, one version per
change, translated through Spec 4.2's translatable text.

    version(conn, personal)  the wording's version, recorded on every Dispatch
    keys(conn)           {field: translation key} each line is read from
    in_use(conn)         (version, keys) for the composer, holding off a save until it is done
    fields(conn)         each field's English, default, required placeholders and length limit
    save(conn, ...)      store a changed wording; returns the keys to translate after the commit
    preview_households(conn, reach)

A field left at its default is read from the Catalogue (`message.invitation.*`); a changed one is
registered as staff-written text (`invitation_message.<id>.<field>`). `invitation_wording_versions`
keeps what every version said, so a Dispatch's version can be traced.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from . import translations
from .access import Reach
from .invitations import INVITED_SQL


@dataclass(frozen=True)
class Field:
    required: tuple[str, ...]  # placeholders it must hold, and the only ones it may
    max_length: int
    one_line: bool = False


FIELDS = {
    "subject": Field((), 100, one_line=True),
    "greeting": Field(("household_name",), 150),
    "intro": Field(("ceremonies",), 300),
    "link": Field(("link",), 300),
    "signoff": Field(("sender_name",), 150),
}
# The lines the composer writes itself (Ceremonies and card), part of the default version's hash.
FIXED = ("ceremony", "ceremony_venue", "card", "ceremony_card")
# The lines one Guest's own message words differently (spec #383): the Catalogue's `<name>_guest`, which
# staff don't change.
GUEST_LINES = ("greeting", "link")

OWNER_KIND = "invitation_message"
OWNER_ID = uuid.uuid5(uuid.NAMESPACE_URL, "wedding:invitation-message")
_LOCK = 4_400_219  # one save at a time, so version numbers don't collide


class Invalid(Exception):
    def __init__(self, fields: dict):
        self.fields = fields


def catalogue_key(name: str) -> str:
    return f"message.invitation.{name}"


def default_english(name: str) -> str:
    return translations.catalogue()[catalogue_key(name)].english


def default_version() -> str:
    """A short hash of the Catalogue's wording: the version until it is first changed."""
    english = "\n".join(default_english(name) for name in (*FIELDS, *FIXED))
    return hashlib.sha256(english.encode()).hexdigest()[:12]


def _personal_version(changed) -> str:
    """A short hash of every English line one Guest's own message uses."""
    english = [changed.get(name, default_english(name)) for name in FIELDS if name not in GUEST_LINES]
    english += [default_english(name) for name in (*FIXED, *(f"{name}_guest" for name in GUEST_LINES))]
    return hashlib.sha256("\n".join(english).encode()).hexdigest()[:12]


def _latest(conn: sa.Connection):
    return conn.execute(
        sa.text("SELECT number, version, wording FROM invitation_wording_versions ORDER BY number DESC LIMIT 1")
    ).one_or_none()


def version(conn: sa.Connection, personal: bool = False) -> str:
    """The version of the Household's message, or of one Guest's `personal` one."""
    latest = _latest(conn)
    if personal:
        return _personal_version(latest.wording if latest else {})
    return latest.version if latest else default_version()


def _changed(conn: sa.Connection) -> dict[str, str]:
    """{field: English} of the fields that differ from the default."""
    latest = _latest(conn)
    return dict(latest.wording) if latest else {}


def _keys(changed) -> dict[str, str]:
    return {
        name: translations.owner_key(OWNER_KIND, OWNER_ID, name) if name in changed else catalogue_key(name)
        for name in FIELDS
    }


def keys(conn: sa.Connection) -> dict[str, str]:
    return _keys(_changed(conn))


def in_use(conn: sa.Connection, personal: bool = False) -> tuple[str, dict[str, str]]:
    """(version, keys) for composing a message, read once. A save waits until the caller's
    transaction ends, so the text rendered from the keys is the text that version names."""
    conn.execute(sa.text("SELECT pg_advisory_xact_lock_shared(:k)"), {"k": _LOCK})
    return version(conn, personal), keys(conn)


def fields(conn: sa.Connection) -> list[dict]:
    changed = _changed(conn)
    return [
        {
            "name": name,
            "english": changed.get(name, default_english(name)),
            "default": default_english(name),
            "required": list(field.required),
            "max_length": field.max_length,
            "one_line": field.one_line,
        }
        for name, field in FIELDS.items()
    ]


def _checked(wording) -> dict[str, str]:
    """The wording trimmed, or `Invalid` with one code per field."""
    if not isinstance(wording, dict) or set(wording) != set(FIELDS):
        raise Invalid({"wording": "invalid_wording"})
    values: dict[str, str] = {}
    errors: dict[str, str] = {}
    for name, field in FIELDS.items():
        given = wording[name]
        text = given.replace("\r\n", "\n").strip() if isinstance(given, str) else ""
        values[name] = text
        found = set(translations.placeholders(text))
        if not text:
            errors[name] = "empty"
        elif len(text) > field.max_length:
            errors[name] = "too_long"
        elif field.one_line and "\n" in text:
            errors[name] = "one_line"
        elif not translations.well_formed(text):
            errors[name] = "stray_brace"
        elif set(field.required) - found:
            errors[name] = "missing_placeholder"
        elif found - set(field.required):
            errors[name] = "unknown_placeholder"
    if errors:
        raise Invalid(errors)
    return values


def save(conn: sa.Connection, wording, *, by: uuid.UUID, at: datetime) -> tuple[str, list[str]]:
    """Store `wording` (all five fields) as a new version, in the caller's transaction. Returns the
    version and the translation keys to machine-translate after the commit; the same wording again
    changes nothing."""
    values = _checked(wording)
    changed = {name: text for name, text in values.items() if text != default_english(name)}
    conn.execute(sa.text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK})
    latest = _latest(conn)
    if changed == (dict(latest.wording) if latest else {}):
        return version(conn), []
    number = latest.number + 1 if latest else 1
    said = hashlib.sha256(f"{number}\n{json.dumps(values, sort_keys=True)}".encode()).hexdigest()[:12]
    conn.execute(
        sa.text(
            "INSERT INTO invitation_wording_versions (number, version, wording, saved_by, saved_at)"
            " VALUES (:number, :version, :wording, :by, :at)"
        ).bindparams(sa.bindparam("wording", type_=JSONB)),
        {"number": number, "version": said, "wording": changed, "by": by, "at": at},
    )
    # A field put back to its default leaves the translation edit screen; the others (re)join it.
    translations.remove(conn, OWNER_KIND, OWNER_ID)
    registered = [translations.register(conn, OWNER_KIND, OWNER_ID, name, text) for name, text in changed.items()]
    return said, registered


def stale_corrections(conn: sa.Connection, language: str, field_keys: dict[str, str]) -> set[str]:
    """The fields whose Translation Correction in `language` was made before the English changed."""
    flagged = set(
        conn.execute(
            sa.text(
                "SELECT key FROM translations WHERE language = :l AND key = ANY(:keys)"
                " AND english_changed AND corrected_text IS NOT NULL"
            ),
            {"l": language, "keys": list(field_keys.values())},
        ).scalars()
    )
    return {name for name, key in field_keys.items() if key in flagged}


def preview_households(conn: sa.Connection, reach: Reach) -> list[dict]:
    """The Households in `reach` that are invited to a Ceremony, by name."""
    clause, params = reach.clause("h")
    rows = conn.execute(
        sa.text(
            f"SELECT h.id, h.name FROM households h WHERE {clause} AND h.removed_at IS NULL"
            f" AND EXISTS (SELECT 1 FROM ({INVITED_SQL}) i WHERE i.household_id = h.id)"
            " ORDER BY lower(h.name), h.id"
        ),
        params,
    )
    return [{"id": str(row.id), "name": row.name} for row in rows]
