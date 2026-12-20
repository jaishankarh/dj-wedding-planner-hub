"""Import endpoints (Spec 2.3, #142). Every route needs `import_households`.

    GET  /api/imports/template.csv                    the headings, no data
    POST /api/imports                                 multipart `file` (and optional `kind`): reads it, makes the preview
    GET  /api/imports/{id}                            the batch record (counts only)
    GET  /api/imports/{id}/preview?action=&page=      the Households of the preview, errors first
    POST /api/imports/{id}/apply                      create the Create Households, all or nothing
    POST /api/imports/{id}/cancel                     discard the preview

Until the mapping ticket there is no mapping step: the sheet must carry the template's headings. A
batch that isn't the caller's is `404 not_found` (the Super Admin may read, but applying or cancelling
another person's gets the fixed 403). Refused files are `422 {"error": "invalid_file", "reason"}`;
a batch that is no longer previewed is `409 {"error": "not_previewed", "status"}`. Log lines carry the
batch id, uploader id, counts and file kind only; the file name and every cell stay out (ADR-021).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from . import logs
from .households import Conflict, Households, Invalid
from .import_mapper import template_csv
from .import_sheet import MAX_BYTES
from .imports import Imports, InvalidFile, NotFound, NotYours
from .route_policy import FORBIDDEN_BODY, parse_uuid, refuse, require

NEEDS = "import_households"
logs.register_field("batch", "id")
logs.register_field("households", "count")
logs.register_field("guests", "count")
logs.register_field("errors", "count")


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

    @router.post("/api/imports", status_code=201)
    def upload(request: Request, file: UploadFile = File(...), kind: str | None = Form(None), actor=require(NEEDS)):
        data = file.file.read(MAX_BYTES + 1)  # the bytes stay in memory; the name is only read for the kind
        declared = kind or ("xlsx" if (file.filename or "").lower().endswith((".xlsx", ".xlsm", ".xls")) else "csv")
        may_enter = request.app.state.access.may(actor, "enter_rsvps")  # ages need Enter RSVPs (Spec 2.1)
        result = run(lambda: imports.upload(actor, data, declared, may_enter), request, actor)
        if isinstance(result, dict):
            summary = result["summary"]
            logs.event(
                "import previewed", batch=result["id"], by=actor.id, kind=result["file_kind"],
                households=sum(summary["households"].values()), guests=summary["guests"], errors=summary["households"]["error"],
            )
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
        may_enter = request.app.state.access.may(actor, "enter_rsvps")
        result = run(lambda: imports.apply(actor, bid, may_enter), request, actor)
        if isinstance(result, dict):
            logs.event("import applied", batch=bid, by=actor.id, households=result["households_created"], guests=result["guests_created"])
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
