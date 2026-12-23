"""The public pages' contact address (#378): the family mailbox, from settings (SSM in staging and
production), never from the repository or the database, readable without signing in."""

import pytest
from fastapi.testclient import TestClient

from staff_harness import client, clock, dev_db, make_client, outbox  # noqa: F401
from wedding_api.public_contact import public_contact_router
from wedding_api.route_policy import PUBLIC
from wedding_api.settings import Settings


def read(app_env: str, family_mailbox: str | None) -> dict:
    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(public_contact_router(Settings(app_env, "local", None, None, family_mailbox=family_mailbox)))
    return TestClient(app).get("/api/public-contact").json()


def test_it_is_a_declared_public_route():
    assert ("GET", "/api/public-contact") in PUBLIC


def test_anyone_reads_the_family_mailbox_without_signing_in(client):
    answer = client.get("/api/public-contact")

    assert answer.status_code == 200
    assert answer.json() == {"email": "family@seed.invalid"}  # dev's invented stand-in


@pytest.mark.parametrize("app_env", ["staging", "production"])
def test_a_deployed_stack_answers_with_its_own_setting(app_env):
    assert read(app_env, "families@example.org") == {"email": "families@example.org"}


@pytest.mark.parametrize("value", [None, "", "not an address", "two@example.org, more@example.org"])
def test_a_missing_or_unusable_setting_gives_nothing_rather_than_an_invented_address(value):
    assert read("production", value) == {}
