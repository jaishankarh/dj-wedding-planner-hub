"""The Permission endpoints (Spec 1.1, #84), mounted in `app.py` with one line.

    GET  /api/access/permissions               the Permissions the Super Admin may grant (manage_permissions)
    GET  /api/access/people                    staff, search by `q`, filter by `role` and `permission` (manage_permissions)
    GET  /api/access/people/{id}               one person: what they hold and why (manage_permissions)
    GET  /api/access/holders                   who holds each Permission, and why (manage_permissions)
    GET  /api/access/history                   every grant and revocation (manage_permissions)
    POST /api/access/people/{id}/grants        grant (any signed-in person; the registry's grantable_by decides)
    POST /api/access/grants/{id}/revoke        revoke (same rule)

Grant and revoke are signed-in-only in the route policy because who may do which is per Permission
(`grants.grantable_by`), not one Permission: the Super Admin for these, and an Admin for View ID
Proofs once #85 registers that. Names, emails and notes are never logged (ADR-021).
"""

from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import grants, role_defaults
from .auth import COOKIE, NotSignedIn
from .permissions import REGISTRY, ROLES, SUPER_ADMIN
from .route_policy import FORBIDDEN_BODY, require

log = logging.getLogger("wedding_api.grants")


class NewGrant(BaseModel):
    permission: str = Field(max_length=100)
    scope: str | list[str] | None = None
    note: str | None = Field(default=None, max_length=grants.NOTE_MAX)


class Revocation(BaseModel):
    note: str | None = Field(default=None, max_length=grants.NOTE_MAX)


def _uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _signed_in(request: Request):
    user = request.app.state.sessions.resolve(request.cookies.get(COOKIE))
    if user is None:
        raise NotSignedIn
    return user


def _refusal(request: Request, user, error: grants.GrantError, what: str) -> JSONResponse:
    if error.status == 403:
        log.warning("permission refused user=%s permission=%s route=%s", user.id, what, request.scope["route"].path)
        return JSONResponse(FORBIDDEN_BODY, status_code=403)
    return JSONResponse({"error": error.code}, status_code=error.status)


def grants_router(engine: sa.Engine) -> APIRouter:
    router = APIRouter()

    @router.get("/api/access/permissions")
    def catalogue(actor=require("manage_permissions")):
        with engine.connect() as conn:
            defaults = role_defaults.default_roles_map(conn)
        return {
            "permissions": [
                {
                    "name": p.name, "group": p.group, "description": p.description, "takes_scope": p.takes_scope,
                    "grantable_by": list(p.grantable_by), "default_roles": sorted(defaults[p.name]),
                }
                for p in sorted(grants.grantable_permissions(SUPER_ADMIN), key=lambda p: (p.group, p.name))
            ]
        }

    @router.get("/api/access/people")
    def search(q: str | None = None, role: str | None = None, permission: str | None = None, actor=require("manage_permissions")):
        if (role and role not in ROLES) or (permission and permission not in REGISTRY):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            found = grants.people_access(conn, q=q, role=role, permission=permission)
        return {
            "people": [{**{k: v for k, v in p.items() if k != "held"}, "permissions": [h["permission"] for h in p["held"]]} for p in found]
        }

    @router.get("/api/access/people/{person_id}")
    def one_person(person_id: str, actor=require("manage_permissions")):
        found = None
        if (uid := _uuid(person_id)) is not None:
            with engine.connect() as conn:
                found = grants.person_access(conn, uid)
        return found if found else JSONResponse({"error": "person_not_found"}, status_code=404)

    @router.get("/api/access/holders")
    def who_holds(permission: str | None = None, actor=require("manage_permissions")):
        if permission and permission not in REGISTRY:
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"permissions": grants.holders(conn, permission)}

    @router.get("/api/access/history")
    def the_history(person: str | None = None, permission: str | None = None, actor=require("manage_permissions")):
        person_id = _uuid(person) if person else None
        if (person and person_id is None) or (permission and permission not in REGISTRY):
            return JSONResponse({"error": "invalid_request"}, status_code=422)
        with engine.connect() as conn:
            return {"events": grants.history(conn, person_id=person_id, permission=permission)}

    @router.post("/api/access/people/{person_id}/grants", status_code=201)
    def give(person_id: str, body: NewGrant, request: Request):
        user = _signed_in(request)
        uid = _uuid(person_id)
        try:
            if uid is None:
                raise grants.GrantError("person_not_found", 404)
            with engine.begin() as conn:
                made = grants.grant(conn, person_id=uid, permission=body.permission, grantor=user, scope=body.scope, note=body.note)
        except grants.GrantError as error:
            return _refusal(request, user, error, body.permission if body.permission in REGISTRY else "unknown")
        log.info("permission granted id=%s permission=%s person=%s by=%s", made["id"], made["permission"], made["person_id"], user.id)
        return JSONResponse(made, status_code=201)

    @router.post("/api/access/grants/{grant_id}/revoke")
    def take_away(grant_id: str, request: Request, body: Revocation | None = None):
        user = _signed_in(request)
        gid = _uuid(grant_id)
        try:
            if gid is None:
                raise grants.GrantError("grant_not_found", 404)
            with engine.begin() as conn:
                done = grants.revoke(conn, grant_id=gid, revoker=user, note=body.note if body else None)
        except grants.GrantError as error:
            return _refusal(request, user, error, "revoke")
        log.info("permission revoked id=%s permission=%s person=%s by=%s", done["id"], done["permission"], done["person_id"], user.id)
        return done

    return router
