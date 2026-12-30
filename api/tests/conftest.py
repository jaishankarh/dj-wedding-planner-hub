"""Shared fixtures. Tests run against a real PostgreSQL 16 given by URL.

    TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:54316/postgres uv run pytest

`scripts/dev/test-all.sh` starts the local cluster and sets it for you. Each test
that asks for `empty_db` gets its own freshly created database, dropped after, with the
two database roles set up in it (`api/sql/database-roles.sql`, #157). `empty_db` is the
admin's URL (for checks from outside); give the app its two role URLs with
`app_env(app_env="dev", **roles_env(empty_db))`, so the API runs as `wedding_app` and
migrations and seed as `wedding_migrator`, as in every Environment.
"""

import json
import os
import shutil
import tempfile
import re
import time
import pathlib
import uuid

import boto3
import pytest
import sqlalchemy as sa
from moto import mock_aws

import fast_routes
from wedding_api import email_queue, logs
from wedding_api.seed_data import KNOWN_SEED_GUEST, KNOWN_SEED_STAFF, SEED_HELP_NUMBER, staff_roster
from wedding_api.db import script_directory

fast_routes.install()  # each test builds its own app; don't analyse every route again each time

HEAD = script_directory().get_current_head()  # the newest migration; tests compare against it, never a literal

ADMIN_URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@127.0.0.1:54316/postgres")
ROLES_SQL = pathlib.Path(__file__).resolve().parents[1] / "sql" / "database-roles.sql"


def _sa_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _admin(sql: str) -> None:
    engine = sa.create_engine(_sa_url(ADMIN_URL), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(sa.text(sql))
    engine.dispose()


# --- No seed person in any log line (ADR-021, ticket #148) -------------------------------


def _seed_details() -> list[str]:
    """The Known Seed Guest's and every seed staff person's name, email, phone and address."""
    guest = KNOWN_SEED_GUEST
    digits = re.sub(r"\D", "", guest["phone"])
    details = [guest["name"], guest["email"], guest["phone"], "+" + digits, digits[-10:], guest["address"], guest["address"].split(",")[0]]
    details += [KNOWN_SEED_STAFF["name"], KNOWN_SEED_STAFF["email"]]
    details += [SEED_HELP_NUMBER["name"], SEED_HELP_NUMBER["phone"], SEED_HELP_NUMBER["phone"][3:]]  # #273
    for person in staff_roster():
        details += [person["name"], person["email"]]
    return sorted({d.lower() for d in details})


SEED_DETAILS = _seed_details()
SUITE_LOG = {"lines": 0, "leaks": []}


def seed_details_in(text: str) -> list[str]:
    """Which seed person's details appear in this written line (case-insensitive)."""
    lowered = text.lower()
    return [detail for detail in SEED_DETAILS if detail in lowered]


@pytest.fixture(scope="session", autouse=True)
def no_seed_person_in_any_log_line():
    """Watches every line the logging module writes during the whole test run; at the end,
    fails the run if any held a seed person's name, email, phone or address."""
    logs.configure(component="api", environment="dev", release="test")

    def check(line: dict) -> None:
        SUITE_LOG["lines"] += 1
        found = seed_details_in(json.dumps(line))
        if found:
            SUITE_LOG["leaks"].append((line.get("event"), line.get("logger"), found))

    with logs.watch(check):
        yield
    assert not SUITE_LOG["leaks"], f"seed person details in log lines (event, logger, details): {SUITE_LOG['leaks'][:20]}"


@pytest.fixture(scope="session", autouse=True)
def no_waiting_between_test_emails():
    """The Email Queue waits 0.1 s after each email to keep to SES's rate. Tests send to a fake, so by
    default they don't wait; a test of the pace itself passes its own `pause`."""
    defaults = email_queue.run_once.__kwdefaults__
    waiting, defaults["pause"] = defaults["pause"], lambda _seconds: None
    assert waiting is time.sleep  # what every real run does
    yield
    defaults["pause"] = waiting


def role_url(url: str, role: str) -> str:
    """The same database as `url`, connected as `role` (dev and CI trust local connections)."""
    scheme, rest = url.split("://", 1)
    return f"{scheme}://{role}@{rest.split('@', 1)[-1]}"


def roles_env(url: str) -> dict:
    """Settings for the app on this database: the API as the app role, ops as the migrator."""
    return {"database_url": role_url(url, "wedding_app"), "migrator_database_url": role_url(url, "wedding_migrator")}


def apply_roles(url: str) -> None:
    """Run the roles script in this database as the admin (idempotent)."""
    engine = sa.create_engine(_sa_url(url), isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.exec_driver_sql(ROLES_SQL.read_text())
    engine.dispose()


@pytest.fixture
def empty_db():
    """Admin URL of a new, empty database with the two roles set up in it."""
    name = f"t_{uuid.uuid4().hex[:10]}"
    _admin(f'CREATE DATABASE "{name}"')
    apply_roles(f"{ADMIN_URL.rsplit('/', 1)[0]}/{name}")
    yield f"{ADMIN_URL.rsplit('/', 1)[0]}/{name}"
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture
def app_env(monkeypatch):
    """Set the environment the app reads its settings from; returns a setter."""
    for key in (
        "APP_ENV", "RELEASE", "DATABASE_URL", "MIGRATOR_DATABASE_URL", "SSM_PREFIX",
        "STORAGE_PROVIDER", "EMAIL_PROVIDER", "SEALED_DATA_PROVIDER", "ID_PROOFS_KEY_ARN", "HEALTH_NOTES_KEY_ARN",
        "PRIVATE_BUCKET", "PUBLIC_BUCKET", "EMAIL_FROM", "FAKE_PROVIDER_DIR",
        "CODE_HASH_KEY", "CLIENT_ERRORS_PER_MINUTE", "HELP_NUMBER_READS_PER_MINUTE", "DOCS_PASS_KEY", "LINK_HASH_KEY", "APP_ORIGIN", "DOCS_ORIGIN", "DOCS_COOKIE_DOMAIN", "SUPER_ADMIN_EMAIL", "SUPER_ADMIN_NAME",
        "FAMILY_MAILBOX", "EMAIL_ALLOW_LIST", "SEED_SIZE",
        "TRANSLATION_PROVIDER", "GOOGLE_PROJECT_ID", "GOOGLE_TRANSLATION_KEY", "PLACE_SEARCH_PROVIDER", "GOOGLE_MAPS_KEY",
        "SCHEDULER_PROVIDER", "SCHEDULE_GROUP", "SCHEDULER_ROLE_ARN", "WARM_PING_TARGET_ARN",
        "BILL_READER_PROVIDER", "BILL_READER_PROFILE_ID", "REPLY_TO_DOMAIN", "INBOUND_MAIL_BUCKET",
        "HEADCOUNT_ESTIMATOR_PROVIDER", "HEADCOUNT_MODEL_ID", "HEADCOUNT_PROFILE_ID", "HEADCOUNT_FALLBACK_PROFILE_ID",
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
GOOGLE_SETTINGS = {"google_project_id": "wedding-test", "google_translation_key": FAKE_GOOGLE_KEY, "google_maps_key": "test-maps-key"}
# The warm-ping schedules' settings: staging and production need all three to start (Spec 4.5, #185).
SCHEDULER_SETTINGS = {
    "schedule_group": "wedding-test-schedules",
    "scheduler_role_arn": "arn:aws:iam::111122223333:role/wedding-test-scheduler",
    "warm_ping_target_arn": "arn:aws:lambda:ap-south-1:111122223333:function:wedding-test-api",
}
# Bedrock's India inference profile (Spec 7.2, #256): staging and production need it (or `unset`) to start.
BILL_READER_SETTINGS = {"bill_reader_profile_id": "in.anthropic.claude-test-v1:0"}


@pytest.fixture(params=["fake", "google"])
def translator(request, tmp_path, app_env):
    """Each translator implementation in turn, for the translator contract suite (Spec 4.2).
    The fake is reached the way the app reaches it (the registry, inside a dev app)."""
    from translator_harness import build

    return build(request.param, tmp_path)


def _ops():
    from wedding_api import ops

    return ops


# template database name -> the folder the seed wrote its fake provider files into
TEMPLATE_FAKES: dict[str, str] = {}


@pytest.fixture(scope="session")
def seeded_template():
    """One database, migrated and seeded once per test run (once per xdist worker). Every
    `dev_db` is a copy of it, which takes milliseconds, instead of running every migration
    and the seed again for each test. Nothing may connect to it or change it."""
    name = f"tmpl_{uuid.uuid4().hex[:10]}"
    base = ADMIN_URL.rsplit("/", 1)[0]
    _admin(f'CREATE DATABASE "{name}"')
    url = f"{base}/{name}"
    apply_roles(url)
    saved = dict(os.environ)
    try:
        for key in list(os.environ):
            if key in ("DATABASE_URL", "MIGRATOR_DATABASE_URL", "FAKE_PROVIDER_DIR"):
                del os.environ[key]
        os.environ.update(APP_ENV="dev", DATABASE_URL=roles_env(url)["database_url"], MIGRATOR_DATABASE_URL=roles_env(url)["migrator_database_url"])
        # The seed also writes files (sealed Health Note keys, the sample Ceremony Assets) into the
        # fake providers' folder; keep it so every `dev_db` can start from a copy of it.
        fakes = tempfile.mkdtemp(prefix="seed-fakes-")
        TEMPLATE_FAKES[name] = fakes
        os.environ["FAKE_PROVIDER_DIR"] = fakes
        assert _ops().main(["migrate"]) == 0
        assert _ops().main(["seed"]) == 0
    finally:
        os.environ.clear()
        os.environ.update(saved)
    yield name
    _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    shutil.rmtree(TEMPLATE_FAKES.pop(name, ""), ignore_errors=True)


@pytest.fixture(params=["fake", "google"])
def place_search(request, tmp_path, app_env):
    """Each place search implementation in turn, for the place search contract suite (Spec 6.1, #301).
    The fake is reached the way the app reaches it (the registry, inside a dev app)."""
    from place_search_harness import build

    return build(request.param, tmp_path)


@pytest.fixture(params=["fake", "bedrock"])
def bill_reader(request, tmp_path, monkeypatch, app_env):
    """Each Bill Reader in turn, for the Bill Reader contract suite (Spec 7.2, #256): the fake
    through the registry, and the Bedrock adapter on a boto3 client answered by `ModelStandIn`."""
    from bill_reader_harness import build

    return build(request.param, tmp_path, monkeypatch)
