"""The Invitation Message composer (Spec 4.4, #214; Spec 4.5's Bulk Email sends the same one).

    compose_message(conn, household_id, language, sender_name, link=LINK_PLACEHOLDER, card_address=None, cards=())
    invitation_cards(conn, household_id, language, address_of) -> Cards
    invited_ceremony_ids(conn, household_id) -> [UUID]     Spec 3.3's resolver, at Household level

The message carries the Household's name, its own Ceremonies (every one any of its Guests is
invited to, in programme order, each with its date or "Date to be announced", city and venue if
set), its Household Link and the sender's name: never Guest names, needs or answers. Every fixed
word comes from the Catalogue (`message.invitation.*`, Spec 4.2) in the language asked for, falling
back to English per string. Nothing is stored or logged. `message_version` names the English wording
used, so each Dispatch can record which one it sent.

**Cards** (#216): the Hero Asset (the first invited Ceremony's Shared-by-default asset, Spec 3.2) or,
for a Household marked `send_each_ceremony_asset`, each invited Ceremony's. No choice is stored
here. `text` carries their addresses; `text_without_cards` is for sending the files themselves.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import sqlalchemy as sa

from . import ceremonies, ceremony_assets, translations
from .invitations import household_invitations
from .providers import UNSUBSCRIBE_URL_MARKER

LINK_PLACEHOLDER = "{household_link}"
_KEYS = tuple(
    f"message.invitation.{name}"
    for name in ("subject", "greeting", "intro", "ceremony", "ceremony_venue", "card", "ceremony_card", "link", "signoff")
)


@dataclass(frozen=True)
class Card:
    """One Ceremony Asset going with the message. `ceremony` names it only when each goes separately."""

    id: uuid.UUID
    ceremony_id: uuid.UUID
    ceremony: str | None
    content_type: str
    address: str
    file_name: str


@dataclass(frozen=True)
class Cards:
    each: bool  # the Household's "each Ceremony's card separately"
    cards: tuple[Card, ...]
    missing: tuple[str, ...]  # names of the Ceremonies whose card is wanted but not set


@dataclass(frozen=True)
class InvitationMessage:
    language: str
    subject: str
    text: str
    ceremonies: tuple[dict, ...]  # [{"id", "name"}] as listed, names in the language
    message_version: str
    text_without_cards: str = ""


def message_version() -> str:
    """A short hash of the English wording: it changes whenever any of it does."""
    entries = translations.catalogue()
    return hashlib.sha256("\n".join(entries[k].english for k in _KEYS).encode()).hexdigest()[:12]


def unsubscribe_line(conn: sa.Connection, language: str) -> str:
    """The line under a Bulk Invitation that stops them; the email provider fills in the address."""
    return translations.render(conn, "message.invitation.unsubscribe", language, {"unsubscribe_url": UNSUBSCRIBE_URL_MARKER})


def invited_ceremony_ids(conn: sa.Connection, household_id: uuid.UUID) -> list[uuid.UUID]:
    return [
        c["ceremony_id"]
        for c in household_invitations(conn, household_id)
        if c["invited"] or any(g["invited"] for g in c["guests"])
    ]


def invitation_cards(
    conn: sa.Connection, household_id: uuid.UUID, language: str, address_of: Callable[[str], str]
) -> Cards:
    """What goes with this Household's Invitation in `language` (English if that has none).
    `address_of` turns a public storage key into its address."""
    each = conn.execute(
        sa.text("SELECT send_each_ceremony_asset FROM households WHERE id = :id"), {"id": household_id}
    ).scalar_one()
    invited = invited_ceremony_ids(conn, household_id)
    cards, missing = [], []
    for ceremony_id in invited if each else invited[:1]:
        name = ceremonies.for_guest(conn, ceremony_id, language)["name"]
        asset = ceremony_assets.hero_asset(conn, ceremony_id, language)
        if asset is None:
            missing.append(name)
            continue
        extension = os.path.splitext(asset.storage_key)[1]
        cards.append(
            Card(
                asset.id, ceremony_id, name if each else None, asset.content_type, address_of(asset.storage_key),
                f"invitation-card-{len(cards) + 1}{extension}",
            )
        )
    return Cards(each, tuple(cards), tuple(missing))


def compose_message(
    conn: sa.Connection, household_id: uuid.UUID, language: str, sender_name: str, link: str = LINK_PLACEHOLDER,
    card_address: str | None = None, cards: Sequence[Card] = (),
) -> InvitationMessage:
    name = conn.execute(sa.text("SELECT name FROM households WHERE id = :id"), {"id": household_id}).scalar_one()

    def say(key: str, **values) -> str:
        return translations.render(conn, f"message.invitation.{key}", language, values)

    listed, lines = [], []
    for ceremony_id in invited_ceremony_ids(conn, household_id):
        found = ceremonies.for_guest(conn, ceremony_id, language)
        date = f"{found['date']}, {found['start_time']}" if found["start_time"] else found["date"]
        values = {"ceremony": found["name"], "date": date, "city": found["city"]}
        if found["venue_tba"]:
            lines.append(say("ceremony", **values))
        else:
            lines.append(say("ceremony_venue", venue=found["venue"], **values))
        listed.append({"id": found["id"], "name": found["name"]})
    card_lines = [say("card", address=card_address)] if card_address else []
    card_lines += [
        say("ceremony_card", ceremony=c.ceremony, address=c.address) if c.ceremony else say("card", address=c.address)
        for c in cards
    ]
    opening = [say("greeting", household_name=name), say("intro") + "\n" + "\n".join(lines)]
    ending = [say("link", link=link), say("signoff", sender_name=sender_name)]
    return InvitationMessage(
        language, say("subject"), "\n\n".join(opening + card_lines + ending), tuple(listed), message_version(),
        "\n\n".join(opening + ending),
    )
