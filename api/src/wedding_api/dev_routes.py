"""Dev-only routes for the fake providers. `create_app` mounts them only in dev.

- `GET /api/dev/files/{bucket}/{key}?expires=&signature=`: serves a fake storage
  link until it expires (403 after, or if tampered with; 404 if the file is gone).
- `POST /api/dev/uploads/{bucket}`: a browser's direct upload with a fake upload form
  (403 if the form was changed or has expired, 400 if the file is out of its size range;
  204 once stored), standing in for S3's presigned POST.
- `GET /api/dev/public/{key}`: a public asset at its permanent address, with the headers
  CloudFront's `/ceremony-assets/*` behaviour adds (noindex, sandbox CSP, nosniff).
- `GET /api/dev/outbox`: a page listing every email the fake sender "sent".
- `GET /api/dev/outbox.json`: the same, for tests and scripts. Each message names its `provider`
  (`fake` for the Wedding domain, `fake-gmail` for the Gmail account), so it shows which Sending Account sent it.
- `POST /api/dev/gmail-connection`: `{"state": "connected" | "not_connected" | "grant_refused", "address"?}`, a
  stand-in for Connect Gmail until Google can be connected, so choosing the Gmail account can be tried (Spec 4.5).
"""

from __future__ import annotations

from html import escape

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from . import logs
from .providers import ObjectNotFound, ProviderError, check_public_asset
from .providers.fake import GMAIL_FAKE_ADDRESS
from .providers.registry import Providers
from .sending_account import SendingAccount, SendingAccountError


class GmailConnection(BaseModel):
    state: str
    address: str | None = None


# What CloudFront adds to every asset it serves (infra/modules/cdn, the asset behaviour).
ASSET_HEADERS = {
    "X-Robots-Tag": "noindex",
    "Content-Security-Policy": "sandbox",
    "X-Content-Type-Options": "nosniff",
}


def dev_router(providers: Providers, engine: sa.Engine | None = None, sending: SendingAccount | None = None) -> APIRouter:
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

    if hasattr(storage, "accept_upload"):

        @router.post("/uploads/{bucket}")
        async def fake_upload(bucket: str, request: Request):
            form = await request.form()
            upload = form.get("file")
            data = await upload.read() if hasattr(upload, "read") else b""
            fields = {name: value for name, value in form.items() if isinstance(value, str)}
            why = storage.accept_upload(bucket, fields, data)
            if why is None:
                logs.event("storage upload", outcome="stored")
                return Response(status_code=204)
            status = 400 if why == "file size out of range" else 403
            logs.event("storage upload", outcome="refused", status=status)
            return Response(why, status_code=status, media_type="text/plain")

        @router.get("/public/{key:path}")
        def fake_public_file(key: str):
            try:
                check_public_asset("public", key)
                data = storage.get("public", key)
            except (ObjectNotFound, ProviderError):
                raise HTTPException(404, "no such file") from None
            return Response(data, media_type=storage.content_type("public", key), headers=ASSET_HEADERS)

    if engine is not None and sending is not None:

        @router.post("/gmail-connection")
        def fake_gmail_connection(body: GmailConnection):
            try:
                with engine.begin() as conn:
                    sending.set_gmail_connection(conn, body.state, body.address or GMAIL_FAKE_ADDRESS)
            except SendingAccountError as error:
                return JSONResponse({"error": error.code}, status_code=error.status)
            logs.event("dev gmail connection set", outcome=body.state)
            return {"ok": True}

    if hasattr(email, "messages"):

        @router.get("/outbox.json")
        def outbox_json():
            return {"messages": email.messages()}

        @router.get("/outbox", response_class=HTMLResponse)
        def outbox_page():
            rows = "".join(
                "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td><pre>{}</pre></td></tr>".format(
                    escape(m["provider"]), escape(m["stream"]), escape(", ".join(m["to"])), escape(m["subject"]), escape(m["text"])
                )
                for m in reversed(email.messages())
            )
            return (
                "<!doctype html><meta name=viewport content='width=device-width'>"
                "<title>Dev outbox</title><h1>Dev outbox (fake email)</h1>"
                "<table border=1 cellpadding=4><tr><th>Sent by</th><th>Stream</th><th>To</th><th>Subject</th><th>Text</th></tr>"
                f"{rows}</table>"
            )

    return router
