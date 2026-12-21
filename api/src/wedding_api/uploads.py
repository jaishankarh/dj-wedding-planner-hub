"""The one upload cap (ADR-033): every file a browser uploads goes through the API, at most `MAX_UPLOAD_BYTES`.

Lambda's request payload limit is 6 MB *after* base64 encoding of a binary body, so 4 MB is the most that fits with
room for the form around it. Anything bigger is not uploaded (videos and albums go in as links). The web app mirrors the
number in `web/src/uploads.ts` (`MAX_UPLOAD_BYTES`); a test keeps the two equal.

A route that takes a file calls `declared_too_large(request)` before reading the body and `read_capped(file)` for the
file, and answers `too_large_response()` on `UploadTooLarge`. Nothing is stored before the cap is checked.
"""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
# Bytes a request may carry beyond the file (form fields, multipart boundaries).
FORM_OVERHEAD_BYTES = 64 * 1024
TOO_LARGE_CODE = "file_too_large"


class UploadTooLarge(Exception):
    pass


def declared_too_large(request: Request) -> bool:
    """Does the request's own Content-Length already say it is over the cap? (Then refuse without reading it.)"""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        return False
    return declared > MAX_UPLOAD_BYTES + FORM_OVERHEAD_BYTES


async def read_capped(upload, cap: int = MAX_UPLOAD_BYTES) -> bytes:
    """The uploaded file's bytes, reading at most `cap + 1` of them; raises `UploadTooLarge` if there are more than `cap`."""
    data = await upload.read(cap + 1)
    if len(data) > cap:
        raise UploadTooLarge
    return data


def too_large_response() -> JSONResponse:
    """`413 {"error": "file_too_large"}`: never echoes the file name, label or content."""
    return JSONResponse({"error": TOO_LARGE_CODE}, status_code=413)
