"""External Links: Photo Album and Live Stream per Ceremony (Spec 3.2, #180), through the HTTP API against a
real PostgreSQL with the seed wedding. admin-1 holds Manage Invitations; inviter-1 holds Send to Circle."""

import logging
import socket
import urllib.request

import pytest

from conftest import query
from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api import external_links, ops
from wedding_api.db import create_engine
from wedding_api.seed_data import KNOWN_SEED_GUEST, staff_id

FORBIDDEN = {"error": "forbidden", "message": "You don't have permission to do this."}
ALBUM = "https://photos.example.invalid/album/secret-album-token-91"
STREAM = "https://stream.example.invalid/live/secret-stream-token-77"


def signed_in(make_client, key):
    person = make_client()
    sign_in_as(person, key)
    return person


@pytest.fixture
def admin(make_client):
    return signed_in(make_client, "admin-1")


@pytest.fixture
def inviter(make_client):
    return signed_in(make_client, "inviter-1")


@pytest.fixture
def ceremonies(admin):
    found = {c["name"]: c["id"] for c in admin.get("/api/ceremonies").json()["ceremonies"]}
    return found


def url(ceremony_id, kind=None):
    base = f"/api/ceremonies/{ceremony_id}/external-links"
    return f"{base}/{kind}" if kind else base


def test_an_admin_sets_changes_reads_and_clears_both_kinds(admin, ceremonies):
    c = ceremonies["Beach Party"]
    empty = admin.get(url(c)).json()
    assert empty["links"] == {"photo_album": None, "live_stream": None}

    first = admin.put(url(c, "photo_album"), json={"url": ALBUM})
    assert first.status_code == 200
    assert admin.put(url(c, "live_stream"), json={"url": STREAM}).status_code == 200
    got = admin.get(url(c)).json()["links"]
    assert got["photo_album"]["url"] == ALBUM and got["live_stream"]["url"] == STREAM
    assert got["photo_album"]["set_by"] == "Meera Seedwell" or got["photo_album"]["set_by"]
    assert got["photo_album"]["set_at"]

    admin.put(url(c, "photo_album"), json={"url": "https://photos.example.invalid/album/second"})  # replaces
    assert admin.get(url(c)).json()["links"]["photo_album"]["url"] == "https://photos.example.invalid/album/second"
    assert query_count(admin, c) == 2

    assert admin.delete(url(c, "photo_album")).status_code == 200
    again = admin.get(url(c)).json()["links"]
    assert again["photo_album"] is None and again["live_stream"]["url"] == STREAM
    assert admin.delete(url(c, "photo_album")).status_code == 200  # clearing nothing is fine


def query_count(admin, c):
    return sum(1 for v in admin.get(url(c)).json()["links"].values() if v)


@pytest.mark.parametrize(
    "bad",
    [
        "http://photos.example.invalid/a",
        "javascript:alert(1)",
        "/relative/path",
        "photos.example.invalid/a",
        "ftp://x.example.invalid/a",
        "https://",
        "https://has space.example.invalid/x",
        "https://" + "a" * 1990 + ".example.invalid/",
        "",
        None,
        42,
    ],
)
def test_only_absolute_https_addresses_up_to_2000_characters_and_the_refusal_never_echoes_the_value(admin, ceremonies, bad):
    c = ceremonies["Beach Party"]
    refused = admin.put(url(c, "photo_album"), json={"url": bad})

    assert refused.status_code == 422
    assert refused.json()["error"] == "invalid_link"
    if isinstance(bad, str) and bad:
        assert bad[:30] not in refused.text
    assert admin.get(url(c)).json()["links"]["photo_album"] is None


def test_a_2000_character_https_address_is_accepted_and_2001_is_not(admin, ceremonies):
    c = ceremonies["Beach Party"]
    base = "https://x.example.invalid/"
    assert admin.put(url(c, "live_stream"), json={"url": base + "a" * (2000 - len(base))}).status_code == 200
    assert admin.put(url(c, "live_stream"), json={"url": base + "a" * (2001 - len(base))}).status_code == 422


def test_an_unknown_kind_or_ceremony_is_not_found_and_a_bad_body_is_invalid(admin, ceremonies):
    c = ceremonies["Beach Party"]
    assert admin.put(url(c, "podcast"), json={"url": ALBUM}).status_code == 404
    assert admin.put(url("00000000-0000-0000-0000-000000000000", "photo_album"), json={"url": ALBUM}).status_code == 404
    assert admin.get(url("not-a-uuid")).status_code == 404
    assert admin.put(url(c, "photo_album"), content="nope").status_code == 422
    assert admin.put(url(c, "photo_album"), json={"url": ALBUM, "extra": 1}).status_code == 422


def test_a_link_cannot_be_changed_through_another_ceremonys_path(admin, ceremonies):
    a, b = ceremonies["Beach Party"], ceremonies["Reception"]
    admin.put(url(a, "photo_album"), json={"url": ALBUM})

    admin.put(url(b, "photo_album"), json={"url": STREAM})
    admin.delete(url(b, "live_stream"))

    assert admin.get(url(a)).json()["links"]["photo_album"]["url"] == ALBUM
    assert admin.get(url(b)).json()["links"]["photo_album"]["url"] == STREAM
    admin.delete(url(b, "photo_album"))
    assert admin.get(url(a)).json()["links"]["photo_album"]["url"] == ALBUM


def test_an_inviter_reads_but_cannot_write(admin, inviter, ceremonies):
    c = ceremonies["Beach Party"]
    admin.put(url(c, "photo_album"), json={"url": ALBUM})

    assert inviter.get(url(c)).json()["links"]["photo_album"]["url"] == ALBUM
    for response in (inviter.put(url(c, "photo_album"), json={"url": STREAM}), inviter.delete(url(c, "photo_album"))):
        assert response.status_code == 403
        assert response.json() == FORBIDDEN
    assert admin.get(url(c)).json()["links"]["photo_album"]["url"] == ALBUM


def test_a_coordinator_is_refused_everything_with_no_data(admin, make_client, ceremonies):
    c = ceremonies["Beach Party"]
    admin.put(url(c, "photo_album"), json={"url": ALBUM})
    coordinator = signed_in(make_client, "coordinator-1")

    for response in (
        coordinator.get(url(c)),
        coordinator.put(url(c, "photo_album"), json={"url": STREAM}),
        coordinator.delete(url(c, "photo_album")),
    ):
        assert response.status_code == 403
        assert response.json() == FORBIDDEN
        assert "secret-album" not in response.text


def test_a_signed_out_caller_gets_401_and_no_data(admin, client, ceremonies):
    c = ceremonies["Beach Party"]
    admin.put(url(c, "photo_album"), json={"url": ALBUM})
    for response in (client.get(url(c)), client.put(url(c, "photo_album"), json={"url": STREAM}), client.delete(url(c, "photo_album"))):
        assert response.status_code == 401
        assert "secret-album" not in response.text


def test_the_super_admin_holds_both_permissions(make_client, ceremonies):
    boss = signed_in(make_client, "super-admin")
    c = ceremonies["Beach Party"]
    assert boss.put(url(c, "live_stream"), json={"url": STREAM}).status_code == 200
    assert boss.get(url(c)).status_code == 200


def test_no_outbound_request_is_made_when_setting_or_reading_a_link(admin, ceremonies, monkeypatch):
    c = ceremonies["Beach Party"]

    def boom(*args, **kwargs):
        raise AssertionError("an outbound request was made")

    # Patch only outbound paths (the test client is in-process, so it needs no sockets).
    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    try:
        import requests

        monkeypatch.setattr(requests.sessions.Session, "request", boom)
    except ImportError:
        pass
    try:
        import httpx

        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", boom)  # the real network transport; the test client has its own
    except ImportError:
        pass

    # The database connection is already pooled in this process; set, read and clear must not need the network.
    assert admin.put(url(c, "photo_album"), json={"url": ALBUM}).status_code == 200
    assert admin.get(url(c)).json()["links"]["photo_album"]["url"] == ALBUM
    assert admin.delete(url(c, "photo_album")).status_code == 200


def test_the_read_interface_returns_links_by_kind_for_several_ceremonies_at_once(admin, dev_db, ceremonies):
    a, b, c = ceremonies["Beach Party"], ceremonies["Reception"], ceremonies["Haldi"]
    admin.put(url(a, "photo_album"), json={"url": ALBUM})
    admin.put(url(a, "live_stream"), json={"url": STREAM})
    admin.put(url(b, "live_stream"), json={"url": "https://stream.example.invalid/b"})
    engine = create_engine(dev_db)
    with engine.connect() as conn:
        found = external_links.links_by_ceremony(conn, [a, b, c])
        assert external_links.links_by_ceremony(conn, []) == {}
    engine.dispose()

    assert found[a] == {"photo_album": ALBUM, "live_stream": STREAM}
    assert found[b] == {"live_stream": "https://stream.example.invalid/b"}
    assert c not in found or found[c] == {}
    assert external_links.KINDS == ("photo_album", "live_stream")


def test_the_seed_gives_a_ceremony_an_invented_album_and_stream_and_a_second_seed_adds_none(dev_db):
    rows = query(dev_db, "SELECT kind, url FROM ceremony_external_links ORDER BY kind")
    assert [r[0] for r in rows] == ["live_stream", "photo_album"]
    assert all(r[1].startswith("https://") and ".invalid" in r[1] for r in rows)
    assert ops.main(["seed"]) == 0
    assert query(dev_db, "SELECT count(*) FROM ceremony_external_links") == [(2,)]


def test_every_endpoint_logs_ids_kind_and_outcome_only_never_an_address_or_the_known_guest(admin, inviter, make_client, ceremonies, caplog):
    caplog.set_level(logging.DEBUG)
    c = ceremonies["Beach Party"]
    coordinator = signed_in(make_client, "coordinator-1")

    admin.put(url(c, "photo_album"), json={"url": ALBUM})
    admin.put(url(c, "photo_album"), json={"url": "http://secret-refused-token-5.example.invalid/"})
    admin.put(url(c, "live_stream"), json={"url": STREAM})
    admin.get(url(c))
    inviter.get(url(c))
    inviter.put(url(c, "photo_album"), json={"url": STREAM})
    coordinator.get(url(c))
    admin.delete(url(c, "photo_album"))

    lines = [r.getMessage() for r in caplog.records if r.name.startswith("wedding_api")]
    assert f"external link set ceremony={c} kind=photo_album by={staff_id('admin-1')}" in lines
    assert f"external link refused ceremony={c} kind=photo_album code=invalid_link by={staff_id('admin-1')}" in lines
    assert f"external link cleared ceremony={c} kind=photo_album by={staff_id('admin-1')}" in lines
    for secret in ("secret-album", "secret-stream", "secret-refused", "example.invalid", KNOWN_SEED_GUEST["name"], "Priya", "Testwani"):
        assert secret not in caplog.text, secret


def test_no_external_link_route_takes_a_household_parameter(dev_db):
    from wedding_api.app import create_app
    from wedding_api.route_policy import _flat_routes, undeclared_routes

    app = create_app()
    paths = [r.path for r in _flat_routes(app.routes) if "external-links" in getattr(r, "path", "")]
    assert len(paths) == 3
    assert not any("household" in p.lower() for p in paths)
    assert undeclared_routes(app) == []
