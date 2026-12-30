"""Route policy: every route declares who may call it, or the build fails (Spec 1.1, stories 60-62).

A staff route says what it needs with a dependency:

    @router.get("/api/things")
    def things(user=Depends(require("manage_things"))): ...

A route about one Household (`{household_id}` in its path) that needs a Household-scoped Permission
uses `require_household("manage_households")` instead (Spec 2.2, #126): 401, the fixed 403 without
the Permission, and `404 {"error": "not_found"}` (identical to a Household that isn't there) when the
Household is outside the person's reach, logged as `household refused` with the User id, the
Permission, the route template and the Household id only. The inventory fails a `{household_id}`
route that asks a Household-scoped Permission through plain `require`. List routes use `require`
and join `access.reach(user, name).clause()` into their query.

`require_any("a", "b")` passes when the person holds either (Spec 3.1: proposing a Schedule Change).

`require` answers 401 (bare, as `/api/auth/me` does) when nobody is signed in, and 403 with a fixed
body that names no data when the person lacks the Permission; each refusal is logged with the User
id, the Permission and the route template only. A route that deliberately needs no Permission is
listed below by method and path: `PUBLIC` (no sign-in), `MAGIC_LINK` (a Guest's link, Spec 0.2) or
`SIGNED_IN_ONLY` (any signed-in person, about themselves only). A `MAGIC_LINK` route must take
`magic_links.link_scope`, and a route taking it must be listed there; unless it is in `PRE_ACCEPTANCE`
it must also pass the privacy gate (`magic_links.gated_scope` or, to write, `answer_scope`; Spec 4.1). The fourth list, `SUPER_ADMIN_ONLY`,
is the one place access is decided by who you are rather than a Permission: Super Admin Override
is not a Permission (ADR-001, ADR-022), so its routes use `require_super_admin()` and must be listed
there too (ADR-022, 2026-12-20 amendment). `undeclared_routes(app)` is what the route-inventory test
runs: it must return nothing.
"""

from __future__ import annotations

import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from . import logs
from .auth import COOKIE, NotSignedIn
from .permissions import REGISTRY, SUPER_ADMIN


NOT_FOUND_BODY = {"error": "not_found"}
HOUSEHOLD_PARAM = "{household_id}"
FORBIDDEN_BODY = {"error": "forbidden", "message": "You don't have permission to do this."}

# (METHOD, path template) pairs. A new public route is a visible decision made here.
PUBLIC: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/health"),
        ("POST", "/api/auth/code"),
        ("POST", "/api/auth/verify"),
        ("GET", "/api/auth/docs-pass"),  # reads the session itself and redirects to sign-in
        # Warm pings and other jobs' events from EventBridge, through the Web Adapter's pass-through
        # path: only AWS can reach it (events.py); a ping reads no Household data.
        ("POST", "/events"),
        ("POST", "/api/client-errors"),  # browser error reports from any screen; reads nothing back (#149)
        # The Guest text bundle (Spec 4.2): catalogue text only, which holds no Guest data by construction.
        ("GET", "/api/translations/{language}"),
        # The Help Number (Spec 5.1, #273): what an Admin chose to publish for stuck Guests; rate-limited.
        ("GET", "/api/help-number"),
        # The public pages' contact address (#378): the family mailbox from settings; no database read.
        ("GET", "/api/public-contact"),
        # Dev-only routes for the fake providers (mounted only when APP_ENV=dev):
        ("GET", "/api/dev/files/{bucket}/{key:path}"),
        ("POST", "/api/dev/uploads/{bucket}"),  # the fake's direct uploads (a signed, expiring form)
        ("GET", "/api/dev/public/{key:path}"),  # the fake's public asset addresses
        ("GET", "/api/dev/outbox.json"),
        ("GET", "/api/dev/outbox"),
        ("POST", "/api/dev/inbound"),  # the fake's "Receive an email" (Spec 5.3): files a Reply as SES would
        ("GET", "/api/dev/google/authorize"),  # the fake Google's consent screen (Spec 4.5); only mounted in dev
        ("POST", "/api/dev/google/revoke"),  # dev: Google revokes the fake grant, to try a refused grant
    }
)
# Routes reached with a Magic Link (Spec 0.2, #155). Each must take `magic_links.link_scope` and
# have an entry in the cross-Household test catalogue (api/tests/cross_household.py).
MAGIC_LINK: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/link"),
        ("GET", "/api/link/home"),  # the Household home or Guest home (Spec 4.3, #195)
        ("GET", "/api/link/rsvp"),  # RSVP answers (Spec 4.3, #196)
        ("PUT", "/api/link/rsvp/attendance"),
        ("GET", "/api/link/privacy-notice"),  # the Privacy Notice (Spec 4.1, #207)
        ("POST", "/api/link/privacy-notice/accept"),
        ("POST", "/api/link/deletion-request"),  # Delete our details (Spec 4.1, #212)
        ("DELETE", "/api/link/deletion-request"),
        ("GET", "/api/link/consent-wording/{kind}"),  # consent at the point of use (Spec 4.1, #210)
        ("GET", "/api/link/consents"),
        ("POST", "/api/link/consents/{consent_id}/withdraw"),
        ("POST", "/api/link/guests/{guest_id}/guardian-consent"),
        ("PUT", "/api/link/guests/{guest_id}/health-note"),
        ("DELETE", "/api/link/guests/{guest_id}/health-note"),
        ("PUT", "/api/link/rsvp/guests/{guest_id}/stay"),  # Stay Window and Stay Need (#200)
        ("PUT", "/api/link/rsvp/guests/{guest_id}/travel"),  # Travel Need per Travel Leg (#201)
        ("PUT", "/api/link/rsvp/guests/{guest_id}/transfers"),  # Transfer Needs (#202)
    }
)
# The only Magic Link routes that skip the privacy gate: what it takes to show and accept the notice.
# Every other one takes `magic_links.gated_scope` or `answer_scope`. #168's `PUT /api/link/language`
# joins here (and `NOT_ANSWERS`), so the notice can be read in the chosen language.
PRE_ACCEPTANCE: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/link"),
        ("GET", "/api/link/privacy-notice"),
        ("POST", "/api/link/privacy-notice/accept"),
    }
)
# Magic Link routes that write but aren't answers, so they work before the Privacy Notice is accepted
# (Spec 4.3, #195). Every other Magic Link write route must take `magic_links.answer_scope`.
NOT_ANSWERS: frozenset[tuple[str, str]] = frozenset({("POST", "/api/link/privacy-notice/accept")})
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
        # The planning rules every staff person works within (Size Cap, Age Group bands): no Quotas, no personal data.
        ("GET", "/api/planning-rules"),
        ("GET", "/api/planning-rules/age-group/{age}"),
        # The caller's own Invitation Quota only (Admins, Inviters and the Super Admin see theirs on My access).
        ("GET", "/api/my-quota"),
        # The wedding's programme (Spec 3.1): every staff Role needs it and it holds no personal data.
        ("GET", "/api/ceremonies"),
        ("GET", "/api/ceremonies/{ceremony_id}"),
        ("GET", "/api/ceremony-kinds"),
    }
)
# Super Admin Override: decided by identity, never by Permission. Each route here uses `require_super_admin()`.
SUPER_ADMIN_ONLY: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/overrides"),
        ("PUT", "/api/overrides/{kind}/{target}"),
        ("POST", "/api/overrides/{kind}/{target}/lift"),
        ("GET", "/api/overrides/kinds"),
        ("GET", "/api/overrides"),
        ("GET", "/api/overrides/history"),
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


def may_enter_rsvps(request: Request, actor) -> bool:
    """Whether the caller holds Enter RSVPs (the one access check): ages and a minor's details need it (Spec 2.1).
    Shared by the Households and Bulk Import routes."""
    return request.app.state.access.may(actor, "enter_rsvps")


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


def require_household(permission: str, *more: str):
    """A dependency for a route about one Household: the signed-in User, or 401 / the fixed 403 / 404.

    The Household is the path's `household_id`. Outside the person's reach (the one access check)
    answers exactly like a Household that doesn't exist, so ids can't be probed. An id that isn't a
    UUID is left to the handler, which answers 404 too. With more than one Permission (a read open
    to Admins and Inviters, Spec 3.3 #175) holding any one of them, within reach, is enough."""
    permissions = (permission, *more)
    for name in permissions:
        entry = REGISTRY.get(name)
        if entry is None or not entry.household_scoped:
            raise ValueError(f"{name!r} is not a Household-scoped Permission")

    def check(request: Request, household_id: str):
        user = signed_in_user(request)
        access = request.app.state.access
        held = [name for name in permissions if access.may(user, name)]
        if not held:
            refuse(request, user, permission)
            raise Forbidden
        hid = parse_uuid(household_id)
        if hid is not None and not any(access.may(user, name, household=hid) for name in held):
            route = request.scope.get("route")
            logs.event(
                "household refused", level="warning", user=user.id, permission=held[0],
                route=getattr(route, "path", "unmatched"), household=hid,
            )
            raise OutsideReach
        return user

    check.required_permission = permission  # what the inventory looks for
    check.required_permissions = permissions
    check.household_scoped = True
    return Depends(check)


def require_proposal(kind: str):
    """A dependency for a route about one proposal (`{household_id}` in its path), Spec 2.2 #127.

    `kind="own"`: Propose Households, and the person has a proposal on that Household (proposer reach).
    `kind="accept"`: Accept Households or Accept for Anyone, and it is a Proposed Household they may
    accept or reject (accept reach). Outside reach answers `404 {"error": "not_found"}` exactly like
    a Household that isn't there, logged as `household refused` with ids only. Both are read from the
    database on every request (access.py). `proposal_routes(app)` lists them; the proposal catalogue
    test (api/tests/test_proposal_access.py) must cover each."""
    if kind not in ("own", "accept"):
        raise ValueError(kind)
    permissions = ("propose_households",) if kind == "own" else ("accept_households", "accept_for_anyone")

    def check(request: Request, household_id: str):
        user = signed_in_user(request)
        access = request.app.state.access
        if not any(access.may(user, name) for name in permissions):
            refuse(request, user, permissions[0])
            raise Forbidden
        hid = parse_uuid(household_id)
        if hid is not None and not (access.may_propose if kind == "own" else access.may_accept)(user, hid):
            route = request.scope.get("route")
            logs.event(
                "household refused", level="warning", user=user.id, permission=permissions[0],
                route=getattr(route, "path", "unmatched"), household=hid,
            )
            raise OutsideReach
        return user

    check.required_permission = permissions[0]  # what the inventory looks for
    check.required_permissions = permissions
    check.proposal_scoped = kind
    return Depends(check)


def require_any(*permissions: str):
    """A dependency: the signed-in User if they hold any one of these Permissions, or 401 / the fixed 403.

    For "any Admin or anyone holding Manage Setup" (Spec 3.1): one declaration instead of a special Role
    check. A refusal is logged like `require`'s, naming the first Permission. Counts as declared in the
    route inventory, like `require`."""
    if not permissions:
        raise ValueError("require_any needs at least one Permission")

    def check(request: Request):
        user = signed_in_user(request)
        access = request.app.state.access
        if not any(access.may(user, name) for name in permissions):
            refuse(request, user, permissions[0])
            raise Forbidden
        return user

    check.required_permission = permissions[0]  # what the inventory looks for
    check.required_permissions = permissions
    return Depends(check)


def require_super_admin():
    """A dependency for `SUPER_ADMIN_ONLY` routes: the signed-in Super Admin, or 401 / the fixed 403.

    Nothing can grant this: it asks the person's Role (read fresh with the Session on every request),
    not the Permission registry. A refusal is logged like any other, naming `super_admin_only`."""

    def check(request: Request):
        user = signed_in_user(request)
        if user.role != SUPER_ADMIN:
            refuse(request, user, "super_admin_only")
            raise Forbidden
        return user

    check.super_admin_only = True  # what the inventory looks for
    return Depends(check)


class Forbidden(Exception):
    pass


def forbidden_response(request: Request, exc: Forbidden) -> JSONResponse:
    return JSONResponse(FORBIDDEN_BODY, status_code=403)


class OutsideReach(Exception):
    pass


def outside_reach_response(request: Request, exc: OutsideReach) -> JSONResponse:
    return JSONResponse(NOT_FOUND_BODY, status_code=404)


def _scoped_checks(dependant) -> list:
    """The access dependencies of a route (with their nested ones)."""
    found = []
    for dep in dependant.dependencies:
        if hasattr(dep.call, "required_permission"):
            found.append(dep.call)
        found += _scoped_checks(dep)
    return found


def household_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every route that asks a Household-scoped Permission: by Household
    (`require_household`) or as a list (`require` on a Household-scoped Permission). The staff
    cross-Household catalogue (api/tests/cross_household.py) must cover each."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        names = [n for c in _scoped_checks(dependant) for n in getattr(c, "required_permissions", (c.required_permission,))]
        if any(REGISTRY[n].household_scoped for n in names if n in REGISTRY):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def proposal_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every route that checks proposal reach (`require_proposal`)."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and any(getattr(c, "proposal_scoped", None) for c in _scoped_checks(dependant)):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def _declares_permission(dependant) -> bool:
    return any(
        hasattr(dep.call, "required_permission") or _declares_permission(dep) for dep in dependant.dependencies
    )


def _takes_link_scope(dependant) -> bool:
    return any(getattr(dep.call, "is_link_scope", False) or _takes_link_scope(dep) for dep in dependant.dependencies)


def _passes_privacy_gate(dependant) -> bool:
    return any(getattr(dep.call, "is_privacy_gate", False) or _passes_privacy_gate(dep) for dep in dependant.dependencies)


def gated_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every route behind the privacy gate. The cross-Household test calls each
    one before acceptance."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and _passes_privacy_gate(dependant):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def magic_link_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every route that takes `magic_links.link_scope`."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and _takes_link_scope(dependant):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def _is_answer_route(dependant) -> bool:
    return any(getattr(dep.call, "is_answer_route", False) or _is_answer_route(dep) for dep in dependant.dependencies)


def answer_routes(app: FastAPI) -> list[tuple[str, str]]:
    """(METHOD, path) of every answer route: a Magic Link route that takes `magic_links.answer_scope`."""
    found = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is not None and _is_answer_route(dependant):
            found += [(method, route.path) for method in sorted(route.methods - {"HEAD", "OPTIONS"})]
    return found


def _uses_super_admin_check(dependant) -> bool:
    return any(getattr(dep.call, "super_admin_only", False) or _uses_super_admin_check(dep) for dep in dependant.dependencies)


def _flat_routes(routes):
    """Each route with its `path`, `methods` and `dependant`. FastAPI 0.16x includes routers lazily
    (`_IncludedRouter`); its `effective_route_contexts()` lists what they resolve to."""
    for route in routes:
        if hasattr(route, "effective_route_contexts"):
            yield from route.effective_route_contexts()
        else:
            yield route


def undeclared_routes(app: FastAPI) -> list[str]:
    """Routes that declare neither a Permission nor an entry in the explicit lists, as "METHOD path".

    A `SUPER_ADMIN_ONLY` route counts only when it is both listed and uses `require_super_admin()`."""
    listed = PUBLIC | MAGIC_LINK | SIGNED_IN_ONLY
    missing = []
    for route in _flat_routes(app.routes):
        dependant = getattr(route, "dependant", None)
        if dependant is None:  # a mounted app, a bare Starlette route, a websocket: not covered by the policy
            missing.append(f"{type(route).__name__} {getattr(route, 'path', '?')}")
            continue
        boss_only = _uses_super_admin_check(dependant)
        takes_link = _takes_link_scope(dependant)
        if HOUSEHOLD_PARAM in route.path and any(
            n in REGISTRY and REGISTRY[n].household_scoped and not getattr(c, "household_scoped", False)
            for c in _scoped_checks(dependant) for n in getattr(c, "required_permissions", (c.required_permission,))
        ):
            missing += [f"{m} {route.path}: a Household route must use require_household" for m in sorted(route.methods - {"HEAD", "OPTIONS"})]
            continue
        if _declares_permission(dependant) and not boss_only and not takes_link:
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            key = (method, route.path)
            # A Magic Link route is scoped by its link in one place: the dependency (Spec 0.2, #155).
            if key in MAGIC_LINK and not takes_link:
                missing.append(f"{method} {route.path}: a Magic Link route must take link_scope")
            elif takes_link and key not in MAGIC_LINK:
                missing.append(f"{method} {route.path}: takes link_scope but isn't in MAGIC_LINK")
            elif takes_link and method != "GET" and key not in NOT_ANSWERS and not _is_answer_route(dependant):
                missing.append(f"{method} {route.path}: a Magic Link write route must take answer_scope")
            elif takes_link and key not in PRE_ACCEPTANCE and not _passes_privacy_gate(dependant):
                missing.append(f"{method} {route.path}: a Magic Link route must pass the privacy gate or be in PRE_ACCEPTANCE")
            elif key in PRE_ACCEPTANCE and _passes_privacy_gate(dependant):
                missing.append(f"{method} {route.path}: is in PRE_ACCEPTANCE but takes the privacy gate")
            elif boss_only or key in SUPER_ADMIN_ONLY:
                if not (boss_only and key in SUPER_ADMIN_ONLY):
                    missing.append(f"{method} {route.path}")
            elif not _declares_permission(dependant) and key not in listed:
                missing.append(f"{method} {route.path}")
    return missing
