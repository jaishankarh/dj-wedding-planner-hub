"""Import endpoints (Spec 2.3, #142). Every route needs `import_households`.

    GET  /api/imports/template.csv                    the headings, no data
    GET  /api/imports                                 Past imports: your batches (all for the Super Admin), newest first, with
                                                      who, when, file name, counts and status; never a row's content
    POST /api/imports                                 multipart `file` (and optional `kind`): reads it; `uploaded` with its
                                                      sheets, suggested mappings and the field list (a one-sheet file in the
                                                      template's headings is `previewed` at once)
    POST /api/imports/{id}/mapping                    multipart `file` (the same file again), `sheet`, `mapping` (JSON text
                                                      {field: column index}): the preview (repeatable until applied); 422 names
                                                      the fields that are not mapped or wrong, `invalid_file / different_file`
                                                      when the file isn't the uploaded one. JSON {"repeat": true} runs the
                                                      preview again from the mapped values the batch holds
    GET  /api/imports/{id}                            the batch record (counts only)
    GET  /api/imports/{id}/preview?action=&page=      the Households of the preview, errors first
    POST /api/imports/{id}/apply                      write the Create and Update Households, all or nothing; a preview the guest
                                                      list has outgrown is `409 {"error": "stale_preview"}` and writes nothing
    POST /api/imports/{id}/cancel                     discard the preview

A
batch that isn't the caller's is `404 not_found` (the Super Admin may read, but applying or cancelling
another person's gets the fixed 403). Refused files are `422 {"error": "invalid_file", "reason"}`;
a batch that is no longer previewed is `409 {"error": "not_previewed", "status"}`. Log lines carry the
batch id, uploader id, counts and file kind only; the file name and every cell stay out (ADR-021).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from . import logs
from .households import Conflict, Households, Invalid
from .import_mapper import template_csv
from .import_sheet import sniff_kind
from .uploads import UploadTooLarge, declared_too_large, read_capped, too_large_response
from .imports import PREVIEWED, Imports, InvalidFile, NotFound, NotYours
from .route_policy import FORBIDDEN_BODY, may_enter_rsvps, parse_uuid, refuse, require

NEEDS = "import_households"
logs.register_field("batch", "id")
logs.register_field("households", "count")
logs.register_field("guests", "count")
logs.register_field("errors", "count")


def not_found() -> JSONResponse:
    return JSONResponse({"error": "not_found"}, status_code=404)


def imports_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    imports = Imports(engine, Households(engine, clock), clock)

    def answering(action, request: Request, actor):
        """Run one Imports call and turn its refusals into the fixed responses."""
        try:
            return action()
        except NotFound:
            return not_found()
        except NotYours:
            refuse(request, actor, NEEDS)
            return JSONResponse(FORBIDDEN_BODY, status_code=403)
        except InvalidFile as exc:
            return JSONResponse({"error": "invalid_file", "reason": exc.reason}, status_code=422)
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    def log_previewed(result, actor) -> None:
        if not isinstance(result, dict):
            return  # a refusal response
        summary = result["summary"]
        logs.event(
            "import previewed", batch=result["id"], by=actor.id, kind=result["file_kind"],
            households=sum(summary["households"].values()), guests=summary["guests"], errors=summary["households"]["error"],
        )

    def with_batch(batch_id: str, call):
        """Parse the id (a malformed one is a plain 404) and call `call(uuid)`."""
        bid = parse_uuid(batch_id)
        return not_found() if bid is None else call(bid)

    @router.get("/api/imports/template.csv")
    def template(actor=require(NEEDS)):
        return Response(
            template_csv(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="guest-list-template.csv"'},
        )

    @router.get("/api/imports")
    def past(request: Request, actor=require(NEEDS)):
        return answering(lambda: imports.past(actor), request, actor)

    @router.post("/api/imports", status_code=201)
    async def upload(request: Request, file: UploadFile = File(...), kind: str | None = Form(None), actor=require(NEEDS)):
        if declared_too_large(request):  # ADR-033: refuse before reading the file
            return too_large_response()
        try:
            data = await read_capped(file)  # the bytes stay in memory; the name is only read for the kind
        except UploadTooLarge:
            return too_large_response()
        declared = kind or sniff_kind(data, file.filename)
        result = await run_in_threadpool(
            answering, lambda: imports.upload(actor, data, declared, may_enter_rsvps(request, actor), file.filename), request, actor
        )
        if isinstance(result, dict) and result["status"] == PREVIEWED:
            log_previewed(result, actor)
        return result

    @router.post("/api/imports/{batch_id}/mapping")
    async def mapping(request: Request, batch_id: str, actor=require(NEEDS)):
        """multipart (file, sheet, mapping as JSON text): the mapping step. JSON `{"repeat": true}`: preview again."""
        bid = parse_uuid(batch_id)
        if bid is None:
            return not_found()
        if declared_too_large(request):
            return too_large_response()
        may_enter = may_enter_rsvps(request, actor)
        if request.headers.get("content-type", "").startswith("multipart/form-data"):
            form = await request.form()
            upload_file, sheet, raw = form.get("file"), form.get("sheet") or None, form.get("mapping")
            if not hasattr(upload_file, "read") or not isinstance(raw, str) or (sheet is not None and not isinstance(sheet, str)):
                field = "file" if not hasattr(upload_file, "read") else ("mapping" if not isinstance(raw, str) else "sheet")
                return JSONResponse({"error": "invalid_request", "fields": {field: "required" if field != "sheet" else "invalid"}}, status_code=422)
            try:
                data = await read_capped(upload_file)
            except UploadTooLarge:
                return too_large_response()
            try:
                chosen = json.loads(raw)
            except ValueError:
                return JSONResponse({"error": "invalid_request", "fields": {"mapping": "invalid"}}, status_code=422)
            result = await run_in_threadpool(answering, lambda: imports.map(actor, bid, data, sheet, chosen, may_enter), request, actor)
        else:
            try:
                body = await request.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or body.get("repeat") is not True:
                return JSONResponse({"error": "invalid_request", "fields": {"file": "required"}}, status_code=422)
            result = await run_in_threadpool(answering, lambda: imports.repreview(actor, bid, may_enter), request, actor)
        log_previewed(result, actor)
        return result

    @router.get("/api/imports/{batch_id}")
    def read(request: Request, batch_id: str, actor=require(NEEDS)):
        return with_batch(batch_id, lambda bid: answering(lambda: imports.record(actor, bid), request, actor))

    @router.get("/api/imports/{batch_id}/preview")
    def preview(request: Request, batch_id: str, action: str | None = None, page: int = 1, actor=require(NEEDS)):
        return with_batch(batch_id, lambda bid: answering(lambda: imports.preview(actor, bid, action, page), request, actor))

    @router.post("/api/imports/{batch_id}/apply")
    def apply(request: Request, batch_id: str, actor=require(NEEDS)):
        def apply_it(bid):
            result = answering(lambda: imports.apply(actor, bid, may_enter_rsvps(request, actor)), request, actor)
            if isinstance(result, dict):
                logs.event(
                    "import applied", batch=bid, by=actor.id,
                    households=result["households_created"] + result["households_updated"],
                    guests=result["guests_created"] + result["guests_updated"],
                )
            return result

        return with_batch(batch_id, apply_it)

    @router.post("/api/imports/{batch_id}/cancel")
    def cancel(request: Request, batch_id: str, actor=require(NEEDS)):
        def cancel_it(bid):
            result = answering(lambda: imports.cancel(actor, bid), request, actor)
            if isinstance(result, dict):
                logs.event("import cancelled", batch=bid, by=actor.id)
            return result

        return with_batch(batch_id, cancel_it)

    return router
