"""Settings: environment variables plus SSM `/wedding/<env>/…` at cold start."""

import boto3
import pytest
from moto import mock_aws

from wedding_api.settings import SettingsError, load_settings


@pytest.fixture
def ssm(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        yield boto3.client("ssm", region_name="ap-south-1")


@pytest.mark.parametrize("value", ["", "prod", "Production", "test"])
def test_app_env_must_be_dev_staging_or_production(value):
    with pytest.raises(SettingsError):
        load_settings({"APP_ENV": value})


def test_staging_reads_its_ssm_path_at_cold_start(ssm):
    ssm.put_parameter(Name="/wedding/staging/database-url", Value="postgresql://app@db/s", Type="SecureString")
    ssm.put_parameter(Name="/wedding/staging/migrator-database-url", Value="postgresql://mig@db/s", Type="SecureString")
    ssm.put_parameter(Name="/wedding/production/database-url", Value="postgresql://app@db/p", Type="SecureString")

    settings = load_settings({"APP_ENV": "staging", "RELEASE": "abc1234"})

    assert settings.app_env == "staging"
    assert settings.release == "abc1234"
    assert settings.database_url == "postgresql://app@db/s"
    assert settings.migrator_database_url == "postgresql://mig@db/s"


def test_production_has_no_dev_fallback_for_the_migrator_url(ssm):
    ssm.put_parameter(Name="/wedding/production/database-url", Value="postgresql://app@db/p", Type="SecureString")

    settings = load_settings({"APP_ENV": "production"})

    assert settings.database_url == "postgresql://app@db/p"
    assert settings.migrator_database_url is None


def test_dev_never_reads_ssm(ssm):
    ssm.put_parameter(Name="/wedding/dev/database-url", Value="postgresql://from-ssm@db/d", Type="SecureString")

    settings = load_settings({"APP_ENV": "dev", "DATABASE_URL": "postgresql://local@db/d"})

    assert settings.database_url == "postgresql://local@db/d"
    assert settings.migrator_database_url == "postgresql://local@db/d"


def test_settings_never_show_connection_urls():
    settings = load_settings({"APP_ENV": "dev", "DATABASE_URL": "postgresql://u:secret@db/d"})
    assert "secret" not in repr(settings) and "secret" not in str(settings)
