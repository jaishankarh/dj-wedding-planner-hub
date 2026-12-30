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
from dataclasses import dataclass, field

ENVIRONMENTS = ("dev", "staging", "production")
SEED_SIZES = ("standard", "large")
PROVIDER_KINDS = ("storage", "email", "sealed_data", "translation", "inbound", "scheduler", "place_search", "bill_reader", "headcount_estimator")  # see providers/registry.py
# Each kind's choice outside dev when none is given (dev always defaults to "fake").
PROVIDER_DEFAULTS = {
    "storage": "aws", "email": "aws", "sealed_data": "aws", "translation": "google", "inbound": "aws", "scheduler": "aws",
    "place_search": "google", "bill_reader": "bedrock", "headcount_estimator": "bedrock",
}
DEFAULT_FAKE_PROVIDER_DIR = "/tmp/wedding-fakes"
DEV_CODE_HASH_KEY = "dev-only-code-hash-key-not-a-secret"
DEV_DOCS_PASS_KEY = "dev-only-docs-pass-key-not-a-secret"
DEV_LINK_HASH_KEY = "dev-only-link-hash-key-not-a-secret"
DEV_DOCS_ORIGIN = "http://127.0.0.1:8002"  # scripts/dev/docs.sh preview
MIN_KEY_LENGTH = 32  # code hashing, link hashing and Docs Pass signing keys, in staging and production


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    app_env: str
    release: str
    database_url: str | None
    migrator_database_url: str | None
    providers: dict[str, str] = field(default_factory=dict)  # kind -> "fake" | "aws" | "google"
    private_bucket: str | None = None
    public_bucket: str | None = None
    email_from_domain: str | None = None  # mail goes from <stream>@<domain>
    # The stack's SES configuration set (Spec 4.5, #192): every SES send names it, so its delivery
    # events are published. Written to SSM by the stack; None sends without one (no status).
    ses_configuration_set: str | None = None
    # SES list management for Bulk Invitations (ADR-029): the account's one contact list and this
    # environment's topic, written to SSM by the bootstrap. Both or neither.
    ses_contact_list: str | None = None
    ses_contact_topic: str | None = None
    # Receiving on the Wedding domain (Spec 5.3, #289), written to SSM by the stack: the domain whose
    # mail SES receives (production the Wedding domain, staging staging.<domain>), named in Reply-To;
    # and, on the ops path only, the bucket SES stores raw messages in.
    reply_to_domain: str | None = None
    inbound_mail_bucket: str | None = None
    # The ID Proofs and Health Notes KMS keys (Spec 0.2, #158), written to SSM by the stack.
    id_proofs_key_arn: str | None = None
    health_notes_key_arn: str | None = None
    fake_provider_dir: str = DEFAULT_FAKE_PROVIDER_DIR
    # Staff sign-in. The key hashes One-Time Codes; dev gets an obviously fake one.
    # `check_sign_in_secrets` refuses to start staging and production without them.
    code_hash_key: str | None = None
    docs_pass_key: str | None = None  # signs Docs Passes; dev gets an obviously fake one
    # Hashes Magic Link tokens (Spec 0.2, #155); its own key, never the code hash key.
    link_hash_key: str | None = None
    super_admin_email: str | None = None  # the Super Admin account, created by `wedding-ops ensure-super-admin`
    super_admin_name: str | None = None
    app_origin: str | None = None  # the app's own origin, e.g. https://staging.example.org; default: the Host header
    code_requests_per_address: int = 5
    code_requests_per_client: int = 30
    client_errors_per_minute: int = 30  # reports to /api/client-errors per client address (#149)
    help_number_reads_per_minute: int = 30  # reads of the public /api/help-number per client address (#273)
    # The Docs Pass (ADR-028). Key: signs the pass; the edge also holds the previous key during
    # rotation. Origin: the docs host, the only place a pass may send a reader.
    docs_origin: str | None = None
    docs_cookie_domain: str | None = None  # the wedding domain, so the pass reaches the docs host; unset in dev
    # Seed wedding (Spec 0.4, #92). The family mailbox (staging only, from SSM) is the one
    # real inbox every staging seed email is a `+tag` of; the allow-list names the mailboxes
    # staging may mail (comma-separated). Size: "standard" (~50 Households) or "large".
    family_mailbox: str | None = None
    email_allow_list: tuple[str, ...] = ()
    seed_size: str = "standard"
    # Google Cloud Translation (Spec 4.2, #166), staging and production only, from SSM: the
    # project id and the service account's JSON key (`/wedding/<env>/google-translation-key`).
    google_project_id: str | None = None
    google_translation_key: str | None = None
    # The Hot Periods' warm-ping schedules (Spec 4.5, #185), written to SSM by the stack: the
    # schedule group, the scheduler role (passed to each schedule) and the API function's ARN.
    schedule_group: str | None = None
    scheduler_role_arn: str | None = None
    warm_ping_target_arn: str | None = None
    # The Gmail account's OAuth client (Spec 4.5, #188), staging and production only, from SSM, set by hand once
    # (and again under ops/ for the queue worker). Both or neither. The refresh token's parameter is named by the stack.
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: str | None = None
    gmail_refresh_token_parameter: str | None = None
    # Google place search (Spec 6.1, #301): the Maps Platform API key (`/wedding/<env>/google-maps-key`,
    # the stack writes the placeholder `unset` until the setup is done).
    google_maps_key: str | None = None
    # Bill Reading (Spec 7.2, #256): Bedrock's India inference profile id (`in.anthropic.…`), from
    # SSM; the stack writes the placeholder `unset` until model access is enabled (#258).
    bill_reader_profile_id: str | None = None
    # The Headcount estimator (Spec 6c.1, #310), from SSM, each `unset` until a person fills it in
    # (#312): the Claude model's id, its India inference profile id (`in.<model id>`) and, only to allow
    # a fallback outside India, a global profile id (`global.anthropic.…`).
    headcount_model_id: str | None = None
    headcount_profile_id: str | None = None
    headcount_fallback_profile_id: str | None = None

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
        # The ops function reads only its own path, except this one parameter of the API's, named by the
        # stack: the Email Queue worker puts Household Links in Bulk emails, and they must be hashed with
        # the very key the API checks them with (one copy, so the two can't differ).
        if env.get("LINK_HASH_KEY_PARAMETER") and not env.get("LINK_HASH_KEY"):
            value = _read_parameter(env["LINK_HASH_KEY_PARAMETER"], ssm_client)
            if value:
                env["LINK_HASH_KEY"] = value

    database_url = env.get("DATABASE_URL") or None
    migrator_url = env.get("MIGRATOR_DATABASE_URL") or None
    if migrator_url is None and app_env == "dev":
        migrator_url = database_url
    seed_size = (env.get("SEED_SIZE") or "standard").strip().lower()
    if seed_size not in SEED_SIZES:
        raise SettingsError(f"SEED_SIZE must be one of {', '.join(SEED_SIZES)}")
    return Settings(
        app_env=app_env,
        release=env.get("RELEASE") or "local",
        database_url=database_url,
        migrator_database_url=migrator_url,
        providers={
            kind: env.get(f"{kind.upper()}_PROVIDER") or ("fake" if app_env == "dev" else PROVIDER_DEFAULTS[kind])
            for kind in PROVIDER_KINDS
        },
        private_bucket=env.get("PRIVATE_BUCKET") or None,
        public_bucket=env.get("PUBLIC_BUCKET") or None,
        email_from_domain=env.get("EMAIL_FROM_DOMAIN") or None,
        ses_configuration_set=env.get("SES_CONFIGURATION_SET") or None,
        ses_contact_list=env.get("SES_CONTACT_LIST") or None,
        ses_contact_topic=env.get("SES_CONTACT_TOPIC") or None,
        reply_to_domain=env.get("REPLY_TO_DOMAIN") or None,
        inbound_mail_bucket=env.get("INBOUND_MAIL_BUCKET") or None,
        id_proofs_key_arn=env.get("ID_PROOFS_KEY_ARN") or None,
        health_notes_key_arn=env.get("HEALTH_NOTES_KEY_ARN") or None,
        fake_provider_dir=env.get("FAKE_PROVIDER_DIR") or DEFAULT_FAKE_PROVIDER_DIR,
        code_hash_key=env.get("CODE_HASH_KEY") or (DEV_CODE_HASH_KEY if app_env == "dev" else None),
        docs_pass_key=env.get("DOCS_PASS_KEY") or (DEV_DOCS_PASS_KEY if app_env == "dev" else None),
        link_hash_key=env.get("LINK_HASH_KEY") or (DEV_LINK_HASH_KEY if app_env == "dev" else None),
        super_admin_email=env.get("SUPER_ADMIN_EMAIL") or (_dev_super_admin("email") if app_env == "dev" else None),
        super_admin_name=env.get("SUPER_ADMIN_NAME") or (_dev_super_admin("name") if app_env == "dev" else None),
        app_origin=(env.get("APP_ORIGIN") or "").rstrip("/") or None,
        code_requests_per_address=int(env.get("CODE_REQUESTS_PER_ADDRESS") or 5),
        code_requests_per_client=int(env.get("CODE_REQUESTS_PER_CLIENT") or 30),
        client_errors_per_minute=int(env.get("CLIENT_ERRORS_PER_MINUTE") or 30),
        help_number_reads_per_minute=int(env.get("HELP_NUMBER_READS_PER_MINUTE") or 30),
        docs_origin=(env.get("DOCS_ORIGIN") or (DEV_DOCS_ORIGIN if app_env == "dev" else "")).rstrip("/") or None,
        docs_cookie_domain=env.get("DOCS_COOKIE_DOMAIN") or None,
        family_mailbox=(env.get("FAMILY_MAILBOX") or "").strip() or None,
        email_allow_list=tuple(a.strip() for a in (env.get("EMAIL_ALLOW_LIST") or "").split(",") if a.strip()),
        seed_size=seed_size,
        google_project_id=(env.get("GOOGLE_PROJECT_ID") or "").strip() or None,
        google_translation_key=env.get("GOOGLE_TRANSLATION_KEY") or None,
        schedule_group=env.get("SCHEDULE_GROUP") or None,
        scheduler_role_arn=env.get("SCHEDULER_ROLE_ARN") or None,
        warm_ping_target_arn=env.get("WARM_PING_TARGET_ARN") or None,
        google_oauth_client_id=(env.get("GOOGLE_OAUTH_CLIENT_ID") or "").strip() or None,
        google_oauth_client_secret=(env.get("GOOGLE_OAUTH_CLIENT_SECRET") or "").strip() or None,
        gmail_refresh_token_parameter=env.get("GMAIL_REFRESH_TOKEN_PARAMETER") or None,
        google_maps_key=(env.get("GOOGLE_MAPS_KEY") or "").strip() or None,
        bill_reader_profile_id=env.get("BILL_READER_PROFILE_ID") or None,
        headcount_model_id=env.get("HEADCOUNT_MODEL_ID") or None,
        headcount_profile_id=env.get("HEADCOUNT_PROFILE_ID") or None,
        headcount_fallback_profile_id=env.get("HEADCOUNT_FALLBACK_PROFILE_ID") or None,
    )


def _dev_super_admin(field_name: str) -> str:
    from .seed_data import KNOWN_SEED_STAFF  # invented identity; the dev seed creates the same account

    return KNOWN_SEED_STAFF[field_name]


def check_sign_in_secrets(settings: Settings) -> None:
    """Staging and production refuse to start without the sign-in settings, long enough.

    Names the settings and what is wrong, never a value. Dev passes: it has fixed fake values.
    """
    if settings.app_env == "dev":
        return
    problems = []
    keys = (
        ("CODE_HASH_KEY", settings.code_hash_key),
        ("DOCS_PASS_KEY", settings.docs_pass_key),
        ("LINK_HASH_KEY", settings.link_hash_key),
    )
    for name, value in keys:
        if not value:
            problems.append(f"{name} is missing")
        elif len(value) < MIN_KEY_LENGTH:
            problems.append(f"{name} is too short (needs at least {MIN_KEY_LENGTH} characters)")
    if settings.link_hash_key and settings.link_hash_key == settings.code_hash_key:
        problems.append("LINK_HASH_KEY must not be the same as CODE_HASH_KEY")
    if not settings.app_origin:
        problems.append("APP_ORIGIN is missing")
    elif not settings.app_origin.startswith("https://"):
        problems.append("APP_ORIGIN must start with https://")
    if not settings.docs_origin:  # without it the Docs Pass endpoint would silently not be mounted
        problems.append("DOCS_ORIGIN is missing")
    if not settings.super_admin_email:
        problems.append("SUPER_ADMIN_EMAIL is missing")
    if not settings.super_admin_name:
        problems.append("SUPER_ADMIN_NAME is missing")
    if problems:
        raise SettingsError(f"sign-in settings are not usable in {settings.app_env}: " + "; ".join(problems))


def _read_parameter(name: str, client=None) -> str | None:
    """One parameter's value, or None while it hasn't been entered."""
    if client is None:
        import boto3

        client = boto3.client("ssm")
    try:
        return client.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]
    except client.exceptions.ParameterNotFound:
        return None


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
