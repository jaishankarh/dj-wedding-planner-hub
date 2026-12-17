"""The health endpoint, seen from outside through an ASGI client."""

from fastapi.testclient import TestClient

from wedding_api import ops
from wedding_api.app import create_app


def test_health_reports_environment_release_and_schema_revision(empty_db, app_env):
    app_env(app_env="dev", release="abc1234", database_url=empty_db)
    assert ops.main(["migrate"]) == 0

    with TestClient(create_app()) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "environment": "dev",
        "release": "abc1234",
        "schema_revision": "0001",
        "database": "ok",
    }
