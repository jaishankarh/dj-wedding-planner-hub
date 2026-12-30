"""The FastAPI application. `app` is built at import, i.e. at Lambda cold start.

Startup builds the providers through the registry, which refuses fakes outside
dev and AWS providers in dev (`ProviderConfigError`), so a misconfigured
deploy fails at cold start. Outside dev it also refuses a database role that can change
the schema (`check_app_role`, #157), so the deploy's smoke check fails. Dev-only routes are mounted only when APP_ENV=dev.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import logs
from .access import Access
from .ceremonies import ceremonies_router
from .external_links import external_links_router
from .ceremony_assets import ceremony_assets_router
from .client_errors import ReportLimiter, client_errors_router
from .schedule_changes import schedule_changes_router
from .bulk_runs_routes import bulk_runs_router
from .auth import NotSignedIn, auth_router, not_signed_in_response, origin_allowed, utcnow
from .db import check_app_role, create_engine, current_revision
from .dispatch_routes import dispatch_router
from .deletion_requests import deletion_requests_router
from .directory_routes import directory_router
from .grants_routes import grants_router
from .help_number import help_number_router
from .circle_routes import circle_router
from .circles_routes import circles_router
from .health_notes_routes import health_notes_router
from .events import events_router
from .hot_periods import hot_periods_router
from .households_routes import households_router
from .invitations_routes import invitations_router
from .imports_routes import imports_router
from .link_consents import link_consents_router
from .link_home import link_home_router
from .link_management import link_management_router
from .consents import ConsentRequired
from .magic_links import (
    LinkNotFound, MagicLinks, PrivacyNoticeRequired, link_not_found_response, link_router,
    privacy_notice_required_response,
)
from .privacy_notice import PrivacyGate, privacy_notice_router
from .one_time_codes import OneTimeCodes
from .my_access import my_access_router
from .rsvp import rsvp_router
from .rsvp_staff import rsvp_staff_router
from .rsvp_access import rsvp_access_router
from .overrides import overrides_router
from .people import people_router
from .hotels_routes import hotels_router
from .places_routes import places_router
from .vendors_routes import vendors_router
from .headcounts_routes import headcounts_router
from .request_ids import RequestIdMiddleware
from .planning_settings import settings_router
from .proposals_routes import proposals_router
from .providers.registry import build_providers
from .route_policy import Forbidden, OutsideReach, forbidden_response, outside_reach_response
from .sending_account import SendingAccount
from .sending_account_routes import sending_account_router, wedding_domain_configured
from .send_runs_routes import send_runs_router
from .sending_progress import sending_progress_router
from .email_queue import email_queue_router
from .settings import Settings, check_sign_in_secrets, load_settings
from .staff_sessions import Sessions
from .public_contact import public_contact_router
from .invitation_wording_routes import invitation_wording_router
from .translations import translations_router
from .triage_routes import triage_router


def create_app(settings: Settings | None = None, clock: Callable[[], datetime] = utcnow) -> FastAPI:
    settings = settings or load_settings()
    logs.configure(component="api", environment=settings.app_env, release=settings.release)
    providers = build_providers(settings)
    check_sign_in_secrets(settings)
    engine = create_engine(settings.database_url) if settings.database_url else None
    if engine is not None and settings.app_env != "dev":
        check_app_role(engine)  # a role that can change the schema refuses to start (#157)
    api = FastAPI(title="Wedding planner API", docs_url=None, redoc_url=None, openapi_url=None)
    api.state.settings = settings
    api.state.providers = providers
    api.state.engine = engine
    sessions = Sessions(engine, clock) if engine is not None else None
    api.state.sessions = sessions
    api.state.access = Access(engine) if engine is not None else None
    links = MagicLinks(engine, settings.link_hash_key, clock) if engine is not None and settings.link_hash_key else None

    def public_address(key: str) -> str:
        return providers.storage.public_address("public", key)
    # The only holder of the email senders: everything the app emails goes through `sending.submit`.
    sending = (
        SendingAccount(
            engine, {"wedding_domain": providers.email, "gmail": providers.gmail_email}, clock, settings.app_origin,
            oauth=providers.gmail_oauth, tokens=providers.gmail_tokens, links=links, public_address=public_address,
        )
        if engine is not None else None
    )
    api.state.sending_account = sending
    api.state.links = links
    api.state.privacy_gate = PrivacyGate(engine) if engine is not None else None

    api.add_exception_handler(NotSignedIn, not_signed_in_response)
    api.add_exception_handler(Forbidden, forbidden_response)
    api.add_exception_handler(OutsideReach, outside_reach_response)
    api.add_exception_handler(LinkNotFound, link_not_found_response)
    api.add_exception_handler(PrivacyNoticeRequired, privacy_notice_required_response)

    @api.exception_handler(ConsentRequired)
    async def consent_required(request: Request, exc: ConsentRequired):
        return JSONResponse(
            {"error": "consent_required", "kind": exc.kind}, status_code=409, headers={"Cache-Control": "no-store"}
        )

    @api.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        # FastAPI's default body echoes the input (an email, a code); say nothing.
        return JSONResponse({"error": "invalid_request"}, status_code=422)

    @api.middleware("http")
    async def refuse_cross_origin(request: Request, call_next):
        if not origin_allowed(request, settings.app_origin):
            return JSONResponse({"error": "cross_origin"}, status_code=403)
        response = await call_next(request)
        if request.url.path.startswith("/api/auth/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Added last, so outermost: every answer (a cross-origin 403 too) carries the request ID.
    api.add_middleware(RequestIdMiddleware)

    if engine is not None and settings.code_hash_key:
        api.include_router(
            auth_router(
                engine,
                OneTimeCodes(
                    engine,
                    settings.code_hash_key,
                    clock,
                    settings.code_requests_per_address,
                    settings.code_requests_per_client,
                ),
                sessions,
                sending,
                settings,
                clock,
            )
        )

    if engine is not None and settings.code_hash_key:
        limiter = ReportLimiter(engine, settings.code_hash_key, clock, settings.client_errors_per_minute)
        api.include_router(client_errors_router(limiter))

    if engine is not None:
        help_limiter = (
            ReportLimiter(engine, settings.code_hash_key, clock, settings.help_number_reads_per_minute, purpose="help-number")
            if settings.code_hash_key
            else None
        )
        api.include_router(help_number_router(engine, help_limiter))

    if engine is not None:
        api.include_router(people_router(engine, sending, settings))
        api.include_router(grants_router(engine))
        api.include_router(directory_router(engine))
        api.include_router(my_access_router(engine))
        api.include_router(rsvp_access_router(engine))
        api.include_router(rsvp_staff_router(engine, clock))
        api.include_router(households_router(engine, clock))
        api.include_router(health_notes_router(engine, providers.sealed_data, clock))
        api.include_router(circle_router(engine, clock))
        api.include_router(circles_router(engine, clock))
        api.include_router(proposals_router(engine, clock))
        api.include_router(imports_router(engine, clock))
        api.include_router(settings_router(engine))
        api.include_router(sending_account_router(engine, sending, settings))
        api.include_router(email_queue_router(engine, sending))
        api.include_router(
            bulk_runs_router(engine, sending, providers.scheduler, clock, public_address, wedding_domain_configured(settings))
        )
        api.include_router(overrides_router(engine))
        api.include_router(translations_router(engine))
        api.include_router(invitation_wording_router(engine, clock, providers.storage))
        api.include_router(ceremonies_router(engine))
        api.include_router(external_links_router(engine))
        api.include_router(ceremony_assets_router(engine, providers))
        api.include_router(invitations_router(engine, clock))
        api.include_router(triage_router(engine, clock, providers.storage))
        api.include_router(schedule_changes_router(engine, clock, providers.scheduler))
        api.include_router(hot_periods_router(engine, providers.scheduler, clock))
        api.include_router(places_router(engine, clock))
        api.include_router(hotels_router(engine))
        api.include_router(vendors_router(engine))
        api.include_router(headcounts_router(engine, clock, providers.headcount_estimator))
        api.include_router(sending_progress_router(engine, clock))
        api.include_router(send_runs_router(engine, clock))
    api.include_router(public_contact_router(settings))
    api.include_router(events_router())
    if api.state.links is not None:
        api.include_router(link_router(engine))
        api.include_router(deletion_requests_router(engine, sending, clock))
        api.include_router(privacy_notice_router(engine, clock, settings))
        api.include_router(link_home_router(engine, clock, providers.storage))
        api.include_router(link_consents_router(engine, providers.sealed_data, clock))
        api.include_router(link_management_router(engine, api.state.links, clock, settings.app_origin))
        api.include_router(rsvp_router(engine, clock))
        api.include_router(dispatch_router(engine, api.state.links, clock, settings, providers.storage))

    @api.get("/api/health")
    def health():
        """Unauthenticated; carries no personal data."""
        revision, database = None, "unreachable"
        if engine is not None:
            try:
                with engine.connect() as conn:
                    revision = current_revision(conn)
                database = "ok"
            except Exception:
                pass
        body = {
            "environment": settings.app_env,
            "release": settings.release,
            "schema_revision": revision,
            "database": database,
        }
        return JSONResponse(body, status_code=200 if database == "ok" else 503)

    if settings.app_env == "dev":
        from .dev_routes import dev_router

        api.include_router(dev_router(providers, engine, clock, sending, settings.email_from_domain or "dev.invalid"))

    return api


def __getattr__(name: str):
    # `wedding_api.app:app` for uvicorn and the Lambda Web Adapter, built on
    # first access (cold start) so importing this module in tests needs no env.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
