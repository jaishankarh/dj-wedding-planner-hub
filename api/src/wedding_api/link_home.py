"""The link pages' home (Spec 4.3, #195): what a Household Link or Guest Link opens on.

    GET /api/link/home?lang=kn     (Magic Link)

    {"kind", "language", "opens_on", "household": {"name"},
     "guests": [{"id", "name", "age_group", "ceremonies": [ceremony id, ...]}],
     "ceremonies": [{"id", "name", "kind", "city", "date", "date_tba", "start_time", "venue", "venue_tba",
                     "assets": [{"id", "kind", "label", "url", "content_type"}],
                     "external_links": {"photo_album"?, "live_stream"?}}]}

Both kinds of link show their one Household; a Guest Link **opens on** its own Guest (`opens_on`, listed
first), because it may answer for the whole Household (ADR-022, 2026-12-20 amendment). Each Guest names
the Ceremonies the Invitation resolver gives them, and `ceremonies` holds each of those once, in
programme order, rendered by `ceremonies.for_guest`, with its Ceremony Assets (`ceremony_assets.ready_assets`
for the page's language: public addresses) and External Links (#206). Only those Ceremonies are asked for, so
nothing of another is sent. A Household that is removed or not accepted, or a
Guest Link whose Guest is removed, answers exactly like an unknown link.

`lang` picks the language of the Ceremonies' text; without it (or one we don't have) it is the
Household's Preferred Language. Nothing here is logged beyond the request line (ADR-021).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends

from . import ceremonies, ceremony_assets, external_links, translations
from .households import Households
from .invitations import invited_in_household
from .magic_links import LinkNotFound, LinkScope, link_scope
from .providers import ObjectStorage


def _ceremonies(conn: sa.Connection, storage: ObjectStorage, ids: list[uuid.UUID], language: str) -> list[dict]:
    assets = ceremony_assets.ready_assets(conn, storage, ids, language)
    labels = ceremony_assets.labels(conn, [a["id"] for found in assets.values() for a in found])
    links = external_links.links_by_ceremony(conn, ids)
    found = []
    for ceremony_id in ids:
        shown = ceremonies.for_guest(conn, ceremony_id, language)
        found.append(
            {
                **{k: v for k, v in shown.items() if k != "dated"},
                "date_tba": not shown["dated"],
                "assets": [
                    {"id": a["id"], "kind": a["kind"], "label": labels[a["id"]], "url": a["address"], "content_type": a["content_type"]}
                    for a in assets[ceremony_id]
                ],
                "external_links": links.get(str(ceremony_id), {}),
            }
        )
    return found


def home(
    conn: sa.Connection, households: Households, storage: ObjectStorage, scope: LinkScope, language: str | None = None
) -> dict | None:
    """The home of this link's Household, or None when there is nothing left to show."""
    if households.link_guest_ids(conn, scope.household_id, scope.guest_id) is None:
        return None
    household = households.for_link(conn, scope.household_id)
    if household is None:
        return None
    guests = household["guests"]
    if scope.guest_id is not None:
        guests = sorted(guests, key=lambda g: g["id"] != scope.guest_id)  # their own first; the rest keep their order
    if language not in translations.LANGUAGES:
        language = household["preferred_language"]
    invited = invited_in_household(conn, scope.household_id)
    wanted = {cid for ids in invited.values() for cid in ids}
    programme = [uuid.UUID(c["id"]) for c in ceremonies.ceremonies(conn)]
    return {
        "kind": scope.kind,
        "language": language,
        "opens_on": str(scope.guest_id) if scope.guest_id is not None else None,
        "household": {"name": household["name"]},
        "guests": [
            {
                "id": str(g["id"]), "name": g["name"], "age_group": g["age_group"],
                "ceremonies": [str(cid) for cid in invited.get(g["id"], [])],
            }
            for g in guests
        ],
        "ceremonies": _ceremonies(conn, storage, [cid for cid in programme if cid in wanted], language),
    }


def link_home_router(engine: sa.Engine, clock: Callable[[], datetime], storage: ObjectStorage) -> APIRouter:
    router = APIRouter()
    households = Households(engine, clock)

    @router.get("/api/link/home")
    def the_home(lang: str | None = None, scope: LinkScope = Depends(link_scope)):
        with engine.connect() as conn:
            found = home(conn, households, storage, scope, lang)
        if found is None:
            raise LinkNotFound
        return found

    return router
