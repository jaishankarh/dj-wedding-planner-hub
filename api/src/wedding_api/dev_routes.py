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
- `POST /api/dev/inbound`: "Receive an email" (Spec 5.3, #287): a raw email (JSON `{"raw",
  "message_id"?, "verdicts"?}`, or the outbox page's form: from, subject, text) is stored by the fake
  inbound provider and filed by the Triage module, as SES and the `triage-inbound` job will.
- `GET /api/dev/google/authorize`: the fake Google's consent screen for Connect Gmail (Spec 4.5, #188): approves at
  once and redirects back with a code and the state (an address containing `deny` is declined, like Cancel).
- `POST /api/dev/google/revoke`: the fake Google revokes the grant, so the next Gmail send is refused (`invalid_grant`).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime
from html import escape
from urllib.parse import urlencode

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import logs
from .auto_reply import AutoReplies
from .triage import Triage
from .providers import ObjectNotFound, ProviderError, check_public_asset
from .providers.registry import Providers
from .sending_account import SendingAccount


# What CloudFront adds to every asset it serves (infra/modules/cdn, the asset behaviour).
ASSET_HEADERS = {
    "X-Robots-Tag": "noindex",
    "Content-Security-Policy": "sandbox",
    "X-Content-Type-Options": "nosniff",
}


RECEIVE_FORM = (
    "<h2>Receive an email</h2>"
    "<p>Files a reply in the Triage Inbox as if it had arrived at rsvp@ (fake inbound provider).</p>"
    "<form method=post action='/api/dev/inbound'>"
    "<p><label>From <input name=from type=email required></label></p>"
    "<p><label>Subject <input name=subject value='Re: Invitation'></label></p>"
    "<p><label>Text<br><textarea name=text rows=5 cols=40></textarea></label></p>"
    "<p><button>Receive</button></p></form>"
)


def _form_email(fields: dict, now: datetime) -> bytes:
    message = EmailMessage()
    message["From"] = fields.get("from", "")
    message["To"] = "rsvp@dev.invalid"
    message["Subject"] = fields.get("subject", "")
    message["Date"] = format_datetime(now)
    message.set_content(fields.get("text", ""))
    return bytes(message)


def dev_router(
    providers: Providers,
    engine: sa.Engine | None = None,
    clock: Callable[[], datetime] | None = None,
    sending: SendingAccount | None = None,
    own_domain: str | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/dev")
    storage, email = providers.storage, providers.email
    inbound = getattr(providers, "inbound", None)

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

    google = providers.gmail_oauth
    if google is not None and hasattr(google, "authorize"):

        @router.get("/google/authorize")
        def fake_google_consent(request: Request):
            """The fake Google's consent screen: approves at once and sends the browser back with a code and the
            state, unless the address asked for contains `deny` (then it answers `access_denied`, like Cancel)."""
            params = dict(request.query_params)
            redirect = params.get("redirect_uri", "")
            if not redirect.startswith(("http://", "https://")):
                raise HTTPException(400, "redirect_uri is missing")
            joiner = "&" if "?" in redirect else "?"
            if "deny" in params.get("login_hint", ""):
                return RedirectResponse(f"{redirect}{joiner}{urlencode({'error': 'access_denied', 'state': params.get('state', '')})}", status_code=303)
            code = google.authorize(params)
            if code is None:
                raise HTTPException(400, "the fake Google refuses this request (scope, PKCE)")
            return RedirectResponse(f"{redirect}{joiner}{urlencode({'code': code, 'state': params.get('state', '')})}", status_code=303)

        @router.post("/google/revoke")
        def fake_google_revoke():
            google.revoke()
            logs.event("dev google grant revoked")
            return {"ok": True}

    if hasattr(email, "messages"):

        @router.get("/outbox.json")
        def outbox_json():
            return {"messages": email.messages()}

        @router.get("/outbox", response_class=HTMLResponse)
        def outbox_page():
            rows = "".join(
                "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td><pre>{}</pre></td></tr>".format(
                    escape(m["provider"]), escape(m["stream"]), escape(", ".join(m["to"])), escape(m["subject"]),
                    "<br>".join(escape(f"{k}: {v}") for k, v in m.get("headers", {}).items()), escape(m["text"])
                )
                for m in reversed(email.messages())
            )
            return (
                "<!doctype html><meta name=viewport content='width=device-width'>"
                "<title>Dev outbox</title><h1>Dev outbox (fake email)</h1>"
                "<table border=1 cellpadding=4><tr><th>Sent by</th><th>Stream</th><th>To</th><th>Subject</th><th>Headers</th><th>Text</th></tr>"
                f"{rows}</table>"
                + (RECEIVE_FORM if inbound is not None and hasattr(inbound, "receive") and engine is not None else "")
            )

    if inbound is not None and hasattr(inbound, "receive") and engine is not None and clock is not None:
        replies = AutoReplies(sending, own_domain) if sending is not None else None
        triage = Triage(engine, clock, storage, replies)

        @router.post("/inbound")
        async def receive_email(request: Request):
            if request.headers.get("content-type", "").startswith("application/json"):
                body = await request.json()
                raw = str(body.get("raw", "")).encode("utf-8")
                message_id, verdicts, from_form = body.get("message_id"), body.get("verdicts"), False
            else:
                form = await request.form()
                fields = {k: v for k, v in form.items() if isinstance(v, str)}
                raw, message_id, verdicts, from_form = _form_email(fields, clock()), None, None, True
            provider_id = inbound.receive(raw, verdicts, message_id)
            filed = triage.file(inbound.fetch(provider_id))
            if from_form:
                return RedirectResponse("/api/dev/outbox", status_code=303)
            return JSONResponse(filed)

    return router
