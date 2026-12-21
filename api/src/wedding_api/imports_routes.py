"""Import endpoints (Spec 2.3, #142). Every route needs `import_households`.

    GET  /api/imports/template.csv                    the headings, no data
    GET  /api/imports                                 Past imports: your batches (all for the Super Admin), newest first, with
                                                      who, when, file name, counts and status; never a row's content
    POST /api/imports                                 multipart `file` (and optional `kind`): reads it; `uploaded` with its
                                                      sheets, suggested mappings and the field list (a one-sheet file in the
                                                      template's headings is `previewed` at once)
    POST /api/imports/{id}/mapping                    JSON {sheet, mapping: {field: column index}}: the preview (repeatable
                                                      until applied); 422 names the fields that are not mapped or wrong.
                                                      {"repeat": true} runs the preview again with the same sheet and mapping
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

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Body, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from . import logs
from .households import Conflict, Households, Invalid
from .import_mapper import template_csv
from .import_sheet import MAX_BYTES, sniff_kind
from .imports import Imports, InvalidFile, NotFound, NotYours
from .route_policy import FORBIDDEN_BODY, parse_uuid, refuse, require

NEEDS = "import_households"
logs.register_field("batch", "id")
logs.register_field("households", "count")
logs.register_field("guests", "count")
logs.register_field("errors", "count")


def _may_enter(request: Request, actor) -> bool:
    """Whether the caller holds Enter RSVPs (the one access check): birth dates and ages need it (Spec 2.1)."""
    return request.app.state.access.may(actor, "enter_rsvps")


def imports_router(engine: sa.Engine, clock: Callable[[], datetime]) -> APIRouter:
    router = APIRouter()
    imports = Imports(engine, Households(engine, clock), clock)

    def run(action, request: Request, actor):
        try:
            return action()
        except NotFound:
            return JSONResponse({"error": "not_found"}, status_code=404)
        except NotYours:
            refuse(request, actor, NEEDS)
            return JSONResponse(FORBIDDEN_BODY, status_code=403)
        except InvalidFile as exc:
            return JSONResponse({"error": "invalid_file", "reason": exc.reason}, status_code=422)
        except Invalid as exc:
            return JSONResponse({"error": "invalid_request", "fields": exc.fields}, status_code=422)
        except Conflict as exc:
            return JSONResponse({"error": exc.code, **exc.details}, status_code=409)

    @router.get("/api/imports/template.csv")
    def template(actor=require(NEEDS)):
        return Response(
            template_csv(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="guest-list-template.csv"'},
        )

    @router.get("/api/imports")
    def past(request: Request, actor=require(NEEDS)):
        return run(lambda: imports.past(actor), request, actor)

    @router.post("/api/imports", status_code=201)
    def upload(request: Request, file: UploadFile = File(...), kind: str | None = Form(None), actor=require(NEEDS)):
        data = file.file.read(MAX_BYTES + 1)  # the bytes stay in memory; the name is only read for the kind
        declared = kind or sniff_kind(data, file.filename)
        result = run(lambda: imports.upload(actor, data, declared, _may_enter(request, actor), file.filename), request, actor)
        if isinstance(result, dict) and result["status"] == "previewed":
            log_previewed(result, actor)
        return result

    def log_previewed(result: dict, actor) -> None:
        summary = result["summary"]
        logs.event(
            "import previewed", batch=result["id"], by=actor.id, kind=result["file_kind"],
            households=sum(summary["households"].values()), guests=summary["guests"], errors=summary["households"]["error"],
        )

    @router.post("/api/imports/{batch_id}/mapping")
    def mapping(request: Request, batch_id: str, body: dict = Body(...), actor=require(NEEDS)):
        bid = parse_uuid(batch_id)
        if bid is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if body.get("repeat") is True:  # the same sheet and mapping again, to refresh a stale preview
            result = run(lambda: imports.repreview(actor, bid, _may_enter(request, actor)), request, actor)
            if isinstance(result, dict):
                log_previewed(result, actor)
            return result
        sheet = body.get("sheet")
        if sheet is not None and not isinstance(sheet, str):
            return JSONResponse({"error": "invalid_request", "fields": {"sheet": "invalid"}}, status_code=422)
        result = run(lambda: imports.map(actor, bid, sheet, body.get("mapping"), _may_enter(request, actor)), request, actor)
        if isinstance(result, dict):
            log_previewed(result, actor)
        return result

    @router.get("/api/imports/{batch_id}")
    def read(request: Request, batch_id: str, actor=require(NEEDS)):
        bid = parse_uuid(batch_id)
        return run(lambda: imports.record(actor, bid), request, actor) if bid else JSONResponse({"error": "not_found"}, status_code=404)

    @router.get("/api/imports/{batch_id}/preview")
    def preview(request: Request, batch_id: str, action: str | None = None, page: int = 1, actor=require(NEEDS)):
        bid = parse_uuid(batch_id)
        if bid is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        return run(lambda: imports.preview(actor, bid, action, page), request, actor)

    @router.post("/api/imports/{batch_id}/apply")
    def apply(request: Request, batch_id: str, actor=require(NEEDS)):
        bid = parse_uuid(batch_id)
        if bid is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        result = run(lambda: imports.apply(actor, bid, _may_enter(request, actor)), request, actor)
        if isinstance(result, dict):
            logs.event(
                "import applied", batch=bid, by=actor.id,
                households=result["households_created"] + result["households_updated"], guests=result["guests_created"] + result["guests_updated"],
            )
        return result

    @router.post("/api/imports/{batch_id}/cancel")
    def cancel(request: Request, batch_id: str, actor=require(NEEDS)):
        bid = parse_uuid(batch_id)
        if bid is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        result = run(lambda: imports.cancel(actor, bid), request, actor)
        if isinstance(result, dict):
            logs.event("import cancelled", batch=bid, by=actor.id)
        return result

    return router
