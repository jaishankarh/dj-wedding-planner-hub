"""Shared fixtures and helpers for tests that sign in as the seeded staff and call the HTTP API
(Spec 1.1). Import what you need into a test module:

    from staff_harness import Clock, clock, dev_db, make_client, client, sign_in_as, outbox

`sign_in_as(client, "admin-1")` signs a client in as the seeded person with that roster key
(a real code from the fake outbox, no backdoor).
"""

import shutil
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from wedding_api import ops
from wedding_api.app import create_app
from wedding_api.seed_data import seed_email

from conftest import ADMIN_URL, TEMPLATE_FAKES, _admin, apply_roles, query, roles_env


class Clock:
    def __init__(self):
        self.now = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def dev_db(seeded_template, app_env, tmp_path):
    """A private copy of the migrated, seeded database: change it freely."""
    name = f"t_{uuid.uuid4().hex[:10]}"
    _admin(f'CREATE DATABASE "{name}" TEMPLATE "{seeded_template}"')
    url = f"{ADMIN_URL.rsplit('/', 1)[0]}/{name}"
    apply_roles(url)  # a copy keeps the roles and tables but not the database-level grants (reset-and-seed needs CREATE)
    fakes = tmp_path / "fakes"
    shutil.copytree(TEMPLATE_FAKES[seeded_template], fakes)  # the seed's sealed keys and sample files
    app_env(app_env="dev", **roles_env(url), fake_provider_dir=str(fakes))
    yield url
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def make_client(dev_db, clock):
    clients = []

    def make():
        client = TestClient(create_app(clock=clock), base_url="https://testserver")
        clients.append(client)
        return client

    yield make
    for c in clients:
        c.close()


@pytest.fixture
def client(make_client):
    return make_client()


def no_enter_rsvps_by_default(db_url):
    """Take Enter RSVPs out of every Role's default, as the Super Admin may (Admins and Inviters hold it
    from the start, ADR-022): for tests of the gate itself and of granting or asking for it."""
    query(db_url, "UPDATE enter_rsvps_rules SET default_roles = '{}'")


def outbox(client, to):
    return [m for m in client.get("/api/dev/outbox.json").json()["messages"] if m["to"] == [to]]


def accept_notice(client, token, language="en"):
    """Accept the current Privacy Notice on this link, as its first visitor does (Spec 4.1, #207)."""
    path = "/api/link/privacy-notice"
    version = client.get(path, headers={"X-Link-Token": token}).json()["version"]
    response = client.post(f"{path}/accept", headers={"X-Link-Token": token}, json={"version": version, "language": language})
    assert response.status_code == 204, response.text


def sign_in_with(client, email):
    assert client.post("/api/auth/code", json={"email": email}).status_code == 200
    text = outbox(client, email)[-1]["text"]
    code = next(w for w in text.split() if len(w) == 6 and w.isdigit())
    response = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert response.status_code == 200
    return response


def sign_in_as(client, key):
    """Sign `client` in as the seeded person with this roster key (`super-admin`, `admin-1`, ...)."""
    client.seed_key = key
    return sign_in_with(client, seed_email(key))


def connect_gmail(boss, address="wedding.dev@gmail.invalid"):
    """Connect Gmail the way the Super Admin does, against the fake Google: Connect, Google's consent
    (the dev endpoint approves at once), the return with the code. Returns the final redirect's address."""
    started = boss.post("/api/settings/sending-account/gmail/connect", json={"address": address})
    assert started.status_code == 200, started.text
    consent = boss.get(started.json()["authorization_url"], follow_redirects=False)
    assert consent.status_code == 303, consent.text
    back = boss.get(consent.headers["location"], follow_redirects=False)
    assert back.status_code == 303, back.text
    return back.headers["location"]


def refuse_gmail_grant(boss):
    """Google revokes the grant (the Super Admin removed the app in their Google account)."""
    assert boss.post("/api/dev/google/revoke").status_code == 200
