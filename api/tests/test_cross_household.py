"""The shared cross-Household test (Spec 0.2, #155): every entry of the catalogue
(`cross_household.py`) is tried with the caller's own link, another Household's link, the
caller's link plus another Household's ids, a revoked link and no link. Nothing of the other
Household may come back. The inventory half fails when a Magic Link route has no entry."""

import pytest
from fastapi import Depends

from cross_household import CATALOGUE, LINK_REFUSAL, Entry, Probe, Target, markers, uncovered_routes
from staff_harness import Clock, clock, client, dev_db, make_client  # noqa: F401 (fixtures)
from wedding_api import route_policy
from wedding_api.app import create_app
from wedding_api.magic_links import gated_scope, link_scope
from wedding_api.route_policy import MAGIC_LINK, PRE_ACCEPTANCE, gated_routes, undeclared_routes
from wedding_api.seed_data import build_cast

CAST = build_cast()
HOME = Target(CAST.households[0], CAST.households[0].guests[0])
OTHER = Target(CAST.households[1], CAST.households[1].guests[0])
KINDS = ["household", "guest"]


def issue(links, target: Target, kind: str) -> str:
    guest = target.guest.id if kind == "guest" else None
    return links.reissue(household=target.household.id, guest=guest)


def call(client, entry: Entry, target: Target, token: str | None, query: str = ""):
    probe: Probe = entry.aim(target)
    headers = {"X-Link-Token": token} if token is not None else {}
    path = entry.path.format(**probe.path_params) + probe.query
    if query:
        path += ("&" + query.lstrip("?")) if probe.query else query
    return client.request(entry.method, path, headers=headers, json=probe.json)


def carries(response, target: Target) -> list[str]:
    return [m for m in markers(target) if m in response.text]


@pytest.fixture
def links(client):
    return client.app.state.links


# --- The catalogue covers every Magic Link route --------------------------------------------


def test_every_magic_link_route_has_a_catalogue_entry(client):
    assert uncovered_routes(client.app) == []
    assert set(CATALOGUE) == set(MAGIC_LINK)  # and no stale entry for a route that's gone


def test_a_magic_link_route_without_an_entry_fails_the_catalogue_check(dev_db, monkeypatch):
    app = create_app()

    @app.get("/api/link-test-only/things")
    def things(scope=Depends(gated_scope)):
        return {}

    monkeypatch.setattr(route_policy, "MAGIC_LINK", MAGIC_LINK | {("GET", "/api/link-test-only/things")})

    assert undeclared_routes(app) == []
    assert uncovered_routes(app) == ["GET /api/link-test-only/things"]


def test_a_listed_magic_link_route_that_skips_the_dependency_fails_the_inventory(dev_db, monkeypatch):
    app = create_app()

    @app.get("/api/link-test-only/forgot")
    def forgot():
        return {}

    monkeypatch.setattr(route_policy, "MAGIC_LINK", MAGIC_LINK | {("GET", "/api/link-test-only/forgot")})

    assert undeclared_routes(app) == ["GET /api/link-test-only/forgot: a Magic Link route must take link_scope"]


def test_a_route_taking_the_dependency_but_not_listed_fails_the_inventory(dev_db):
    app = create_app()

    @app.get("/api/link-test-only/unlisted")
    def unlisted(scope=Depends(link_scope)):
        return {}

    assert undeclared_routes(app) == ["GET /api/link-test-only/unlisted: takes link_scope but isn't in MAGIC_LINK"]
    assert uncovered_routes(app) == ["GET /api/link-test-only/unlisted"]


# --- Each entry, each way in ----------------------------------------------------------------

ENTRIES = sorted(CATALOGUE.values(), key=lambda e: e.key)
IDS = [f"{e.method} {e.path}" for e in ENTRIES]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_the_callers_own_link_works_so_the_probe_is_live(client, links, entry, kind):
    response = call(client, entry, HOME, issue(links, HOME, kind))

    if kind == "guest" and entry.guest_refusal is not None:
        assert (response.status_code, response.json()) == entry.guest_refusal
    else:
        assert response.status_code == entry.ok_status


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_another_households_link_reaches_none_of_this_households_data(client, links, entry, kind):
    issue(links, HOME, kind)

    response = call(client, entry, HOME, issue(links, OTHER, kind))

    if entry.ids_refusal is not None:
        assert (response.status_code, response.json()) == entry.ids_refusal
    assert carries(response, HOME) == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_the_callers_link_with_another_households_ids_reaches_none_of_its_data(client, links, entry, kind):
    issue(links, OTHER, kind)

    response = call(client, entry, OTHER, issue(links, HOME, kind))

    if entry.ids_refusal is not None:
        assert (response.status_code, response.json()) == entry.ids_refusal
    assert carries(response, OTHER) == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_a_revoked_link_is_refused_with_no_data(client, links, entry, kind):
    revoked = issue(links, HOME, kind)
    issue(links, HOME, kind)  # reissue revokes it

    response = call(client, entry, HOME, revoked)

    assert (response.status_code, response.json()) == LINK_REFUSAL
    assert carries(response, HOME) == []


@pytest.mark.parametrize("entry", ENTRIES, ids=IDS)
def test_no_link_is_refused_with_no_data_even_with_the_token_in_the_query(client, links, entry):
    token = issue(links, HOME, "household")

    for response in (call(client, entry, HOME, None), call(client, entry, HOME, None, query=f"?token={token}")):
        assert (response.status_code, response.json()) == LINK_REFUSAL
        assert carries(response, HOME) == []


# --- The privacy gate (Spec 4.1, #207) ------------------------------------------------------

FRESH = Target(CAST.households[7], CAST.households[7].guests[0])  # seeded without a Consent
GATED = [e for e in ENTRIES if e.key not in PRE_ACCEPTANCE]


def test_every_magic_link_route_is_either_gated_or_on_the_pre_acceptance_list(client):
    assert set(gated_routes(client.app)) == set(MAGIC_LINK) - PRE_ACCEPTANCE
    assert PRE_ACCEPTANCE <= MAGIC_LINK


def test_a_magic_link_route_that_skips_the_gate_fails_the_inventory(dev_db, monkeypatch):
    app = create_app()

    @app.get("/api/link-test-only/ungated")
    def ungated(scope=Depends(link_scope)):
        return {}

    monkeypatch.setattr(route_policy, "MAGIC_LINK", MAGIC_LINK | {("GET", "/api/link-test-only/ungated")})

    assert undeclared_routes(app) == [
        "GET /api/link-test-only/ungated: a Magic Link route must pass the privacy gate or be in PRE_ACCEPTANCE"
    ]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("entry", GATED, ids=[f"{e.method} {e.path}" for e in GATED])
def test_every_gated_route_refuses_before_acceptance(client, links, entry, kind):
    response = call(client, entry, FRESH, issue(links, FRESH, kind))

    assert (response.status_code, response.json()) == (409, {"error": "privacy_notice_required", "version": 2})
    assert carries(response, FRESH) == []


def test_another_households_acceptance_records_nothing_for_this_one(client, links):
    mine = issue(links, FRESH, "household")
    accept = CATALOGUE[("POST", "/api/link/privacy-notice/accept")]

    assert call(client, accept, FRESH, issue(links, OTHER, "household")).status_code == 204

    assert call(client, CATALOGUE[("GET", "/api/link/home")], FRESH, mine).status_code == 409
