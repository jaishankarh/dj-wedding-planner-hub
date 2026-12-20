"""The health endpoint, seen from outside through an ASGI client."""

from fastapi.testclient import TestClient

from wedding_api import ops
from wedding_api.app import create_app
from wedding_api.db import script_directory  # noqa: E402

HEAD = script_directory().get_current_head()

from conftest import roles_env


def test_health_reports_environment_release_and_schema_revision(empty_db, app_env):
    app_env(app_env="dev", release="abc1234", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    with TestClient(create_app()) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "environment": "dev",
        "release": "abc1234",
        "schema_revision": HEAD,
        "database": "ok",
    }


def test_health_reports_unreachable_database_without_failing(app_env):
    app_env(app_env="dev", release="abc1234", database_url="postgresql://postgres@127.0.0.1:1/nowhere")

    with TestClient(create_app()) as client:
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {
        "environment": "dev",
        "release": "abc1234",
        "schema_revision": None,
        "database": "unreachable",
    }


def test_health_needs_no_login_and_returns_only_its_four_fields(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))

    with TestClient(create_app()) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert set(response.json()) == {"environment", "release", "schema_revision", "database"}
    assert response.json()["schema_revision"] is None
    assert response.json()["release"] == "local"
