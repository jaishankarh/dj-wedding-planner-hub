"""Settings: environment variables plus SSM parameters read once at cold start.

`APP_ENV` is one of `dev`, `staging`, `production`. In staging and production the
parameters under `SSM_PREFIX` (default `/wedding/<APP_ENV>/`) are read once, at
cold start, and fill any setting not already given as an environment variable.
A parameter's last path segment names the setting: `/wedding/staging/database-url`
becomes `DATABASE_URL`. Dev never calls SSM: sessions hold no AWS credentials.

Secrets are never baked into the image; they arrive here from SSM only.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

ENVIRONMENTS = ("dev", "staging", "production")


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    app_env: str
    release: str
    database_url: str | None
    migrator_database_url: str | None

    def __repr__(self) -> str:  # never print connection URLs (they hold passwords)
        return f"Settings(app_env={self.app_env!r}, release={self.release!r})"


def load_settings(environ: Mapping[str, str] | None = None, ssm_client=None) -> Settings:
    env = dict(os.environ if environ is None else environ)
    app_env = env.get("APP_ENV", "")
    if app_env not in ENVIRONMENTS:
        raise SettingsError(f"APP_ENV must be one of {', '.join(ENVIRONMENTS)}; got {app_env!r}")

    if app_env != "dev":
        prefix = env.get("SSM_PREFIX") or f"/wedding/{app_env}/"
        for key, value in _read_ssm(prefix, ssm_client).items():
            env.setdefault(key, value)

    database_url = env.get("DATABASE_URL") or None
    migrator_url = env.get("MIGRATOR_DATABASE_URL") or None
    if migrator_url is None and app_env == "dev":
        migrator_url = database_url
    return Settings(
        app_env=app_env,
        release=env.get("RELEASE") or "local",
        database_url=database_url,
        migrator_database_url=migrator_url,
    )


def _read_ssm(prefix: str, client=None) -> dict[str, str]:
    if client is None:
        import boto3

        client = boto3.client("ssm")
    if not prefix.endswith("/"):
        prefix += "/"
    values: dict[str, str] = {}
    for page in client.get_paginator("get_parameters_by_path").paginate(
        Path=prefix, Recursive=False, WithDecryption=True
    ):
        for param in page["Parameters"]:
            name = param["Name"].rsplit("/", 1)[-1]
            values[name.upper().replace("-", "_")] = param["Value"]
    return values
