"""Ceremony Assets (Spec 3.2, #178): the only writer of asset rows and the only caller of storage for them.

An Admin uploads a Card, Image or Video for a Ceremony through the API (ADR-033) and the API checks it:

    POST   /api/ceremonies/{ceremony_id}/assets                        upload one file, multipart (manage_invitations)
    GET    /api/ceremonies/{ceremony_id}/assets                        list (manage_invitations or send_to_circle)
    DELETE /api/ceremonies/{ceremony_id}/assets/{asset_id}             remove a leftover unfinished or failed row (manage_invitations)

and, to keep them right (#179, all manage_invitations except the last):

    PATCH  /api/ceremonies/{ceremony_id}/assets/{asset_id}             edit label, kind and language
    PUT    /api/ceremonies/{ceremony_id}/assets/order                  reorder
    POST   /api/ceremonies/{ceremony_id}/assets/{asset_id}/shared-by-default     mark Shared by default (DELETE clears it)
    POST   /api/ceremonies/{ceremony_id}/assets/{asset_id}/retire      hide from every picker; the address keeps serving
    POST   /api/ceremonies/{ceremony_id}/assets/{asset_id}/restore     bring a Retired asset back
    POST   /api/ceremonies/{ceremony_id}/assets/{asset_id}/delete-file delete the file for good (delete_ceremony_asset_files: Super Admin only)

`ready_assets(conn, storage, ceremony_ids, language=None)` is the read interface later specs call (no HTTP endpoint).

**Upload** takes the file with `kind`, `label` and optionally `language` as one multipart request, checks the kind,
label, language, type (PDF, JPEG, PNG, WebP for Cards and Images; MP4 for Videos; everything else refused), the size
(at most `uploads.MAX_UPLOAD_BYTES`, 4 MB: Lambda's 6 MB request limit counts the body after base64 encoding, ADR-033) and the
file's first bytes, then writes it to the public bucket through the storage provider under a random key
(`ceremony-assets/<128-bit id>/<ascii-safe name>`) and answers with the *ready* asset and its permanent public
address. A refused file is never stored and leaves no row. The endpoints are wedding-level: no Household id (ADR-032).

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

from . import ceremonies, schedule_changes
from .providers import ObjectNotFound, ProviderError
from .providers.registry import Providers
from .route_policy import parse_uuid, require
from .uploads import MAX_UPLOAD_BYTES, UploadTooLarge, declared_too_large, read_capped, too_large_response

log = logging.getLogger("wedding_api.ceremony_assets")

MB = 1024 * 1024
KINDS = ("card", "image", "video")
LANGUAGES = ("en", "kn", "ta", "hi")
LABEL_MAX = 80
FILE_NAME_MAX = 200
KEY_PREFIX = "ceremony-assets/"

# content type -> extension
_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
ALLOWED_TYPES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
}
TYPES_BY_KIND = {"card": ("application/pdf", *_IMAGE_TYPES), "image": ("application/pdf", *_IMAGE_TYPES), "video": ("video/mp4",)}
HEAD_BYTES = 16

# Why an older, unfinished upload failed (rows made before ADR-033 can still carry these).
FAILURES = {
    "size_mismatch": "The file that arrived is not the size you chose. Remove it and upload again.",
    "type_mismatch": "The file that arrived is not the type you chose. Remove it and upload again.",
    "content_mismatch": "The file's contents don't match its type, so it was removed. Upload a real PDF, JPEG, PNG, WebP or MP4.",
}
CONTENT_MISMATCH_MESSAGE = "The file's contents don't match its type. Upload a real PDF, JPEG, PNG, WebP or MP4."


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
    return stem + ALLOWED_TYPES[content_type]


def new_key(original: str, content_type: str) -> str:
    return f"{KEY_PREFIX}{secrets.token_hex(16)}/{safe_file_name(original, content_type)}"


# ---- Reads ---------------------------------------------------------------------------------------

_SELECT = (
    "SELECT a.id, a.ceremony_id, a.kind, a.label, a.status, a.failure_code, a.storage_key, a.content_type, a.size_bytes,"
    " a.original_file_name, a.uploaded_at, a.language, a.position, a.shared_by_default, a.retired_at, a.deleted_at, u.name AS uploaded_by,"
    f" {schedule_changes.confirmed_after_sql('a.ceremony_id', 'a.uploaded_at')} AS before_schedule_change"
    " FROM ceremony_assets a JOIN users u ON u.id = a.uploaded_by"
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
        "language": row.language,
        "position": row.position,
        "shared_by_default": row.shared_by_default,
        "retired": row.retired_at is not None,
        "deleted": row.deleted_at is not None,
        "before_schedule_change": row.before_schedule_change,
        "address": storage.public_address("public", row.storage_key) if row.status == "ready" and row.deleted_at is None else None,
        "failure": None,
    }
    if row.status == "failed":
        shaped["failure"] = {"code": row.failure_code, "message": FAILURES.get(row.failure_code, "The upload failed.")}
    return shaped


def _ceremony_exists(conn: sa.Connection, ceremony_id) -> bool:
    return ceremonies.exists(conn, ceremony_id)


def assets(conn: sa.Connection, storage, ceremony_id) -> list[dict]:
    """Every asset of the Ceremony in its order (position, then upload time). Raises `AssetError("not_found", 404)` for an unknown Ceremony."""
    if not _ceremony_exists(conn, ceremony_id):
        raise AssetError("not_found", 404)
    rows = conn.execute(
        sa.text(_SELECT + " WHERE a.ceremony_id = :c ORDER BY a.position, a.uploaded_at, a.id"), {"c": ceremony_id}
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


def upload(conn: sa.Connection, storage, ceremony_id, fields: dict, file_name: str, content_type: str, data: bytes, by) -> dict:
    """Check the file and its fields, write it to the public bucket and add the asset as *ready* (ADR-033).

    Raises `AssetError` before anything is stored; if the row can't be written after the file, the file is deleted again.
    """
    if not set(fields) <= {"kind", "label", "language"} or not {"kind", "label"} <= set(fields):
        raise AssetError("invalid_request")
    language = fields.get("language") or None
    if language is not None and language not in LANGUAGES:
        raise AssetError("unknown_language")
    if not _ceremony_exists(conn, ceremony_id):
        raise AssetError("not_found", 404)
    kind = fields["kind"]
    if kind not in KINDS:
        raise AssetError("unknown_kind")
    label = _text(fields["label"], LABEL_MAX, "invalid_label")
    file_name = _text(file_name or "", FILE_NAME_MAX, "invalid_file_name")
    if content_type not in TYPES_BY_KIND[kind]:
        raise AssetError("type_not_allowed")
    if len(data) > MAX_UPLOAD_BYTES:
        raise AssetError("file_too_large", 413)
    if not data:
        raise AssetError("invalid_size")
    if not matches_type(content_type, data[:HEAD_BYTES]):
        raise AssetError("content_mismatch")
    key = new_key(file_name, content_type)
    asset_id = uuid.uuid4()
    storage.put("public", key, data, content_type=content_type)
    try:
        conn.execute(
            sa.text(
                "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name,"
                " uploaded_by, confirmed_at, position, language)"
                " VALUES (:id, :c, :kind, :label, 'ready', :key, :type, :size, :name, :by, now(),"
                " (SELECT COALESCE(MAX(position), 0) + 1 FROM ceremony_assets WHERE ceremony_id = :c), :language)"
            ),
            {"id": asset_id, "c": ceremony_id, "kind": kind, "label": label, "key": key, "type": content_type, "size": len(data),
             "name": file_name, "by": by.id, "language": language},
        )
    except Exception:
        storage.delete("public", key)
        raise
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage)


def remove(conn: sa.Connection, storage, ceremony_id, asset_id) -> str:
    """Remove a leftover unfinished or failed upload row (and any stored object); uploads no longer leave any (ADR-033). A ready asset is not removed here."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.status == "ready":
        raise AssetError("asset_is_ready", 409)
    storage.delete("public", row.storage_key)
    conn.execute(sa.text("DELETE FROM ceremony_assets WHERE id = :id"), {"id": row.id})
    return row.kind


def edit(conn: sa.Connection, storage, ceremony_id, asset_id, body) -> tuple[dict, list[str]]:
    """Change label, kind and/or language. Returns the asset and the names of the fields named."""
    if not isinstance(body, dict) or not body or not set(body) <= {"label", "kind", "language"}:
        raise AssetError("invalid_request")
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.deleted_at is not None:
        raise AssetError("asset_deleted", 409)
    changes: dict = {}
    if "label" in body:
        changes["label"] = _text(body["label"], LABEL_MAX, "invalid_label")
    if "kind" in body:
        if body["kind"] not in KINDS:
            raise AssetError("unknown_kind")
        if row.content_type not in TYPES_BY_KIND[body["kind"]]:
            raise AssetError("type_not_allowed")
        changes["kind"] = body["kind"]
    if "language" in body:
        if body["language"] is not None and body["language"] not in LANGUAGES:
            raise AssetError("unknown_language")
        changes["language"] = body["language"]
        if body["language"] != row.language:
            changes["shared_by_default"] = False  # one per language: it gives the flag up rather than clash
    sets = ", ".join(f"{name} = :{name}" for name in changes)
    conn.execute(sa.text(f"UPDATE ceremony_assets SET {sets} WHERE id = :id"), {**changes, "id": row.id})
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage), sorted(body)


def reorder(conn: sa.Connection, storage, ceremony_id, order) -> list[dict]:
    """Put the named assets in this order (positions 1..n). Every id must belong to this Ceremony."""
    if not _ceremony_exists(conn, ceremony_id):
        raise AssetError("not_found", 404)
    ids = [parse_uuid(i) if isinstance(i, str) else None for i in order] if isinstance(order, list) else []
    if not ids or None in ids or len(set(ids)) != len(ids):
        raise AssetError("invalid_order")
    found = conn.execute(
        sa.text("SELECT id FROM ceremony_assets WHERE ceremony_id = :c AND id = ANY(:ids) FOR UPDATE"), {"c": ceremony_id, "ids": ids}
    ).all()
    if len(found) != len(ids):
        raise AssetError("invalid_order")
    for position, asset_id in enumerate(ids, start=1):
        conn.execute(sa.text("UPDATE ceremony_assets SET position = :p WHERE id = :id"), {"p": position, "id": asset_id})
    return assets(conn, storage, ceremony_id)


def set_shared_by_default(conn: sa.Connection, storage, ceremony_id, asset_id, shared: bool) -> dict:
    """Mark (clearing the previous one for the same Ceremony and language in the same transaction) or clear."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if shared:
        if row.deleted_at is not None:
            raise AssetError("asset_deleted", 409)
        if row.status != "ready" or row.retired_at is not None:
            raise AssetError("not_current", 409)
        conn.execute(
            sa.text(
                "UPDATE ceremony_assets SET shared_by_default = false WHERE ceremony_id = :c AND shared_by_default AND id <> :id"
                " AND COALESCE(language, 'any') = COALESCE(:lang, 'any')"
            ),
            {"c": ceremony_id, "id": row.id, "lang": row.language},
        )
    conn.execute(sa.text("UPDATE ceremony_assets SET shared_by_default = :s WHERE id = :id"), {"s": shared, "id": row.id})
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage)


def retire(conn: sa.Connection, storage, ceremony_id, asset_id, by) -> dict:
    """Hide from every picker (its address keeps serving). Gives up Shared by default. Retiring twice is harmless."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.status != "ready":
        raise AssetError("not_ready", 409)
    if row.retired_at is None:
        conn.execute(
            sa.text("UPDATE ceremony_assets SET retired_at = now(), retired_by = :by, shared_by_default = false WHERE id = :id"),
            {"by": by.id, "id": row.id},
        )
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage)


def restore(conn: sa.Connection, storage, ceremony_id, asset_id) -> dict:
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.deleted_at is not None:
        raise AssetError("asset_deleted", 409)
    if row.retired_at is not None:
        conn.execute(sa.text("UPDATE ceremony_assets SET retired_at = NULL, retired_by = NULL WHERE id = :id"), {"id": row.id})
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage)


def delete_file(conn: sa.Connection, storage, ceremony_id, asset_id, by) -> dict:
    """Remove the object for good (Super Admin only, checked by the route). The row stays, deleted and retired."""
    row = _asset_row(conn, ceremony_id, asset_id, lock=True)
    if row is None:
        raise AssetError("not_found", 404)
    if row.status != "ready":
        raise AssetError("not_ready", 409)
    if row.deleted_at is None:
        storage.delete("public", row.storage_key)
        conn.execute(
            sa.text(
                "UPDATE ceremony_assets SET deleted_at = now(), deleted_by = :by, shared_by_default = false,"
                " retired_at = COALESCE(retired_at, now()), retired_by = COALESCE(retired_by, :by) WHERE id = :id"
            ),
            {"by": by.id, "id": row.id},
        )
    return _shape(_asset_row(conn, ceremony_id, asset_id), storage)


def ready_assets(conn: sa.Connection, storage, ceremony_ids, language: str | None = None) -> dict:
    """The read interface (Spec 4.4 and later): for each Ceremony id, its ready, unretired, undeleted assets in order.

    Order: the asset Shared by default for `language` (any-language when `language` is None) first, then
    any-language assets, then the rest, each group by position. Every requested Ceremony is a key (an empty
    list when it has none), keyed exactly as given (text or UUID). Each asset has codes only: id, ceremony_id, kind, language, content_type, size, address.
    """
    ceremony_ids = list(ceremony_ids)
    result: dict = {c: [] for c in ceremony_ids}
    if not ceremony_ids:
        return result
    # Callers may hold ids as text or as UUIDs; the answer is keyed exactly as they asked.
    asked = {uuid.UUID(str(c)): c for c in ceremony_ids}
    rows = conn.execute(
        sa.text(
            "SELECT id, ceremony_id, kind, language, content_type, size_bytes, storage_key FROM ceremony_assets"
            " WHERE ceremony_id = ANY(:ids) AND status = 'ready' AND retired_at IS NULL AND deleted_at IS NULL"
            " ORDER BY CASE WHEN shared_by_default AND COALESCE(language, 'any') = COALESCE(:lang, 'any') THEN 0"
            " WHEN language IS NULL THEN 1 ELSE 2 END, position, uploaded_at, id"
        ),
        {"ids": list(asked), "lang": language},
    ).all()
    for row in rows:
        result[asked[row.ceremony_id]].append(
            {
                "id": str(row.id),
                "ceremony_id": str(row.ceremony_id),
                "kind": row.kind,
                "language": row.language,
                "content_type": row.content_type,
                "size": row.size_bytes,
                "address": storage.public_address("public", row.storage_key),
            }
        )
    return result


def hero_asset(conn: sa.Connection, ceremony_id, language: str) -> sa.Row | None:
    """The Ceremony's Hero Asset for a language: its ready Shared-by-default asset in that language,
    else any-language, else English (`id`, `storage_key`, `content_type`), or None."""
    return conn.execute(
        sa.text(
            "SELECT id, storage_key, content_type FROM ceremony_assets WHERE ceremony_id = :c AND shared_by_default AND status = 'ready'"
            " AND retired_at IS NULL AND deleted_at IS NULL AND (language IS NULL OR language IN (:lang, 'en'))"
            " ORDER BY CASE WHEN language = :lang THEN 0 WHEN language IS NULL THEN 1 ELSE 2 END LIMIT 1"
        ),
        {"c": ceremony_id, "lang": language},
    ).one_or_none()


def seed_asset(
    conn: sa.Connection, storage, *, asset_id, ceremony_id, kind, label, file_name, content_type, data: bytes, by, shared: bool = False
) -> None:
    """Add a ready asset with its file (the seed's way in: no upload form). The key is fixed by the id so a re-seed
    puts back a missing file and adds no row twice; real uploads always get a random key."""
    key = f"{KEY_PREFIX}{asset_id.hex}/{safe_file_name(file_name, content_type)}"
    try:
        storage.stat("public", key)
    except ObjectNotFound:
        storage.put("public", key, data, content_type=content_type)
    if not ceremonies.exists(conn, ceremony_id, include_removed=True):
        return
    conn.execute(
        sa.text(
            "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name,"
            " uploaded_by, confirmed_at, shared_by_default) SELECT :id, :c, :kind, :label, 'ready', :key, :type, :size, :name, :by, now(), :shared"
            " WHERE EXISTS (SELECT 1 FROM users WHERE id = :by)"
            " ON CONFLICT DO NOTHING"
        ),
        {"id": asset_id, "c": ceremony_id, "kind": kind, "label": label, "key": key, "type": content_type, "size": len(data),
         "name": file_name, "by": by, "shared": shared},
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
    async def upload_asset(ceremony_id: str, request: Request, actor=require("manage_invitations")):
        if declared_too_large(request):  # refuse before reading the body
            log.info("ceremony asset refused code=file_too_large by=%s", actor.id)
            return too_large_response()
        try:
            form = await request.form()
        except Exception:  # not multipart, or a broken body
            form = None
        upload_part = form.get("file") if form is not None else None
        try:
            if form is None or not hasattr(upload_part, "read"):
                raise AssetError("invalid_request")
            fields = {name: value for name, value in form.items() if name != "file"}
            if any(not isinstance(value, str) for value in fields.values()) or len(form.getlist("file")) != 1:
                raise AssetError("invalid_request")
            data = await read_capped(upload_part)
            with engine.begin() as conn:
                asset = upload(conn, storage, parse_uuid(ceremony_id), fields, upload_part.filename or "", upload_part.content_type or "", data, actor)
        except UploadTooLarge:
            log.info("ceremony asset refused code=file_too_large by=%s", actor.id)
            return too_large_response()
        except (AssetError, ProviderError) as error:
            code = error.code if isinstance(error, AssetError) else "storage_unavailable"
            log.info("ceremony asset refused code=%s by=%s", code, actor.id)
            if isinstance(error, AssetError):
                body = {"error": error.code}
                if error.code == "content_mismatch":
                    body["message"] = CONTENT_MISMATCH_MESSAGE
                return JSONResponse(body, status_code=error.status)
            return JSONResponse({"error": code}, status_code=502)
        finally:
            if form is not None:
                await form.close()
        log.info("ceremony asset uploaded asset=%s ceremony=%s kind=%s size=%s by=%s", asset["id"], ceremony_id, asset["kind"], asset["size"], actor.id)
        return JSONResponse(asset, status_code=201)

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

    def _keep(action: str, ceremony_id: str, asset_id: str, actor, work):
        """Run one keeping action: refuse with a code or return the asset; log ids, kind and outcome only."""
        try:
            with engine.begin() as conn:
                asset = work(conn, parse_uuid(ceremony_id), parse_uuid(asset_id))
        except AssetError as error:
            log.info("ceremony asset %s refused code=%s by=%s", action, error.code, actor.id)
            return _refusal(error)
        log.info("ceremony asset %s asset=%s ceremony=%s kind=%s by=%s", action, asset["id"], ceremony_id, asset["kind"], actor.id)
        return asset

    @router.patch("/api/ceremonies/{ceremony_id}/assets/{asset_id}")
    async def edit_asset(ceremony_id: str, asset_id: str, request: Request, actor=require("manage_invitations")):
        body = await _json(request)
        fields: list[str] = []

        def work(conn, c, a):
            asset, named = edit(conn, storage, c, a, body)
            fields.extend(named)
            return asset

        result = _keep("edited", ceremony_id, asset_id, actor, work)
        if isinstance(result, dict):
            log.info("ceremony asset edited fields=%s", ",".join(fields))
        return result

    @router.put("/api/ceremonies/{ceremony_id}/assets/order")
    async def reorder_assets(ceremony_id: str, request: Request, actor=require("manage_invitations")):
        body = await _json(request)
        order = body.get("order") if isinstance(body, dict) else None
        try:
            with engine.begin() as conn:
                listed = reorder(conn, storage, parse_uuid(ceremony_id), order)
        except AssetError as error:
            log.info("ceremony asset reorder refused code=%s by=%s", error.code, actor.id)
            return _refusal(error)
        log.info("ceremony asset reordered ceremony=%s count=%s by=%s", ceremony_id, len(order), actor.id)
        return {"assets": listed}

    @router.post("/api/ceremonies/{ceremony_id}/assets/{asset_id}/shared-by-default")
    def share(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        return _keep("shared by default", ceremony_id, asset_id, actor, lambda conn, c, a: set_shared_by_default(conn, storage, c, a, True))

    @router.delete("/api/ceremonies/{ceremony_id}/assets/{asset_id}/shared-by-default")
    def unshare(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        return _keep("no longer shared by default", ceremony_id, asset_id, actor, lambda conn, c, a: set_shared_by_default(conn, storage, c, a, False))

    @router.post("/api/ceremonies/{ceremony_id}/assets/{asset_id}/retire")
    def retire_asset(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        return _keep("retired", ceremony_id, asset_id, actor, lambda conn, c, a: retire(conn, storage, c, a, actor))

    @router.post("/api/ceremonies/{ceremony_id}/assets/{asset_id}/restore")
    def restore_asset(ceremony_id: str, asset_id: str, actor=require("manage_invitations")):
        return _keep("restored", ceremony_id, asset_id, actor, lambda conn, c, a: restore(conn, storage, c, a))

    @router.post("/api/ceremonies/{ceremony_id}/assets/{asset_id}/delete-file")
    def delete_asset_file(ceremony_id: str, asset_id: str, actor=require("delete_ceremony_asset_files")):
        return _keep("file deleted", ceremony_id, asset_id, actor, lambda conn, c, a: delete_file(conn, storage, c, a, actor))

    return router
