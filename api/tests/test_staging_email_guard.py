"""Staging can't email a real person (Spec 0.4, #94, ADR-020).

The guard wraps the email provider when APP_ENV is staging: only mailboxes on the
allow-list (case-insensitive, `+tag` removed) get mail, and subjects start [TEST].
"""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from wedding_api import logs
from wedding_api.auth import auth_router, utcnow
from wedding_api.one_time_codes import OneTimeCodes
from wedding_api.providers import ProviderError
from wedding_api.providers.fake import FakeEmailSender
from wedding_api.providers.registry import ProviderConfigError, build_providers
from wedding_api.providers.staging_guard import AllowListEmailSender, RecipientRefused, mailbox_of
from wedding_api.sending_account import SendingAccount

from wedding_api.settings import load_settings
from wedding_api.staff_sessions import Sessions

from conftest import BILL_READER_SETTINGS, GOOGLE_SETTINGS, SCHEDULER_SETTINGS, role_url, roles_env

FAMILY = "family@example.org"


@pytest.fixture(params=["wedding_domain", "gmail"])
def inner(request, tmp_path):
    """Both Sending Accounts' senders: the guard wraps whichever is chosen (Spec 4.5, #183)."""
    if request.param == "gmail":
        return FakeEmailSender(tmp_path, provider="fake-gmail", from_address="wedding@gmail.test")
    return FakeEmailSender(tmp_path, from_domain="wedding.test")


def test_mailbox_drops_the_tag_and_ignores_case():
    assert mailbox_of("Family+Meera@Example.ORG") == "family@example.org"
    assert mailbox_of("family@example.org") == "family@example.org"


def test_a_plus_tag_of_a_listed_mailbox_is_sent_and_the_subject_starts_with_test(inner):
    guard = AllowListEmailSender(inner, [FAMILY])

    guard.send("codes", "Family+admin-1@EXAMPLE.org", "Your sign-in code", "123456")

    [message] = inner.messages()
    assert message["to"] == ["Family+admin-1@EXAMPLE.org"]
    assert message["subject"] == "[TEST] Your sign-in code"


def test_the_allow_list_entries_compare_case_insensitively(inner):
    AllowListEmailSender(inner, ["FAMILY@example.org"]).send("codes", FAMILY, "Hi", "x")

    assert len(inner.messages()) == 1


@pytest.mark.parametrize(
    "recipient", ["someone.else@example.org", "family@other.org", "familyx@example.org", "family@example.org.evil.io"]
)
def test_anyone_else_is_refused_and_nothing_is_sent(inner, recipient):
    guard = AllowListEmailSender(inner, [FAMILY])

    with pytest.raises(RecipientRefused):
        guard.send("codes", recipient, "Hi", "x")

    assert inner.messages() == []


def test_a_refusal_is_a_provider_error(inner):
    assert issubclass(RecipientRefused, ProviderError)


@pytest.mark.parametrize("recipient", ["a@b@example.org", "family+x+y@example.org@evil.io", "@example.org", "family"])
def test_malformed_recipients_are_refused(inner, recipient):
    with pytest.raises(RecipientRefused):
        AllowListEmailSender(inner, [FAMILY]).send("codes", recipient, "Hi", "x")
    assert inner.messages() == []


def test_an_empty_allow_list_refuses_everyone(inner):
    with pytest.raises(RecipientRefused):
        AllowListEmailSender(inner, []).send("codes", FAMILY, "Hi", "x")


def test_the_refusal_is_logged_without_the_address(inner):
    with logs.capture() as lines, pytest.raises(RecipientRefused) as raised:
        AllowListEmailSender(inner, [FAMILY]).send("codes", "stranger.person@realdomain.com", "Hi", "x")

    assert [(line["event"], line["level"], line["stream"]) for line in lines] == [("staging email refused", "warning", "codes")]
    for text in (json.dumps(lines), str(raised.value)):
        assert "stranger" not in text and "realdomain" not in text


def test_the_wrapper_reports_the_inner_provider(inner):
    assert AllowListEmailSender(inner, [FAMILY]).provider == inner.provider


# --- The registry decides who is wrapped ---------------------------------------------


def settings_for(environment, tmp_path, **extra):
    env = {"APP_ENV": environment, "FAKE_PROVIDER_DIR": str(tmp_path), "EMAIL_FROM_DOMAIN": "wedding.test"}
    if environment != "dev":
        env.update(PRIVATE_BUCKET="p", PUBLIC_BUCKET="q", ID_PROOFS_KEY_ARN="arn:id", HEALTH_NOTES_KEY_ARN="arn:hn")
        env.update({name.upper(): value for name, value in {**GOOGLE_SETTINGS, **SCHEDULER_SETTINGS, **BILL_READER_SETTINGS}.items()})
    env.update(extra)
    return load_settings(env, ssm_client=_NoSsm())


class _NoSsm:
    def get_paginator(self, name):
        return self

    def paginate(self, **kwargs):
        return [{"Parameters": []}]


def test_staging_builds_the_wrapper_with_the_settings_allow_list(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    settings = settings_for("staging", tmp_path, EMAIL_ALLOW_LIST=f"{FAMILY},other@example.org")

    email = build_providers(settings).email

    assert isinstance(email, AllowListEmailSender)
    assert email.provider == "ses"
    assert email.allow_list == frozenset({FAMILY, "other@example.org"})


def test_production_builds_no_wrapper(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    settings = settings_for("production", tmp_path, EMAIL_ALLOW_LIST=FAMILY)

    assert not isinstance(build_providers(settings).email, AllowListEmailSender)


def test_dev_uses_the_plain_fake_sender(tmp_path):
    email = build_providers(settings_for("dev", tmp_path, EMAIL_ALLOW_LIST=FAMILY)).email

    assert isinstance(email, FakeEmailSender)


def test_staging_refuses_to_start_without_an_allow_list(tmp_path, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")

    with pytest.raises(ProviderConfigError, match="EMAIL_ALLOW_LIST"):
        build_providers(settings_for("staging", tmp_path))


# --- A refused code request looks like an unknown address ---------------------------


def test_a_refused_code_request_answers_exactly_like_an_unknown_address(empty_db, app_env, tmp_path):
    from wedding_api import ops
    from wedding_api.db import create_engine
    from wedding_api.seed_data import KNOWN_SEED_STAFF

    app_env(app_env="dev", **roles_env(empty_db), fake_provider_dir=str(tmp_path / "fakes"))
    assert ops.main(["migrate"]) == 0 and ops.main(["seed"]) == 0
    engine = create_engine(role_url(empty_db, "wedding_app"))
    fake = FakeEmailSender(tmp_path / "outbox")
    guard = AllowListEmailSender(fake, [FAMILY])  # the seed Super Admin is not on the list
    api = FastAPI()
    sending = SendingAccount(engine, {"wedding_domain": guard, "gmail": None})
    api.include_router(auth_router(engine, OneTimeCodes(engine, "k" * 32, utcnow), Sessions(engine, utcnow), sending))
    client = TestClient(api, base_url="https://testserver")
    with logs.capture() as lines:
        refused = client.post("/api/auth/code", json={"email": KNOWN_SEED_STAFF["email"]})
        unknown = client.post("/api/auth/code", json={"email": "nobody@seed.invalid"})

    assert (refused.status_code, refused.content) == (unknown.status_code, unknown.content)
    assert fake.messages() == []
    assert {"staging email refused", "sign-in code not sent"} <= {line["event"] for line in lines}
    assert KNOWN_SEED_STAFF["email"] not in json.dumps(lines)
    assert "seed.invalid" not in json.dumps(lines)


def test_staging_wraps_the_gmail_sender_too_when_there_is_one(tmp_path):
    from wedding_api.providers.registry import _guarded_email

    settings = settings_for("staging", tmp_path, EMAIL_ALLOW_LIST=FAMILY)
    gmail = FakeEmailSender(tmp_path, provider="fake-gmail", from_address="wedding@gmail.test")

    guarded = _guarded_email(settings, gmail)

    assert isinstance(guarded, AllowListEmailSender) and guarded.provider == "fake-gmail"
    with pytest.raises(RecipientRefused):
        guarded.send("invites", "stranger@realdomain.com", "Hi", "x")
    assert gmail.messages() == []
