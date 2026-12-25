"""The Invitation Message composer (Spec 4.4, #214; Spec 4.5's Bulk Email sends the same one).

    compose_message(conn, household_id, language, sender_name, link=LINK_PLACEHOLDER, card_address=None, guest_id=None)
    invited_ceremony_ids(conn, household_id) -> [UUID]     Spec 3.3's resolver, at Household level

The message carries the Household's name, its own Ceremonies (every one any of its Guests is
invited to, in programme order, each with its date or "Date to be announced", city and venue if
set), its Household Link and the sender's name: never Guest names, needs or answers. Every fixed
word comes from the Catalogue (`message.invitation.*`, Spec 4.2) in the language asked for, falling
back to English per string. Nothing is stored or logged. `message_version` names the English wording
used, so each Dispatch can record which one it sent.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

import sqlalchemy as sa

from . import ceremonies, translations
from .invitations import household_invitations, invited_in_household
from .providers import UNSUBSCRIBE_URL_MARKER

LINK_PLACEHOLDER = "{household_link}"
_KEYS = tuple(
    f"message.invitation.{name}"
    for name in ("subject", "greeting", "intro", "ceremony", "ceremony_venue", "card", "link", "signoff")
)
# The personal variant (spec #383): one Guest's own greeting and link words.
_GUEST_KEYS = tuple(k + "_guest" if k.endswith((".greeting", ".link")) else k for k in _KEYS)


@dataclass(frozen=True)
class InvitationMessage:
    language: str
    subject: str
    text: str
    ceremonies: tuple[dict, ...]  # [{"id", "name"}] as listed, names in the language
    message_version: str


def message_version(personal: bool = False) -> str:
    """A short hash of the English wording (of the Household message, or one Guest's `personal` one): it
    changes whenever any of it does."""
    entries = translations.catalogue()
    keys = _GUEST_KEYS if personal else _KEYS
    return hashlib.sha256("\n".join(entries[k].english for k in keys).encode()).hexdigest()[:12]


def unsubscribe_line(conn: sa.Connection, language: str) -> str:
    """The line under a Bulk Invitation that stops them; the email provider fills in the address."""
    return translations.render(conn, "message.invitation.unsubscribe", language, {"unsubscribe_url": UNSUBSCRIBE_URL_MARKER})


def invited_ceremony_ids(conn: sa.Connection, household_id: uuid.UUID) -> list[uuid.UUID]:
    return [
        c["ceremony_id"]
        for c in household_invitations(conn, household_id)
        if c["invited"] or any(g["invited"] for g in c["guests"])
    ]


def compose_message(
    conn: sa.Connection, household_id: uuid.UUID, language: str, sender_name: str, link: str = LINK_PLACEHOLDER,
    card_address: str | None = None, guest_id: uuid.UUID | None = None,
) -> InvitationMessage:
    """The Household's message, or with `guest_id` that Guest's own (spec #383): their name, only their
    Ceremonies, and `link` is their Guest Link. It names no other Guest."""
    if guest_id is None:
        name = conn.execute(sa.text("SELECT name FROM households WHERE id = :id"), {"id": household_id}).scalar_one()
        ceremony_ids = invited_ceremony_ids(conn, household_id)
    else:
        name = conn.execute(
            sa.text("SELECT name FROM guests WHERE id = :g AND household_id = :h"), {"g": guest_id, "h": household_id}
        ).scalar_one()
        ceremony_ids = invited_in_household(conn, household_id).get(guest_id, [])

    def say(key: str, **values) -> str:
        return translations.render(conn, f"message.invitation.{key}", language, values)

    listed, lines = [], []
    for ceremony_id in ceremony_ids:
        found = ceremonies.for_guest(conn, ceremony_id, language)
        date = f"{found['date']}, {found['start_time']}" if found["start_time"] else found["date"]
        values = {"ceremony": found["name"], "date": date, "city": found["city"]}
        if found["venue_tba"]:
            lines.append(say("ceremony", **values))
        else:
            lines.append(say("ceremony_venue", venue=found["venue"], **values))
        listed.append({"id": found["id"], "name": found["name"]})
    text = "\n\n".join(
        [
            say("greeting", household_name=name) if guest_id is None else say("greeting_guest", guest_name=name),
            say("intro") + "\n" + "\n".join(lines),
            *([say("card", address=card_address)] if card_address else []),
            say("link" if guest_id is None else "link_guest", link=link),
            say("signoff", sender_name=sender_name),
        ]
    )
    return InvitationMessage(language, say("subject"), text, tuple(listed), message_version(guest_id is not None))
