"""Shared fixtures. Tests run against a real PostgreSQL 16 given by URL.

    TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54316/postgres uv run pytest

`scripts/dev/test-all.sh` starts the local cluster and sets it for you. Each test
that asks for `empty_db` gets its own freshly created database, dropped after.
"""

import os
import uuid

import boto3
import pytest
import sqlalchemy as sa
from moto import mock_aws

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
        "STORAGE_PROVIDER", "EMAIL_PROVIDER", "SEALED_DATA_PROVIDER", "ID_PROOFS_KEY_ARN", "HEALTH_NOTES_KEY_ARN",
        "PRIVATE_BUCKET", "PUBLIC_BUCKET", "EMAIL_FROM", "FAKE_PROVIDER_DIR",
        "CODE_HASH_KEY", "DOCS_PASS_KEY", "APP_ORIGIN", "DOCS_ORIGIN", "DOCS_COOKIE_DOMAIN", "SUPER_ADMIN_EMAIL", "SUPER_ADMIN_NAME",
        "FAMILY_MAILBOX", "EMAIL_ALLOW_LIST", "SEED_SIZE",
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


@pytest.fixture(params=["fake", "aws"])
def sealed_data(request, tmp_path, monkeypatch, app_env):
    """The sealed data provider from the fake and from KMS under moto (#158)."""
    from providers_harness import aws_harness, fake_harness

    if request.param == "fake":
        yield fake_harness(tmp_path).sealed_data
    else:
        harness, mock = aws_harness(monkeypatch)
        try:
            yield harness.sealed_data
        finally:
            mock.stop()
