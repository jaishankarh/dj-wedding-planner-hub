"""Invoice and bill files: written by the API, read through short-lived links (Spec 7.1, #238; ADR-033).

A browser never posts to S3 (the app's CSP blocks it on staging and production), so a file comes to the
API as a multipart upload, at most `uploads.MAX_UPLOAD_BYTES`, and the API writes it to the private bucket:

    stored = await store_private_upload(storage, "invoices/", upload_file)   # StoredUpload(key, size, content_type)
    url = read_link(storage, stored.key)                                      # works for at most 5 minutes

`store_private_upload` reads at most the cap (`UploadTooLarge` before anything is stored), allows only PDF,
JPEG and PNG whose first bytes match what they claim, and names the file `<prefix><128-bit random id>/<ascii-safe name>`.
The person's own file name belongs in the database, never in the key. This module logs nothing: callers
log the ids of what they stored, never a key or a file name.
"""

from __future__ import annotations

from dataclasses import dataclass

from .providers import (
    PRIVATE_LINK_SECONDS,
    PRIVATE_UPLOAD_PREFIXES,
    ObjectStorage,
    check_private_upload_key,
    private_upload_key,
)
from .uploads import read_capped

# Content type -> the leading bytes a real file of that type has.
ALLOWED_TYPES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
}


class PrivateUploadRefused(Exception):
    """A file the API won't store. `code`: `type_not_allowed`, `content_mismatch` or `empty_file`."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class StoredUpload:
    key: str
    size: int
    content_type: str


def check_private_upload(data: bytes, content_type: str) -> str:
    """The normalised content type of an acceptable file; raises `PrivateUploadRefused` otherwise."""
    kind = (content_type or "").split(";")[0].strip().lower()
    if kind not in ALLOWED_TYPES:
        raise PrivateUploadRefused("type_not_allowed")
    if not data:
        raise PrivateUploadRefused("empty_file")
    if not data.startswith(ALLOWED_TYPES[kind]):
        raise PrivateUploadRefused("content_mismatch")
    return kind


async def store_private_upload(storage: ObjectStorage, prefix: str, upload) -> StoredUpload:
    """Read the uploaded file (capped), check it and write it to the private bucket; nothing is stored on a refusal.

    Raises `UploadTooLarge` (over the cap), `PrivateUploadRefused`, or `ProviderError` (unknown prefix or storage failure)."""
    if prefix not in PRIVATE_UPLOAD_PREFIXES:
        private_upload_key(prefix, "")  # raises ProviderError for an unknown prefix, before the file is read
    data = await read_capped(upload)
    kind = check_private_upload(data, upload.content_type or "")
    key = private_upload_key(prefix, upload.filename or "")
    storage.put("private", key, data, content_type=kind)
    return StoredUpload(key, len(data), kind)


def read_link(storage: ObjectStorage, key: str) -> str:
    """A signed link that serves one invoice or bill for at most 5 minutes; `ProviderError` for any other key."""
    check_private_upload_key(key)
    return storage.link("private", key, expires_in=PRIVATE_LINK_SECONDS)
