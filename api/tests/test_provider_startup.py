"""The app's startup picks providers from configuration and refuses unsafe mixes."""

import pytest
from fastapi.testclient import TestClient

from wedding_api.app import create_app
from wedding_api.providers.registry import ProviderConfigError

from conftest import BILL_READER_SETTINGS, GOOGLE_SETTINGS, SCHEDULER_SETTINGS

AWS_SETTINGS = dict(
    private_bucket="wedding-private", public_bucket="wedding-public", email_from_domain="wedding.test",
    id_proofs_key_arn="arn:aws:kms:ap-south-1:111122223333:key/id-proofs",
    health_notes_key_arn="arn:aws:kms:ap-south-1:111122223333:key/health-notes",
    code_hash_key="k" * 32, docs_pass_key="d" * 32, link_hash_key="l" * 32, app_origin="https://staging.wedding.test", docs_origin="https://docs.staging.wedding.test",
    super_admin_email="owner@wedding.test", super_admin_name="Owner", email_allow_list="owner@wedding.test",
    **GOOGLE_SETTINGS,
    **SCHEDULER_SETTINGS,
    **BILL_READER_SETTINGS,
)


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("kind", ["storage", "email", "sealed_data", "translation", "scheduler", "place_search", "bill_reader"])
def test_startup_refuses_any_fake_provider_in_staging_or_production(app_env, ssm, environment, kind):
    app_env(app_env=environment, **AWS_SETTINGS, **{f"{kind}_provider": "fake"})

    with pytest.raises(ProviderConfigError, match=f"{kind}=fake"):
        create_app()


def test_startup_reads_a_fake_provider_from_ssm_and_refuses_it(app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/email-provider", Value="fake", Type="String")
    app_env(app_env="staging", **AWS_SETTINGS)

    with pytest.raises(ProviderConfigError, match="email=fake"):
        create_app()


@pytest.mark.parametrize("kind", ["storage", "email", "sealed_data", "scheduler"])
def test_startup_refuses_any_aws_provider_in_dev(app_env, tmp_path, kind):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path), **{f"{kind}_provider": "aws"})

    with pytest.raises(ProviderConfigError, match=f"{kind}=aws"):
        create_app()


def test_startup_refuses_an_unknown_provider_choice(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path), storage_provider="r2")

    with pytest.raises(ProviderConfigError, match="storage='r2'"):
        create_app()


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_start_with_aws_providers_by_default_and_have_no_dev_routes(
    app_env, ssm, environment
):
    app_env(app_env=environment, **AWS_SETTINGS)

    app = create_app()

    providers = app.state.providers
    assert (providers.storage.provider, providers.email.provider, providers.sealed_data.provider) == ("s3", "ses", "kms")
    assert providers.scheduler.provider == "eventbridge-scheduler"
    client = TestClient(app)
    for path in (
        "/api/dev/outbox",
        "/api/dev/outbox.json",
        "/api/dev/files/private/a.txt?expires=1&signature=x",
        "/api/dev/public/ceremony-assets/a/card.png",
    ):
        assert client.get(path).status_code == 404, path
    assert client.post("/api/dev/uploads/public", data={"key": "ceremony-assets/a/card.png"}).status_code == 404


def test_dev_starts_with_fakes_by_default_and_has_the_dev_routes(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path))

    app = create_app()

    providers = app.state.providers
    assert (providers.storage.provider, providers.email.provider, providers.sealed_data.provider) == ("fake",) * 3
    assert providers.scheduler.provider == "fake"
    assert TestClient(app).get("/api/dev/outbox").status_code == 200


@pytest.mark.parametrize(
    "missing",
    [
        "private_bucket", "public_bucket", "email_from_domain", "id_proofs_key_arn", "health_notes_key_arn",
        "schedule_group", "scheduler_role_arn", "warm_ping_target_arn",
    ],
)
def test_startup_refuses_aws_providers_missing_their_settings(app_env, ssm, missing):
    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if k != missing})

    with pytest.raises(ProviderConfigError, match=missing.upper()):
        create_app()


def test_startup_reads_the_key_arns_the_stack_writes_to_ssm(app_env, ssm):
    """The stack writes /wedding/<env>/id-proofs-key-arn and health-notes-key-arn (infra/modules/parameters)."""
    keys = {k: v for k, v in AWS_SETTINGS.items() if k.endswith("_key_arn")}
    for name, value in keys.items():
        ssm.put_parameter(Name=f"/wedding/production/{name.replace('_', '-')}", Value=value, Type="String")
    app_env(app_env="production", **{k: v for k, v in AWS_SETTINGS.items() if k not in keys})

    assert create_app().state.providers.sealed_data.provider == "kms"
# ---- The translator (Spec 4.2, #166) -------------------------------------------------------------


def test_startup_refuses_google_translation_in_dev(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path), translation_provider="google", **GOOGLE_SETTINGS)

    with pytest.raises(ProviderConfigError, match="translation=google is not allowed in dev"):
        create_app()


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("missing", ["google_project_id", "google_translation_key"])
def test_startup_refuses_google_translation_without_its_project_or_key(app_env, ssm, environment, missing):
    # GOOGLE_PROJECT_ID is always written by the stack (its placeholder until the setup is done),
    # so a missing one is a broken stack; a real project id without its key is a half-done setup.
    app_env(app_env=environment, **{k: v for k, v in AWS_SETTINGS.items() if k != missing})

    with pytest.raises(ProviderConfigError, match=f"translation=google needs {missing.upper()}") as failure:
        create_app()

    assert "not-a-key" not in str(failure.value)


def test_startup_refuses_a_key_that_is_not_a_service_account_key_without_echoing_it(app_env, ssm):
    app_env(app_env="staging", **{**AWS_SETTINGS, "google_translation_key": '{"type": "user", "secret": "hunter2-xyz"}'})

    with pytest.raises(ProviderConfigError, match="GOOGLE_TRANSLATION_KEY") as failure:
        create_app()

    assert "hunter2-xyz" not in str(failure.value)


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_translate_with_google_by_default(app_env, ssm, environment):
    app_env(app_env=environment, **AWS_SETTINGS)

    assert create_app().state.providers.translation.provider == "google"


def test_the_google_settings_come_from_ssm(app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/google-project-id", Value="wedding-test", Type="String")
    ssm.put_parameter(Name="/wedding/staging/google-translation-key", Value=GOOGLE_SETTINGS["google_translation_key"], Type="SecureString")
    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if not k.startswith("google_") or k == "google_maps_key"})

    assert create_app().state.providers.translation.provider == "google"


def test_before_the_google_setup_the_api_starts_and_every_translation_waits(app_env, ssm):
    from wedding_api.providers import ProviderError

    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if not k.startswith("google_") or k == "google_maps_key"}, google_project_id="unset")
    translator = create_app().state.providers.translation

    with pytest.raises(ProviderError, match="not set up yet"):
        translator.translate(["Attending"], "kn")


# ---- The Gmail account (Spec 4.5, #188) -----------------------------------------------------------

GMAIL_PARAMETER = "/wedding/staging/gmail/refresh-token"


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize(
    ("given", "missing"),
    [({"google_oauth_client_id": "id.apps.googleusercontent.com"}, "GOOGLE_OAUTH_CLIENT_SECRET"), ({"google_oauth_client_secret": "s3cret"}, "GOOGLE_OAUTH_CLIENT_ID")],
)
def test_startup_refuses_a_half_configured_gmail(app_env, ssm, environment, given, missing):
    app_env(app_env=environment, **AWS_SETTINGS, gmail_refresh_token_parameter=GMAIL_PARAMETER, **given)

    with pytest.raises(ProviderConfigError, match=f"Gmail is half configured: {missing} is missing") as refused:
        create_app()
    assert "s3cret" not in str(refused.value)


def test_startup_refuses_a_gmail_client_without_the_parameter_for_its_refresh_token(app_env, ssm):
    app_env(app_env="staging", **AWS_SETTINGS, google_oauth_client_id="id", google_oauth_client_secret="s3cret")

    with pytest.raises(ProviderConfigError, match="GMAIL_REFRESH_TOKEN_PARAMETER"):
        create_app()


def test_startup_without_any_gmail_setting_has_no_gmail_account(app_env, ssm):
    app_env(app_env="staging", **AWS_SETTINGS)

    app = create_app()

    assert app.state.providers.gmail_email is None and app.state.providers.gmail_oauth is None


def test_a_fully_configured_gmail_builds_the_adapter_behind_the_staging_guard(app_env, ssm):
    from wedding_api.providers.staging_guard import AllowListEmailSender

    app_env(app_env="staging", **AWS_SETTINGS, google_oauth_client_id="id", google_oauth_client_secret="s3cret", gmail_refresh_token_parameter=GMAIL_PARAMETER)

    providers = create_app().state.providers

    assert isinstance(providers.gmail_email, AllowListEmailSender)
    assert providers.gmail_oauth is not None and providers.gmail_tokens is not None


# ---- Place search (Spec 6.1, #301) ----------------------------------------------------------------


def test_startup_refuses_google_place_search_in_dev(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path), place_search_provider="google", **GOOGLE_SETTINGS)

    with pytest.raises(ProviderConfigError, match="place_search=google is not allowed in dev"):
        create_app()


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_startup_refuses_google_place_search_without_its_key(app_env, ssm, environment):
    # The stack always writes google-maps-key (a placeholder until the setup is done): a missing one is a broken stack.
    app_env(app_env=environment, **{k: v for k, v in AWS_SETTINGS.items() if k != "google_maps_key"})

    with pytest.raises(ProviderConfigError, match="place_search=google needs GOOGLE_MAPS_KEY"):
        create_app()


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_search_places_with_google_by_default(app_env, ssm, environment):
    app_env(app_env=environment, **AWS_SETTINGS)

    assert create_app().state.providers.place_search.provider == "google"


def test_dev_searches_places_with_the_fake(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path))

    assert create_app().state.providers.place_search.provider == "fake"


def test_the_maps_key_comes_from_ssm(app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/google-maps-key", Value="from-ssm", Type="SecureString")
    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if k != "google_maps_key"})

    assert create_app().state.providers.place_search.provider == "google"


def test_before_the_maps_key_is_set_the_api_starts_and_every_search_says_it_is_unavailable(app_env, ssm):
    from wedding_api.providers import PlaceSearchUnavailable

    app_env(app_env="staging", **{**AWS_SETTINGS, "google_maps_key": "unset"})
    search = create_app().state.providers.place_search

    with pytest.raises(PlaceSearchUnavailable) as failure:
        search.suggest("chennai", "session-token-0001")
    assert failure.value.code == "not_set_up" and failure.value.error == "place_search_unavailable"


# ---- The Bill Reader (Spec 7.2, #256; ADR-025) ----------------------------------------------------


def test_startup_refuses_bedrock_bill_reading_in_dev(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path), bill_reader_provider="bedrock",
            bill_reader_profile_id="in.anthropic.claude-test-v1:0")

    with pytest.raises(ProviderConfigError, match="bill_reader=bedrock is not allowed in dev"):
        create_app()


def test_dev_reads_bills_with_the_fake(app_env, tmp_path):
    app_env(app_env="dev", fake_provider_dir=str(tmp_path))

    assert create_app().state.providers.bill_reader.provider == "fake"


@pytest.mark.parametrize("environment", ["staging", "production"])
def test_staging_and_production_read_bills_on_bedrock_india_by_default(app_env, ssm, environment):
    app_env(app_env=environment, **AWS_SETTINGS)

    reader = create_app().state.providers.bill_reader

    assert reader.provider == "bedrock"
    assert reader.inner.profile_id == "in.anthropic.claude-test-v1:0"
    assert reader.inner.client.meta.region_name == "ap-south-1"


@pytest.mark.parametrize(
    "profile",
    ["apac.anthropic.claude-test-v1:0", "global.anthropic.claude-test-v1:0", "us.anthropic.claude-test-v1:0",
     "anthropic.claude-test-v1:0"],
)
def test_startup_refuses_a_profile_that_is_not_the_india_one(app_env, ssm, profile):
    app_env(app_env="production", **{**AWS_SETTINGS, "bill_reader_profile_id": profile})

    with pytest.raises(ProviderConfigError, match="India"):
        create_app()


def test_startup_refuses_bedrock_without_a_profile(app_env, ssm):
    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if k != "bill_reader_profile_id"})

    with pytest.raises(ProviderConfigError, match="BILL_READER_PROFILE_ID"):
        create_app()


def test_the_profile_comes_from_ssm(app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/bill-reader-profile-id", Value="in.anthropic.claude-test-v1:0", Type="String")
    app_env(app_env="staging", **{k: v for k, v in AWS_SETTINGS.items() if k != "bill_reader_profile_id"})

    assert create_app().state.providers.bill_reader.inner.profile_id == "in.anthropic.claude-test-v1:0"


def test_before_model_access_is_enabled_every_bill_waits_for_entry_by_hand(app_env, ssm):
    """The stack writes the placeholder `unset` until the human step (#258) is done."""
    from wedding_api.providers import BillReaderUnavailable
    from wedding_api.seed_bills import SEED_BILLS

    app_env(app_env="staging", **{**AWS_SETTINGS, "bill_reader_profile_id": "unset"})
    reader = create_app().state.providers.bill_reader

    with pytest.raises(BillReaderUnavailable) as raised:
        reader.read([SEED_BILLS["hotel-folio.pdf"]])
    assert raised.value.kind == "not_set_up"
