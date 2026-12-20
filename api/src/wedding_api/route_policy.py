"""Route policy: every route declares who may call it, or the build fails (Spec 1.1, stories 60-62).

A staff route says what it needs with a dependency:

    @router.get("/api/things")
    def things(user=Depends(require("manage_things"))): ...

`require` answers 401 (bare, as `/api/auth/me` does) when nobody is signed in, and 403 with a fixed
body that names no data when the person lacks the Permission; each refusal is logged with the User
id, the Permission and the route template only. A route that deliberately needs no Permission is
listed below by method and path: `PUBLIC` (no sign-in), `MAGIC_LINK` (a Guest's link, Spec 0.2) or
`SIGNED_IN_ONLY` (any signed-in person, about themselves only). A `MAGIC_LINK` route must take
`magic_links.link_scope`, and a route taking it must be listed there. `undeclared_routes(app)` is
what the route-inventory test runs: it must return nothing.
"""

from __future__ import annotations

import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from . import logs
from .auth import COOKIE, NotSignedIn


FORBIDDEN_BODY = {"error": "forbidden", "message": "You don't have permission to do this."}

# (METHOD, path template) pairs. A new public route is a visible decision made here.
PUBLIC: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/health"),
        ("POST", "/api/auth/code"),
        ("POST", "/api/auth/verify"),
        ("GET", "/api/auth/docs-pass"),  # reads the session itself and redirects to sign-in
        ("POST", "/api/client-errors"),  # browser error reports from any screen; reads nothing back (#149)
        # Dev-only routes for the fake providers (mounted only when APP_ENV=dev):
        ("GET", "/api/dev/files/{bucket}/{key:path}"),
        ("GET", "/api/dev/outbox.json"),
        ("GET", "/api/dev/outbox"),
    }
)
# Routes reached with a Magic Link (Spec 0.2, #155). Each must take `magic_links.link_scope` and
# have an entry in the cross-Household test catalogue (api/tests/cross_household.py).
MAGIC_LINK: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/link"),
    }
)
SIGNED_IN_ONLY: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/auth/me"),
        ("POST", "/api/auth/sign-out"),
        ("GET", "/api/auth/sessions"),
        ("POST", "/api/auth/sign-out-others"),
        ("GET", "/api/my-access"),
        # Who may grant or revoke depends on the Permission (the registry's grantable_by), so the handler decides:
        ("POST", "/api/access/people/{person_id}/grants"),
        ("POST", "/api/access/grants/{grant_id}/revoke"),
        # Asking for Enter RSVPs: eligibility is the Super Admin's rule, and they only touch the caller's own request.
        ("GET", "/api/rsvp-access/mine"),
        ("POST", "/api/rsvp-access/requests"),
    }
)


def signed_in_user(request: Request):
    """The signed-in User, or 401. For the routes in `SIGNED_IN_ONLY`; staff routes use `require`."""
    user = request.app.state.sessions.resolve(request.cookies.get(COOKIE))
    if user is None:
        raise NotSignedIn
    return user


def refuse(request: Request, user, permission: str) -> JSONResponse:
    """The one 403: logs the User id, the Permission and the route template, and answers with the fixed body."""
    route = request.scope.get("route")
    logs.event("permission refused", level="warning", user=user.id, permission=permission, route=getattr(route, "path", "unmatched"))
    return JSONResponse(FORBIDDEN_BODY, status_code=403)


def parse_uuid(value) -> uuid.UUID | None:
    """The UUID in a path or body value, or None if it isn't one."""
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError):
        return None


def require(permission: str, scope: str | None = None):
    """A dependency: the signed-in User, or 401 / 403. Registers nothing; the Permission must be in the registry."""

    def check(request: Request):
        user = signed_in_user(request)
        if not request.app.state.access.may(user, permission, scope):
            refuse(request, user, permission)  # logs; the handler for Forbidden sends the same fixed body
            raise Forbidden
        return user

    check.required_permission = permission  # what the inventory looks for
    return Depends(check)


class Forbidden(Exception):
    pass


def forbidden_response(request: Request, exc: Forbidden) -> JSONResponse:
    return JSONResponse(FORBIDDEN_BODY, status_code=403)


def _declares_permission(dependant) -> bool:
    return any(
        hasattr(dep.call, "required_permission") or _declares_permission(dep) for dep in dependant.dependencies
    )


def _takes_link_scope(dependant) -> bool:
    return any(getattr(dep.call, "is_link_scope", False) or _takes_link_scope(dep) for dep in dependant.dependencies)


def magic_link_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every route that takes `magic_links.link_scope`."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and _takes_link_scope(dependant):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def _flat_routes(routes):
    """Each route with its `path`, `methods` and `dependant`. FastAPI 0.16x includes routers lazily
    (`_IncludedRouter`); its `effective_route_contexts()` lists what they resolve to."""
    for route in routes:
        if hasattr(route, "effective_route_contexts"):
            yield from route.effective_route_contexts()
        else:
            yield route


def undeclared_routes(app: FastAPI) -> list[str]:
    """Routes that declare neither a Permission nor an entry in the explicit lists, as "METHOD path"."""
    listed = PUBLIC | MAGIC_LINK | SIGNED_IN_ONLY
    missing = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is None:  # a mounted app, a bare Starlette route, a websocket: not covered by the policy
            missing.append(f"{type(route).__name__} {getattr(route, 'path', '?')}")
            continue
        takes_link = _takes_link_scope(dependant)
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            key = (method, route.path)
            # A Magic Link route is scoped by its link in one place: the dependency (Spec 0.2, #155).
            if key in MAGIC_LINK and not takes_link:
                missing.append(f"{method} {route.path}: a Magic Link route must take link_scope")
            elif takes_link and key not in MAGIC_LINK:
                missing.append(f"{method} {route.path}: takes link_scope but isn't in MAGIC_LINK")
            elif not _declares_permission(dependant) and key not in listed:
                missing.append(f"{method} {route.path}")
    return missing
