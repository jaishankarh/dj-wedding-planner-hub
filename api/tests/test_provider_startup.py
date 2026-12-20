"""The app's startup picks providers from configuration and refuses unsafe mixes."""

import pytest
from fastapi.testclient import TestClient

from wedding_api.app import create_app
from wedding_api.providers.registry import ProviderConfigError

AWS_SETTINGS = dict(
    private_bucket="wedding-private", public_bucket="wedding-public", email_from_domain="wedding.test",
    id_proofs_key_arn="arn:aws:kms:ap-south-1:111122223333:key/id-proofs",
    health_notes_key_arn="arn:aws:kms:ap-south-1:111122223333:key/health-notes",
    code_hash_key="k" * 32, docs_pass_key="d" * 32, link_hash_key="l" * 32, app_origin="https://staging.wedding.test", docs_origin="https://docs.staging.wedding.test",
    super_admin_email="owner@wedding.test", super_admin_name="Owner", email_allow_list="owner@wedding.test",
)


@pytest.mark.parametrize("environment", ["staging", "production"])
@pytest.mark.parametrize("kind", ["storage", "email", "sealed_data"])
def test_startup_refuses_any_fake_provider_in_staging_or_production(app_env, ssm, environment, kind):
    app_env(app_env=environment, **AWS_SETTINGS, **{f"{kind}_provider": "fake"})

    with pytest.raises(ProviderConfigError, match=f"{kind}=fake"):
        create_app()


def test_startup_reads_a_fake_provider_from_ssm_and_refuses_it(app_env, ssm):
    ssm.put_parameter(Name="/wedding/staging/email-provider", Value="fake", Type="String")
    app_env(app_env="staging", **AWS_SETTINGS)

    with pytest.raises(ProviderConfigError, match="email=fake"):
        create_app()


@pytest.mark.parametrize("kind", ["storage", "email", "sealed_data"])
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
    assert TestClient(app).get("/api/dev/outbox").status_code == 200


@pytest.mark.parametrize(
    "missing", ["private_bucket", "public_bucket", "email_from_domain", "id_proofs_key_arn", "health_notes_key_arn"]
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
