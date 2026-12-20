"""Shared fixtures. Tests run against a real PostgreSQL 16 given by URL.

    TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54316/postgres uv run pytest

`scripts/dev/test-all.sh` starts the local cluster and sets it for you. Each test
that asks for `empty_db` gets its own freshly created database, dropped after.
"""

import json
import os
import uuid

import boto3
import pytest
import sqlalchemy as sa
from moto import mock_aws

from wedding_api.db import script_directory

HEAD = script_directory().get_current_head()  # the newest migration; tests compare against it, never a literal

ADMIN_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:54316/postgres")


def _sa_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _admin(sql: str) -> None:
    engine = sa.create_engine(_sa_url(ADMIN_URL), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(sa.text(sql))
    engine.dispose()


@pytest.fixture
def empty_db():
    """URL of a new, empty database."""
    name = f"t_{uuid.uuid4().hex[:10]}"
    _admin(f'CREATE DATABASE "{name}"')
    yield f"{ADMIN_URL.rsplit('/', 1)[0]}/{name}"
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def app_env(monkeypatch):
    """Set the environment the app reads its settings from; returns a setter."""
    for key in (
        "APP_ENV", "RELEASE", "DATABASE_URL", "MIGRATOR_DATABASE_URL", "SSM_PREFIX",
        "STORAGE_PROVIDER", "EMAIL_PROVIDER", "PRIVATE_BUCKET", "PUBLIC_BUCKET", "EMAIL_FROM", "FAKE_PROVIDER_DIR",
        "CODE_HASH_KEY", "DOCS_PASS_KEY", "APP_ORIGIN", "DOCS_ORIGIN", "DOCS_COOKIE_DOMAIN", "SUPER_ADMIN_EMAIL", "SUPER_ADMIN_NAME",
        "FAMILY_MAILBOX", "EMAIL_ALLOW_LIST", "SEED_SIZE",
        "TRANSLATION_PROVIDER", "GOOGLE_PROJECT_ID", "GOOGLE_TRANSLATION_KEY",
    ):
        monkeypatch.delenv(key, raising=False)

    def set_env(**values):
        for key, value in values.items():
            monkeypatch.setenv(key.upper(), value)

    return set_env


def query(url: str, sql: str):
    engine = sa.create_engine(_sa_url(url))
    with engine.begin() as conn:
        result = conn.execute(sa.text(sql))
        rows = result.all() if result.returns_rows else []
    engine.dispose()
    return rows


@pytest.fixture
def ssm(monkeypatch):
    """A moto SSM in Mumbai; staging/production settings read from it."""
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        yield boto3.client("ssm", region_name="ap-south-1")


@pytest.fixture(params=["fake", "aws", "fake+staging-guard", "aws+staging-guard"])
def provider_harness(request, tmp_path, monkeypatch, app_env):
    """Each provider implementation in turn, for the contract suites, and each again behind
    staging's email allow-list guard (#94)."""
    from providers_harness import aws_harness, fake_harness, guarded

    wrap = guarded if request.param.endswith("+staging-guard") else (lambda harness: harness)
    if request.param.startswith("fake"):
        yield wrap(fake_harness(tmp_path))
    else:
        harness, mock = aws_harness(monkeypatch)
        try:
            yield wrap(harness)
        finally:
            mock.stop()


@pytest.fixture
def storage(provider_harness):
    return provider_harness.storage


@pytest.fixture
def email_sender(provider_harness):
    return provider_harness.email


# An obviously fake Google service account key: the right shape, no real key material. Staging and
# production need GOOGLE_PROJECT_ID and GOOGLE_TRANSLATION_KEY to start (Spec 4.2, #166).
FAKE_GOOGLE_KEY = json.dumps(
    {
        "type": "service_account",
        "project_id": "wedding-test",
        "client_email": "translator@wedding-test.iam.gserviceaccount.com",
        "private_key": "-----BEGIN PRIVATE KEY-----\nnot-a-key\n-----END PRIVATE KEY-----\n",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
)
GOOGLE_SETTINGS = {"google_project_id": "wedding-test", "google_translation_key": FAKE_GOOGLE_KEY}


@pytest.fixture(params=["fake", "google"])
def translator(request, tmp_path, app_env):
    """Each translator implementation in turn, for the translator contract suite (Spec 4.2).
    The fake is reached the way the app reaches it (the registry, inside a dev app)."""
    from translator_harness import build

    return build(request.param, tmp_path)
