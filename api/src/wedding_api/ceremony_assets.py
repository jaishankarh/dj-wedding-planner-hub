"""Ceremony Assets (Spec 3.2, #178): the only writer of asset rows and the only caller of storage for them.

An Admin uploads a Card, Image or Video for a Ceremony straight to the public bucket and the API checks it:

    POST   /api/ceremonies/{ceremony_id}/assets                        start an upload (manage_invitations)
    POST   /api/ceremonies/{ceremony_id}/assets/{asset_id}/confirm     check the stored file (manage_invitations)
    GET    /api/ceremonies/{ceremony_id}/assets                        list (manage_invitations or send_to_circle)
    DELETE /api/ceremonies/{ceremony_id}/assets/{asset_id}             remove an unfinished or failed upload (manage_invitations)

**Start** validates the kind, the file type and the declared size (PDF, JPEG, PNG, WebP up to 15 MB for Cards and
Images; MP4 up to 50 MB for Videos; everything else refused), creates the asset as *uploading* with a random key
(`ceremony-assets/<128-bit id>/<ascii-safe name>`) and returns the storage's upload form, which accepts only that
key, that type and that size range. **Confirm** stats the object and reads its first bytes: a different size or bytes
that are not the declared type delete the object and mark the asset *failed*; otherwise it is *ready* and its
permanent public address is returned. The endpoints are wedding-level: no Household id (ADR-032).

Logs carry ids, kind, size and outcome only: never file names, labels or addresses (ADR-021).
"""

from __future__ import annotations

import logging
import re
import secrets
import unicodedata
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .providers import ObjectNotFound, ProviderError
from .providers.registry import Providers
from .route_policy import parse_uuid, require

log = logging.getLogger("wedding_api.ceremony_assets")

MB = 1024 * 1024
KINDS = ("card", "image", "video")
LABEL_MAX = 80
FILE_NAME_MAX = 200
KEY_PREFIX = "ceremony-assets/"

# content type -> (extension, check of the first bytes, cap in bytes)
_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
ALLOWED_TYPES = {
    "application/pdf": (".pdf", 15 * MB),
    "image/jpeg": (".jpg", 15 * MB),
    "image/png": (".png", 15 * MB),
    "image/webp": (".webp", 15 * MB),
    "video/mp4": (".mp4", 50 * MB),
}
TYPES_BY_KIND = {"card": ("application/pdf", *_IMAGE_TYPES), "image": ("application/pdf", *_IMAGE_TYPES), "video": ("video/mp4",)}
HEAD_BYTES = 16

FAILURES = {
    "size_mismatch": "The file that arrived is not the size you chose. Remove it and upload again.",
    "type_mismatch": "The file that arrived is not the type you chose. Remove it and upload again.",
    "content_mismatch": "The file's contents don't match its type, so it was removed. Upload a real PDF, JPEG, PNG, WebP or MP4.",
}


class AssetError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code, self.status = code, status


def matches_type(content_type: str, head: bytes) -> bool:
    """Do the first bytes look like the declared type (magic numbers)?"""
    if content_type == "application/pdf":
        return head.startswith(b"%PDF-")
    if content_type == "image/jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if content_type == "video/mp4":
        return head[4:8] == b"ftyp"
    return False


def safe_file_name(original: str, content_type: str) -> str:
    """An ASCII-safe name for the key: letters, digits, dot, dash and underscore, ending in the type's extension."""
    ascii_only = unicodedata.normalize("NFKD", original).encode("ascii", "ignore").decode()
    stem = ascii_only.rsplit(".", 1)[0] if "." in ascii_only else ascii_only
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-_")[:60] or "file"
    return stem + ALLOWED_TYPES[content_type][0]


def new_key(original: str, content_type: str) -> str:
    return f"{KEY_PREFIX}{secrets.token_hex(16)}/{safe_file_name(original, content_type)}"


# ---- Reads ---------------------------------------------------------------------------------------

_SELECT = (
    "SELECT a.id, a.ceremony_id, a.kind, a.label, a.status, a.failure_code, a.storage_key, a.content_type, a.size_bytes,"
    " a.original_file_name, a.uploaded_at, u.name AS uploaded_by FROM ceremony_assets a JOIN users u ON u.id = a.uploaded_by"
)


def _shape(row, storage) -> dict:
    shaped = {
        "id": str(row.id),
        "ceremony_id": str(row.ceremony_id),
        "kind": row.kind,
        "label": row.label,
        "status": row.status,
        "content_type": row.content_type,
        "size": row.size_bytes,
        "file_name": row.original_file_name,
        "uploaded_by": row.uploaded_by,
        "uploaded_at": row.uploaded_at.isoformat(),
        "address": storage.public_address("public", row.storage_key) if row.status == "ready" else None,
        "failure": None,
    }
    if row.status == "failed":
        shaped["failure"] = {"code": row.failure_code, "message": FAILURES.get(row.failure_code, "The upload failed.")}
    return shaped


def _ceremony_exists(conn: sa.Connection, ceremony_id) -> bool:
    return ceremony_id is not None and conn.execute(
        sa.text("SELECT 1 FROM ceremonies WHERE id = :id AND removed_at IS NULL"), {"id": ceremony_id}
    ).first() is not None


def assets(conn: sa.Connection, storage, ceremony_id) -> list[dict]:
    """Every asset of the Ceremony, oldest first. Raises `AssetError("not_found", 404)` for an unknown Ceremony."""
    if not _ceremony_exists(conn, ceremony_id):
        raise AssetError("not_found", 404)
    rows = conn.execute(
        sa.text(_SELECT + " WHERE a.ceremony_id = :c ORDER BY a.uploaded_at, a.id"), {"c": ceremony_id}
    ).all()
    return [_shape(r, storage) for r in rows]


def _asset_row(conn: sa.Connection, ceremony_id, asset_id, lock: bool = False):
    if ceremony_id is None or asset_id is None:
        return None
    sql = _SELECT + " WHERE a.id = :id AND a.ceremony_id = :c" + (" FOR UPDATE OF a" if lock else "")
    return conn.execute(sa.text(sql), {"id": asset_id, "c": ceremony_id}).one_or_none()


# ---- Writes --------------------------------------------------------------------------------------


def _text(value, limit: int, code: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise AssetError(code)
    return value.strip()


def start(conn: sa.Connection, storage, ceremony_id, body, by) -> tuple[dict, object]:
    """Create the asset as *uploading* and return it with the storage's upload form."""
    if not isinstance(body, dict) or set(body) != {"kind", "label", "file_name", "content_type", "size"}:
        raise AssetError("invalid_request")
    if not _ceremony_exists(conn, ceremony_id):
        raise AssetError("not_found", 404)
    kind = body["kind"]
    if kind not in KINDS:
        raise AssetError("unknown_kind")
    label = _text(body["label"], LABEL_MAX, "invalid_label")
    file_name = _text(body["file_name"], FILE_NAME_MAX, "invalid_file_name")
    content_type = body["content_type"]
    if content_type not in TYPES_BY_KIND[kind]:
        raise AssetError("type_not_allowed")
    size = body["size"]
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise AssetError("invalid_size")
    if size > ALLOWED_TYPES[content_type][1]:
        raise AssetError("too_large")
    key = new_key(file_name, content_type)
    asset_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, storage_key, content_type, size_bytes, original_file_name, uploaded_by)"
            " VALUES (:id, :c, :kind, :label, :key, :type, :size, :name, :by)"
        ),
        {"id": asset_id, "c": ceremony_id, "kind": kind, "label": label, "key": key, "type": content_type, "size": size,
         "name": file_name, "by": by.id},
    )
    filename = key.rsplit("/", 1)[1]
    form = storage.upload_form("public", key, content_type, f'inline; filename="{filename}"', max_size=size, min_size=size)
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage), form


def confirm(conn: sa.Connection, storage, ceremony_id, asset_id) -> tuple[dict, str | None]:
    """Check the stored file. Returns the asset and, if it failed, the failure code (the object is then deleted)."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.status == "ready":
        return _shape(row, storage), None
    if row.status == "failed":
        raise AssetError("already_failed", 409)
    try:
        info = storage.stat("public", row.storage_key)
    except ObjectNotFound:
        raise AssetError("not_uploaded", 409) from None
    failure = None
    if info.size != row.size_bytes:
        failure = "size_mismatch"
    elif info.content_type != row.content_type:
        failure = "type_mismatch"
    elif not matches_type(row.content_type, storage.first_bytes("public", row.storage_key, HEAD_BYTES)):
        failure = "content_mismatch"
    if failure:
        storage.delete("public", row.storage_key)
        conn.execute(sa.text("UPDATE ceremony_assets SET status = 'failed', failure_code = :f WHERE id = :id"), {"f": failure, "id": row.id})
    else:
        conn.execute(sa.text("UPDATE ceremony_assets SET status = 'ready', confirmed_at = now() WHERE id = :id"), {"id": row.id})
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage), failure


def remove(conn: sa.Connection, storage, ceremony_id, asset_id) -> str:
    """Remove an unfinished or failed upload (row and any stored object). A ready asset is not removed here."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.status == "ready":
        raise AssetError("asset_is_ready", 409)
    storage.delete("public", row.storage_key)
    conn.execute(sa.text("DELETE FROM ceremony_assets WHERE id = :id"), {"id": row.id})
    return row.kind


def seed_asset(conn: sa.Connection, storage, *, asset_id, ceremony_id, kind, label, file_name, content_type, data: bytes, by) -> None:
    """Add a ready asset with its file (the seed's way in: no upload form). The key is fixed by the id so a re-seed
    puts back a missing file and adds no row twice; real uploads always get a random key."""
    key = f"{KEY_PREFIX}{asset_id.hex}/{safe_file_name(file_name, content_type)}"
    try:
        storage.stat("public", key)
    except ObjectNotFound:
        storage.put("public", key, data, content_type=content_type)
    conn.execute(
        sa.text(
            "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name,"
            " uploaded_by, confirmed_at) SELECT :id, :c, :kind, :label, 'ready', :key, :type, :size, :name, :by, now()"
            " WHERE EXISTS (SELECT 1 FROM ceremonies WHERE id = :c) AND EXISTS (SELECT 1 FROM users WHERE id = :by)"
            " ON CONFLICT DO NOTHING"
        ),
        {"id": asset_id, "c": ceremony_id, "kind": kind, "label": label, "key": key, "type": content_type, "size": len(data),
         "name": file_name, "by": by},
    )


# ---- Routes --------------------------------------------------------------------------------------


def _refusal(error: AssetError) -> JSONResponse:
    return JSONResponse({"error": error.code}, status_code=error.status)


async def _json(request: Request):
    try:
        return await request.json()
    except ValueError:
        return None


def ceremony_assets_router(engine: sa.Engine, providers: Providers) -> APIRouter:
    from .route_policy import require_any

    router = APIRouter()
    storage = providers.storage

    @router.get("/api/ceremonies/{ceremony_id}/assets")
    def the_assets(ceremony_id: str, viewer=require_any("manage_invitations", "send_to_circle")):
        try:
            with engine.connect() as conn:
                return {"assets": assets(conn, storage, parse_uuid(ceremony_id))}
        except AssetError as error:
            return _refusal(error)

    @router.post("/api/ceremonies/{ceremony_id}/assets", status_code=201)
    async def start_upload(ceremony_id: str, request: Request, actor=require("manage_invitations")):
        body = await _json(request)
        try:
            with engine.begin() as conn:
                asset, form = start(conn, storage, parse_uuid(ceremony_id), body, actor)
        except (AssetError, ProviderError) as error:
            code = error.code if isinstance(error, AssetError) else "storage_unavailable"
            log.info("ceremony asset refused code=%s by=%s", code, actor.id)
            return _refusal(error) if isinstance(error, AssetError) else JSONResponse({"error": code}, status_code=502)
        log.info("ceremony asset upload started asset=%s ceremony=%s kind=%s size=%s by=%s", asset["id"], ceremony_id, asset["kind"], asset["size"], actor.id)
        return JSONResponse(
            {"asset": asset, "upload": {"url": form.url, "fields": form.fields, "expires_at": form.expires_at}}, status_code=201
        )

    @router.post("/api/ceremonies/{ceremony_id}/assets/{asset_id}/confirm")
    def confirm_upload(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        try:
            with engine.begin() as conn:
                asset, failure = confirm(conn, storage, parse_uuid(ceremony_id), parse_uuid(asset_id))
        except AssetError as error:
            log.info("ceremony asset confirm refused code=%s by=%s", error.code, actor.id)
            return _refusal(error)
        log.info("ceremony asset confirmed asset=%s ceremony=%s kind=%s size=%s outcome=%s by=%s", asset["id"], ceremony_id, asset["kind"], asset["size"], failure or "ready", actor.id)
        if failure:
            return JSONResponse({"error": "upload_failed", "reason": failure, "message": asset["failure"]["message"], "asset": asset}, status_code=422)
        return asset

    @router.delete("/api/ceremonies/{ceremony_id}/assets/{asset_id}", status_code=204)
    def remove_upload(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        try:
            with engine.begin() as conn:
                kind = remove(conn, storage, parse_uuid(ceremony_id), parse_uuid(asset_id))
        except AssetError as error:
            log.info("ceremony asset remove refused code=%s by=%s", error.code, actor.id)
            return _refusal(error)
        log.info("ceremony asset removed asset=%s ceremony=%s kind=%s by=%s", asset_id, ceremony_id, kind, actor.id)
        return Response(status_code=204)

    return router
