"""`GET /api/link` and the `link_scope` dependency through the HTTP API (Spec 0.2, #155)."""

import json

import pytest

from staff_harness import Clock, clock, client, dev_db, make_client  # noqa: F401 (fixtures)
from wedding_api import logs
from wedding_api.seed_data import build_cast

CAST = build_cast()
HOME = CAST.households[0]
NOT_FOUND = {"error": "link_not_found"}


@pytest.fixture
def links(client):
    return client.app.state.links


def get_link(client, token=None, **kwargs):
    headers = {"X-Link-Token": token} if token is not None else {}
    return client.get("/api/link", headers=headers, **kwargs)


def test_a_household_link_answers_only_its_kind(client, links):
    token = links.issue(household=HOME.id)

    response = get_link(client, token)

    assert response.status_code == 200
    assert response.json() == {"kind": "household"}
    assert response.headers["Cache-Control"] == "no-store"


def test_a_guest_link_answers_only_its_kind(client, links):
    token = links.issue(household=HOME.id, guest=HOME.guests[0].id)

    assert get_link(client, token).json() == {"kind": "guest"}


def test_missing_unknown_malformed_and_revoked_links_get_the_identical_404(client, links):
    revoked = links.issue(household=HOME.id)
    links.reissue(household=HOME.id)

    answers = [get_link(client), get_link(client, "A" * 22), get_link(client, "!"), get_link(client, revoked)]

    assert {r.status_code for r in answers} == {404}
    assert {r.text for r in answers} == {json.dumps(NOT_FOUND, separators=(",", ":"))}
    assert all(r.headers["Cache-Control"] == "no-store" for r in answers)


def test_a_reissued_link_works_at_once(client, links):
    links.issue(household=HOME.id)

    fresh = links.reissue(household=HOME.id)

    assert get_link(client, fresh).status_code == 200


def test_a_token_in_the_query_string_path_or_a_cookie_is_ignored(client, links):
    token = links.issue(household=HOME.id)

    assert client.get(f"/api/link?token={token}").json() == NOT_FOUND
    assert client.get(f"/api/link?X-Link-Token={token}").json() == NOT_FOUND
    assert client.get(f"/api/link/{token}").status_code == 404
    client.cookies.set("X-Link-Token", token)
    assert client.get("/api/link").json() == NOT_FOUND


def test_the_token_never_appears_in_a_log_line(client, links):
    with logs.capture() as lines:
        token = links.reissue(household=HOME.id)
        get_link(client, token)
        client.get(f"/api/link?token={token}")
        client.get(f"/api/link/{token}")
        links.reissue(household=HOME.id)
        get_link(client, token)  # now revoked

    text = json.dumps(lines)
    assert lines and token not in text
    assert any(line["event"] == "link refused" and line["route"] == "/api/link" for line in lines)
    assert [line["route"] for line in lines if line["event"] == "request"] == ["/api/link", "/api/link", "unmatched", "/api/link"]
