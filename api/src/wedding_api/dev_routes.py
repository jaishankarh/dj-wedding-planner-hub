"""Dev-only routes for the fake providers. `create_app` mounts them only in dev.

- `GET /api/dev/files/{bucket}/{key}?expires=&signature=`: serves a fake storage
  link until it expires (403 after, or if tampered with; 404 if the file is gone).
- `GET /api/dev/outbox`: a page listing every email the fake sender "sent".
- `GET /api/dev/outbox.json`: the same, for tests and scripts.
"""

from __future__ import annotations

from html import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, Response

from .providers import ObjectNotFound, ProviderError
from .providers.registry import Providers


def dev_router(providers: Providers) -> APIRouter:
    router = APIRouter(prefix="/api/dev")
    storage, email = providers.storage, providers.email

    if hasattr(storage, "verify"):

        @router.get("/files/{bucket}/{key:path}")
        def fake_file(bucket: str, key: str, expires: int, signature: str):
            try:
                if not storage.verify(bucket, key, expires, signature):
                    raise HTTPException(403, "link expired or invalid")
                data = storage.get(bucket, key)
            except ObjectNotFound:
                raise HTTPException(404, "no such file") from None
            except ProviderError:
                raise HTTPException(404, "no such file") from None
            return Response(data, media_type=storage.content_type(bucket, key))

    if hasattr(email, "messages"):

        @router.get("/outbox.json")
        def outbox_json():
            return {"messages": email.messages()}

        @router.get("/outbox", response_class=HTMLResponse)
        def outbox_page():
            rows = "".join(
                "<tr><td>{}</td><td>{}</td><td>{}</td><td><pre>{}</pre></td></tr>".format(
                    escape(m["stream"]), escape(", ".join(m["to"])), escape(m["subject"]), escape(m["text"])
                )
                for m in reversed(email.messages())
            )
            return (
                "<!doctype html><meta name=viewport content='width=device-width'>"
                "<title>Dev outbox</title><h1>Dev outbox (fake email)</h1>"
                "<table border=1 cellpadding=4><tr><th>Stream</th><th>To</th><th>Subject</th><th>Text</th></tr>"
                f"{rows}</table>"
            )

    return router
