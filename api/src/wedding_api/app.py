"""The FastAPI application. `app` is built at import, i.e. at Lambda cold start."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .db import create_engine, current_revision
from .settings import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    engine = create_engine(settings.database_url) if settings.database_url else None
    api = FastAPI(title="Wedding planner API", docs_url=None, redoc_url=None, openapi_url=None)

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

    return api


def __getattr__(name: str):
    # `wedding_api.app:app` for uvicorn and the Lambda Web Adapter, built on
    # first access (cold start) so importing this module in tests needs no env.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
