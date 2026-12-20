"""External Links (Spec 3.2, #180): a Ceremony's Photo Album and Live Stream links. The only writer of
`ceremony_external_links`, and the read interface later specs use (Spec 4.3, the Itinerary).

    links_by_ceremony(conn, ceremony_ids)   {ceremony id: {kind: https address}} for several Ceremonies at once
    links_of(conn, ceremony_id, viewer)     one Ceremony's links with who set them and when (staff screen)
    set_link(conn, ceremony_id, kind, body, by)   set or replace one kind
    clear_link(conn, ceremony_id, kind)           remove one kind (clearing nothing is fine)

Kinds are the codes `photo_album` and `live_stream`; display text ("Photo album") belongs to the screens
that show it. Only absolute `https` addresses of at most 2,000 characters are stored, with any host. The app
**never fetches, previews or checks** a link. A refusal never echoes the value, and logs carry the
Ceremony id, kind and outcome only, never an address (ADR-021).

    GET    /api/ceremonies/{ceremony_id}/external-links          manage_invitations or send_to_circle
    PUT    /api/ceremonies/{ceremony_id}/external-links/{kind}   manage_invitations; body {"url": "https://..."}
    DELETE /api/ceremonies/{ceremony_id}/external-links/{kind}   manage_invitations

These endpoints are wedding-level: they take a Ceremony id and no Household id.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .route_policy import parse_uuid, require, require_any

log = logging.getLogger("wedding_api.external_links")

KINDS = ("photo_album", "live_stream")
URL_MAX = 2000


class LinkError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


def checked_url(value) -> str:
    """The address if it is an absolute https address of at most 2,000 characters, else LinkError (no echo)."""
    if not isinstance(value, str) or not value or len(value) > URL_MAX or value != value.strip():
        raise LinkError("invalid_link")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise LinkError("invalid_link")
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        raise LinkError("invalid_link") from None
    if parts.scheme != "https" or not host or not value.startswith("https://"):
        raise LinkError("invalid_link")
    return value


# ---- Reads ---------------------------------------------------------------------------------------


def links_by_ceremony(conn: sa.Connection, ceremony_ids) -> dict[str, dict[str, str]]:
    """Each given Ceremony's External Links by kind code: {ceremony id (text): {kind: address}}.
    A Ceremony with no links is absent. For Spec 4.3 and the Itinerary."""
    ids = [str(i) for i in ceremony_ids]
    if not ids:
        return {}
    rows = conn.execute(
        sa.text(
            "SELECT CAST(ceremony_id AS text) AS ceremony_id, kind, url FROM ceremony_external_links"
            " WHERE CAST(ceremony_id AS text) = ANY(:ids) ORDER BY ceremony_id, kind"
        ),
        {"ids": ids},
    ).all()
    found: dict[str, dict[str, str]] = {}
    for row in rows:
        found.setdefault(row.ceremony_id, {})[row.kind] = row.url
    return found


def links_of(conn: sa.Connection, ceremony_id) -> dict[str, dict | None]:
    rows = conn.execute(
        sa.text(
            "SELECT l.kind, l.url, l.set_at, u.name AS set_by FROM ceremony_external_links l JOIN users u ON u.id = l.set_by"
            " WHERE l.ceremony_id = :c"
        ),
        {"c": ceremony_id},
    ).all()
    by_kind = {r.kind: {"url": r.url, "set_by": r.set_by, "set_at": r.set_at.isoformat()} for r in rows}
    return {kind: by_kind.get(kind) for kind in KINDS}


def _exists(conn: sa.Connection, ceremony_id) -> bool:
    if ceremony_id is None:
        return False
    return conn.execute(sa.text("SELECT 1 FROM ceremonies WHERE id = :c AND removed_at IS NULL"), {"c": ceremony_id}).first() is not None


def _check_target(conn: sa.Connection, ceremony_id, kind) -> None:
    if kind not in KINDS or not _exists(conn, ceremony_id):
        raise LinkError("not_found", 404)


# ---- Writes --------------------------------------------------------------------------------------


def set_link(conn: sa.Connection, ceremony_id, kind: str, body, by) -> None:
    _check_target(conn, ceremony_id, kind)
    if not isinstance(body, dict) or set(body) != {"url"}:
        raise LinkError("invalid_request")
    address = checked_url(body["url"])
    conn.execute(
        sa.text(
            "INSERT INTO ceremony_external_links (ceremony_id, kind, url, set_by) VALUES (:c, :k, :u, :by)"
            " ON CONFLICT (ceremony_id, kind) DO UPDATE SET url = :u, set_by = :by, set_at = now()"
        ),
        {"c": ceremony_id, "k": kind, "u": address, "by": by.id},
    )


def clear_link(conn: sa.Connection, ceremony_id, kind: str) -> None:
    _check_target(conn, ceremony_id, kind)
    conn.execute(sa.text("DELETE FROM ceremony_external_links WHERE ceremony_id = :c AND kind = :k"), {"c": ceremony_id, "k": kind})


# ---- Routes --------------------------------------------------------------------------------------


def external_links_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/ceremonies/{ceremony_id}/external-links")
    def read(ceremony_id: str, actor=require_any("manage_invitations", "send_to_circle")):
        cid = parse_uuid(ceremony_id)
        with engine.connect() as conn:
            if not _exists(conn, cid):
                return JSONResponse({"error": "not_found"}, status_code=404)
            return {"links": links_of(conn, cid)}

    @router.put("/api/ceremonies/{ceremony_id}/external-links/{kind}")
    async def put(ceremony_id: str, kind: str, request: Request, actor=require("manage_invitations")):
        try:
            body = await request.json()
        except ValueError:
            body = None
        cid = parse_uuid(ceremony_id)
        try:
            with engine.begin() as conn:
                set_link(conn, cid, kind, body, actor)
                links = links_of(conn, cid)
        except LinkError as error:
            log.info("external link refused ceremony=%s kind=%s code=%s by=%s", cid, kind if kind in KINDS else "unknown", error.code, actor.id)
            return JSONResponse({"error": error.code}, status_code=error.status)
        log.info("external link set ceremony=%s kind=%s by=%s", cid, kind, actor.id)
        return {"links": links}

    @router.delete("/api/ceremonies/{ceremony_id}/external-links/{kind}")
    def delete(ceremony_id: str, kind: str, actor=require("manage_invitations")):
        cid = parse_uuid(ceremony_id)
        try:
            with engine.begin() as conn:
                clear_link(conn, cid, kind)
                links = links_of(conn, cid)
        except LinkError as error:
            log.info("external link refused ceremony=%s kind=%s code=%s by=%s", cid, kind if kind in KINDS else "unknown", error.code, actor.id)
            return JSONResponse({"error": error.code}, status_code=error.status)
        log.info("external link cleared ceremony=%s kind=%s by=%s", cid, kind, actor.id)
        return {"links": links}

    return router
