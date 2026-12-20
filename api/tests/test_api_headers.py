"""Every `/api` response is never cached and never sniffed (Spec 0.2, #152): `Cache-Control: no-store`
and `X-Content-Type-Options: nosniff` on a public route, a signed-in route and every kind of refusal."""

import pytest

from staff_harness import Clock, clock, dev_db, make_client, client, sign_in_as  # noqa: F401

PRIVATE = {"cache-control": "no-store", "x-content-type-options": "nosniff"}


def assert_private(response):
    for name, value in PRIVATE.items():
        assert response.headers.get(name) == value, f"{response.request.url.path} {response.status_code}: {name}"


def test_a_public_route_is_not_cached(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert_private(response)


def test_a_public_write_is_not_cached(client):
    response = client.post("/api/client-errors", json={"kind": "error", "app": "web", "screen": "home", "path": "/", "release": "abc1234", "error_type": "Error"})
    assert response.status_code == 204
    assert_private(response)


def test_a_signed_in_route_is_not_cached(client):
    sign_in_as(client, "super-admin")
    for path in ("/api/auth/me", "/api/my-access", "/api/people"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert_private(response)


@pytest.mark.parametrize(
    "path, status",
    [
        ("/api/people", 401),  # not signed in
        ("/api/link", 404),  # no link token: the one "link_not_found"
        ("/api/nothing-here", 404),  # no route
    ],
)
def test_a_refused_route_is_not_cached(client, path, status):
    response = client.get(path)
    assert response.status_code == status
    assert_private(response)


def test_a_permission_refusal_is_not_cached(client):
    sign_in_as(client, "inviter-1")
    response = client.get("/api/directory/staff")
    assert response.status_code == 403
    assert_private(response)


def test_a_cross_origin_refusal_is_not_cached(client):
    response = client.post("/api/auth/code", json={"email": "x@seed.invalid"}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert_private(response)


def test_an_invalid_request_is_not_cached(client):
    response = client.post("/api/auth/code", json={"nope": 1})
    assert response.status_code == 422
    assert_private(response)
