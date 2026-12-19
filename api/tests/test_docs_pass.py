"""The Docs Pass endpoint through the HTTP API (seam 1): real PostgreSQL, fake email,
injectable clock. The pass format is shared with the edge function (seam 3), whose
vectors come from `docs_pass_vectors.py`."""

import uuid
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import query
from test_staff_sign_in import EMAIL, client, clock, dev_db, make_client, sign_in  # noqa: F401
from wedding_api import docs_pass
from wedding_api.seed_data import staff_id

DOCS = "http://127.0.0.1:8002"
COOKIE = "__Secure-docs-pass-dev"
KEY = "dev-only-docs-pass-key-not-a-secret"


def pass_from(response):
    header = next(h for h in response.headers.get_list("set-cookie") if h.startswith(COOKIE + "="))
    return header


def cookie_value(response):
    return pass_from(response).split(";", 1)[0].split("=", 1)[1]


def get_pass(client, next_="/manuals/admin/"):
    return client.get("/api/auth/docs-pass", params={"next": next_}, follow_redirects=False)


def test_docs_area_follows_the_effective_permissions_alone():
    assert docs_pass.docs_area({"view_developer_docs", "view_day"}) == "all"
    assert docs_pass.docs_area({"view_day", "manage_households"}) == "manuals"
    assert docs_pass.docs_area(set()) == "manuals"


def test_without_a_session_it_goes_to_sign_in_and_then_back(client):
    response = get_pass(client, "/manuals/admin/")

    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert location.path == "/sign-in"
    back = parse_qs(location.query)["next"][0]
    assert back.startswith("/api/auth/docs-pass?")
    assert parse_qs(urlsplit(back).query)["next"] == ["/manuals/admin/"]
    assert COOKIE not in response.headers.get("set-cookie", "")
    assert response.headers["cache-control"] == "no-store"


def test_a_signed_in_super_admin_gets_an_all_pass_and_goes_back_to_the_page(client, clock):
    sign_in(client)

    response = get_pass(client, "/runbook/")

    assert response.status_code == 302
    assert response.headers["location"] == DOCS + "/runbook/"
    claims = docs_pass.verify(cookie_value(response), [KEY], "dev", clock().timestamp())
    assert claims.area == "all"
    assert claims.user == str(staff_id("super-admin"))
    assert claims.expires == int(clock().timestamp()) + 15 * 60


def test_the_pass_cookie_is_scoped_for_the_docs_host_and_named_for_the_environment(client):
    sign_in(client)

    header = pass_from(get_pass(client)).lower()

    assert header.startswith("__secure-docs-pass-dev=")
    for part in ("secure", "httponly", "samesite=lax", "path=/", "max-age=900"):
        assert part in header
    assert "domain=" not in header  # dev sets no wedding domain; staging and production set DOCS_COOKIE_DOMAIN


@pytest.mark.parametrize("role", ["admin", "inviter", "coordinator"])
def test_each_other_role_gets_a_manuals_pass(client, clock, dev_db, role):
    user = uuid.uuid4()
    email = f"{role}@seed.invalid"
    query(dev_db, f"INSERT INTO users (id, name, email, role) VALUES ('{user}', 'Test {role}', '{email}', '{role}')")
    sign_in(client, email)

    response = get_pass(client)

    claims = docs_pass.verify(cookie_value(response), [KEY], "dev", clock().timestamp())
    assert claims.area == "manuals"
    assert claims.user == str(user)


@pytest.mark.parametrize(
    "wanted",
    [
        "https://evil.example/manuals/",
        "//evil.example/manuals/",
        "http://127.0.0.1:8002.evil.example/",
        "http://127.0.0.1:8002@evil.example/",
        "https://127.0.0.1:8002/",
        "/\\evil.example",
        "javascript:alert(1)",
        "manuals/admin/",
        "/manuals/\r\nSet-Cookie: x=1",
        "",
    ],
)
def test_any_next_off_the_docs_host_goes_to_the_docs_root(client, wanted):
    sign_in(client)

    response = get_pass(client, wanted)

    assert response.status_code == 302
    assert response.headers["location"] == DOCS + "/"


def test_a_full_docs_host_url_is_accepted_and_keeps_its_path_and_query(client):
    sign_in(client)

    response = get_pass(client, DOCS + "/manuals/admin/?q=sign#top")

    assert response.headers["location"] == DOCS + "/manuals/admin/?q=sign"


def test_an_open_redirect_is_refused_before_sign_in_too(client):
    response = get_pass(client, "https://evil.example/")

    back = parse_qs(urlsplit(response.headers["location"]).query)["next"][0]
    assert parse_qs(urlsplit(back).query)["next"] == ["/"]


def test_an_issued_pass_keeps_working_until_it_expires_even_after_sign_out(client, clock):
    sign_in(client)
    value = cookie_value(get_pass(client))
    client.post("/api/auth/sign-out")

    clock.advance(minutes=14, seconds=59)
    assert docs_pass.verify(value, [KEY], "dev", clock().timestamp()) is not None
    clock.advance(seconds=1)
    assert docs_pass.verify(value, [KEY], "dev", clock().timestamp()) is None

    # and with the session gone, a fresh pass is refused: the reader is sent to sign in
    assert get_pass(client).headers["location"].startswith("/sign-in")


def test_a_deactivated_user_gets_no_new_pass(client, dev_db):
    sign_in(client)
    query(dev_db, "UPDATE users SET active = false")

    response = get_pass(client)

    assert response.headers["location"].startswith("/sign-in")
    assert COOKIE not in response.headers.get("set-cookie", "")


def test_the_pass_never_carries_the_email_or_the_name(client):
    sign_in(client)

    value = cookie_value(get_pass(client))

    assert docs_pass.decode_payload(value)["u"] == str(staff_id("super-admin"))
    assert EMAIL not in value and "Meera" not in value


def test_passes_are_signed_with_the_environment_and_key_that_issued_them(client, clock):
    sign_in(client)
    value = cookie_value(get_pass(client))
    now = clock().timestamp()

    assert docs_pass.verify(value, [KEY], "dev", now) is not None
    assert docs_pass.verify(value, ["another-key-another-key-another-key"], "dev", now) is None
    assert docs_pass.verify(value, [KEY], "staging", now) is None
    assert docs_pass.verify(value[:-2] + "AA", [KEY], "dev", now) is None
    assert docs_pass.verify(value, ["another-key-another-key-another-key", KEY], "dev", now) is not None  # previous key
