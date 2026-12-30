"""The provider registry: which implementation serves each kind, from settings.

Each kind is set by an environment variable or SSM parameter named
`<KIND>_PROVIDER` (`STORAGE_PROVIDER`, `EMAIL_PROVIDER`, `SEALED_DATA_PROVIDER`,
`TRANSLATION_PROVIDER`, `INBOUND_PROVIDER`, `SCHEDULER_PROVIDER`, `PLACE_SEARCH_PROVIDER`, `BILL_READER_PROVIDER`, `HEADCOUNT_ESTIMATOR_PROVIDER`). It defaults to `fake` in dev and, in staging and production, to
`aws` (storage, email, sealed data, inbound, scheduler), `google` (translation, place search) or `bedrock` (Bill Reader, Headcount estimator). Startup refuses a fake in
staging or production, and any real provider in dev (sessions hold no cloud credentials).

Adding a kind (Bedrock, Google place search, Google Translation): write the
interface in `providers/__init__.py`, a fake in `fake.py`, the real adapter in
its own module, then add one `Kind` entry to `KINDS` below and a field to
`Providers`. Nothing else changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import logs
from ..settings import Settings
from . import BillReader, EmailSender, InboundMail, ObjectStorage, PlaceSearch, ProviderError, Scheduler, SealedData, Translator
from . import HeadcountEstimator


class ProviderConfigError(RuntimeError):
    """The configured providers aren't allowed in this environment."""


@dataclass(frozen=True)
class Kind:
    name: str
    build: dict[str, Callable[[Settings], object]]  # choice ("fake", "aws") -> builder
    needs: dict[str, tuple[str, ...]] = field(default_factory=dict)  # choice -> required settings


def _fake_dir(settings: Settings) -> Path:
    return Path(settings.fake_provider_dir)


def _fake_storage(settings):
    from .fake import FakeStorage

    return FakeStorage(_fake_dir(settings), public_origin=settings.app_origin)


def _fake_email(settings):
    from .fake import FakeEmailSender

    domain = settings.email_from_domain or "dev.invalid"
    return FakeEmailSender(
        _fake_dir(settings), from_domain=domain, reply_to_domain=settings.reply_to_domain or domain
    )


def _s3_storage(settings):
    from .aws import build_s3_storage

    return build_s3_storage(
        settings.private_bucket, settings.public_bucket, settings.app_origin, settings.id_proofs_key_arn
    )


def _ses_email(settings):
    from .aws import build_ses_sender
    from .email_failures import FailureLoggingEmailSender

    if bool(settings.ses_contact_list) != bool(settings.ses_contact_topic):
        missing = "SES_CONTACT_TOPIC" if settings.ses_contact_list else "SES_CONTACT_LIST"
        raise ProviderConfigError(f"refusing to start: SES list management is half configured: {missing} is missing")
    contact_list = (settings.ses_contact_list, settings.ses_contact_topic) if settings.ses_contact_list else None
    return FailureLoggingEmailSender(
        build_ses_sender(
            settings.email_from_domain, settings.ses_configuration_set, contact_list, settings.reply_to_domain
        )
    )


def _fake_sealed_data(settings):
    from .fake import FakeSealedData

    return FakeSealedData(_fake_dir(settings))


def _kms_sealed_data(settings):
    from .aws import build_kms_sealed_data

    return build_kms_sealed_data(settings.id_proofs_key_arn, settings.health_notes_key_arn)


def _fake_translator(settings):
    from .fake import FakeTranslator

    return FakeTranslator(_fake_dir(settings))


def _google_translator(settings):
    from .google import NOT_SET_UP, NotSetUpTranslator, build_google_translator

    if settings.google_project_id == NOT_SET_UP:  # the stack's placeholder: the human setup isn't done yet
        return NotSetUpTranslator()
    if not settings.google_translation_key:
        raise ProviderConfigError("refusing to start: translation=google needs GOOGLE_TRANSLATION_KEY")
    return build_google_translator(settings.google_project_id, settings.google_translation_key)


def _fake_inbound(settings):
    from .fake import FakeInbound

    return FakeInbound(_fake_dir(settings))


def _ses_inbound(settings):
    from .aws import build_ses_inbound

    return build_ses_inbound(settings.inbound_mail_bucket)  # only the ops function has the bucket (and reads it)


def _fake_scheduler(settings):
    from .fake import FakeScheduler

    return FakeScheduler(_fake_dir(settings))


def _eventbridge_scheduler(settings):
    from .aws import build_scheduler

    return build_scheduler(settings.schedule_group, settings.warm_ping_target_arn, settings.scheduler_role_arn)


def _fake_place_search(settings):
    from .fake import FakePlaceSearch
    from .place_log import LoggingPlaceSearch

    return LoggingPlaceSearch(FakePlaceSearch(_fake_dir(settings)))


def _google_place_search(settings):
    from .google_places import build_google_place_search
    from .place_log import LoggingPlaceSearch

    return LoggingPlaceSearch(build_google_place_search(settings.google_maps_key))  # the placeholder `unset` starts the API


def _fake_bill_reader(settings):
    from .bill_reader_log import LoggedBillReader
    from .fake import FakeBillReader

    return LoggedBillReader(FakeBillReader(_fake_dir(settings)))


def _bedrock_bill_reader(settings):
    """India profile only, no fallback (ADR-025); `unset` until model access is enabled (#258)."""
    from .bedrock import NOT_SET_UP, NotSetUpBillReader, build_bedrock_bill_reader
    from .bill_reader_log import LoggedBillReader

    if settings.bill_reader_profile_id == NOT_SET_UP:
        return LoggedBillReader(NotSetUpBillReader())
    try:
        return LoggedBillReader(build_bedrock_bill_reader(settings.bill_reader_profile_id))
    except ProviderError as error:
        raise ProviderConfigError(f"refusing to start: bill_reader=bedrock: {error}") from None


def _fake_headcount_estimator(settings):
    from .fake import FakeHeadcountEstimator
    from .headcount_log import LoggedHeadcountEstimator

    return LoggedHeadcountEstimator(FakeHeadcountEstimator(_fake_dir(settings)))


def build_headcount_estimator(settings):
    """Bedrock, India first (ADR-018). Unlike Bill Reading this never stops the API from starting: until
    the model and profile ids are set (`unset`, #312), or if they don't fit, only the baseline shows."""
    from .bedrock_headcount import NOT_SET_UP, UnavailableHeadcountEstimator, build_bedrock_headcount_estimator
    from .headcount_log import LoggedHeadcountEstimator

    def value(name):
        found = (getattr(settings, name) or "").strip()
        return None if found in ("", NOT_SET_UP) else found

    model, profile = value("headcount_model_id"), value("headcount_profile_id")
    if model is None or profile is None:
        return LoggedHeadcountEstimator(UnavailableHeadcountEstimator("not_set_up"))
    try:
        if profile != f"in.{model}":
            raise ProviderError("HEADCOUNT_PROFILE_ID is the India profile of HEADCOUNT_MODEL_ID")
        built = build_bedrock_headcount_estimator(profile, value("headcount_fallback_profile_id"))
    except ProviderError:
        logs.event("headcount estimator misconfigured", level="error")
        built = UnavailableHeadcountEstimator("misconfigured")
    return LoggedHeadcountEstimator(built)


KINDS = (
    Kind(
        "storage", {"fake": _fake_storage, "aws": _s3_storage},
        {"aws": ("private_bucket", "public_bucket", "id_proofs_key_arn")},
    ),
    Kind("email", {"fake": _fake_email, "aws": _ses_email}, {"aws": ("email_from_domain",)}),
    Kind(
        "sealed_data", {"fake": _fake_sealed_data, "aws": _kms_sealed_data},
        {"aws": ("id_proofs_key_arn", "health_notes_key_arn")},
    ),
    Kind(
        "translation",
        {"fake": _fake_translator, "google": _google_translator},
        {"google": ("google_project_id",)},  # and GOOGLE_TRANSLATION_KEY once the project id is set
    ),
    Kind("inbound", {"fake": _fake_inbound, "aws": _ses_inbound}),
    Kind(
        "scheduler", {"fake": _fake_scheduler, "aws": _eventbridge_scheduler},
        {"aws": ("schedule_group", "scheduler_role_arn", "warm_ping_target_arn")},
    ),
    Kind(
        "place_search",
        {"fake": _fake_place_search, "google": _google_place_search},
        {"google": ("google_maps_key",)},  # the stack writes the placeholder `unset` until the setup is done
    ),
    Kind(
        "bill_reader",
        {"fake": _fake_bill_reader, "bedrock": _bedrock_bill_reader},
        {"bedrock": ("bill_reader_profile_id",)},
    ),
    Kind("headcount_estimator", {"fake": _fake_headcount_estimator, "bedrock": build_headcount_estimator}),
)


@dataclass(frozen=True)
class GmailParts:
    """The Gmail account's three pieces: its sender, Google's OAuth and where the refresh token lives."""

    sender: object | None = None
    oauth: object | None = None
    tokens: object | None = None


def check_gmail_settings(settings: Settings) -> None:
    """Staging and production: the OAuth client id and secret are both set or both missing (the Gmail
    account is then not available). Half of it would only fail later, at the first Connect."""
    if settings.app_env == "dev":
        return
    if bool(settings.google_oauth_client_id) != bool(settings.google_oauth_client_secret):
        missing = "GOOGLE_OAUTH_CLIENT_SECRET" if settings.google_oauth_client_id else "GOOGLE_OAUTH_CLIENT_ID"
        raise ProviderConfigError(f"refusing to start: Gmail is half configured: {missing} is missing")
    if settings.google_oauth_client_id and not settings.gmail_refresh_token_parameter:
        raise ProviderConfigError("refusing to start: Gmail is half configured: GMAIL_REFRESH_TOKEN_PARAMETER is missing")


def _gmail(settings: Settings) -> GmailParts:
    """The fakes in dev (`fake-gmail`); the Gmail adapter in staging and production once the OAuth client is
    set up; nothing before. No sender makes `SendingAccount` record a Gmail send as failed (`account_not_ready`)."""
    if settings.app_env == "dev":
        from .fake import FakeGmailSender, FakeGoogleOAuth, FakeRefreshTokenStore

        root = _fake_dir(settings)
        return GmailParts(FakeGmailSender(root), FakeGoogleOAuth(root), FakeRefreshTokenStore(root))
    check_gmail_settings(settings)
    if not settings.google_oauth_client_id:
        return GmailParts()
    from .aws import build_refresh_token_store
    from .email_failures import FailureLoggingEmailSender
    from .gmail import GmailSender, GoogleOAuth

    tokens = build_refresh_token_store(settings.gmail_refresh_token_parameter)
    sender = FailureLoggingEmailSender(GmailSender(settings.google_oauth_client_id, settings.google_oauth_client_secret, tokens))
    return GmailParts(sender, GoogleOAuth(settings.google_oauth_client_id, settings.google_oauth_client_secret), tokens)


def _guarded_email(settings: Settings, email: object) -> object:
    """Staging only: refuse recipients off the allow-list and mark subjects [TEST] (ADR-020)."""
    if settings.app_env != "staging":
        return email
    from .staging_guard import AllowListEmailSender

    return AllowListEmailSender(email, settings.email_allow_list)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Providers:
    storage: ObjectStorage
    email: EmailSender  # the Wedding domain's sender (SES; the fake in dev)
    sealed_data: SealedData
    translation: Translator
    inbound: InboundMail
    scheduler: Scheduler
    place_search: PlaceSearch
    bill_reader: BillReader
    headcount_estimator: HeadcountEstimator
    gmail_email: EmailSender | None = None  # the Gmail account's sender, if this environment has one
    gmail_oauth: object | None = None  # Google's OAuth for Connect Gmail
    gmail_tokens: object | None = None  # where the refresh token lives (SSM; a file in dev)


def check_choices(settings: Settings, kinds: tuple[Kind, ...] = KINDS) -> dict[str, str]:
    """Each kind's choice, or `ProviderConfigError` naming every bad one."""
    choices = {kind.name: settings.providers.get(kind.name, "") for kind in kinds}
    problems = []
    for kind in kinds:
        choice = choices[kind.name]
        if choice not in kind.build:
            problems.append(f"{kind.name}={choice!r} is not one of {', '.join(kind.build)}")
        elif choice == "fake" and settings.app_env != "dev":
            problems.append(f"{kind.name}=fake is not allowed in {settings.app_env}")
        elif choice != "fake" and settings.app_env == "dev":
            problems.append(f"{kind.name}={choice} is not allowed in dev (no cloud credentials in sessions)")
        else:
            for name in kind.needs.get(choice, ()):
                if not getattr(settings, name):
                    problems.append(f"{kind.name}={choice} needs {name.upper()}")
    if settings.app_env == "staging" and not settings.email_allow_list and any(k.name == "email" for k in kinds):
        problems.append("staging needs EMAIL_ALLOW_LIST (the mailboxes it may email)")
    if problems:
        raise ProviderConfigError("refusing to start: " + "; ".join(problems))
    return choices


def build_providers(settings: Settings) -> Providers:
    choices = check_choices(settings)
    built = {kind.name: kind.build[choices[kind.name]](settings) for kind in KINDS}
    built["email"] = _guarded_email(settings, built["email"])
    built["inbound"] = _guarded_inbound(settings, built["inbound"])
    gmail = _gmail(settings)
    built["gmail_email"] = _guarded_email(settings, gmail.sender) if gmail.sender is not None else None
    built["gmail_oauth"], built["gmail_tokens"] = gmail.oauth, gmail.tokens
    return Providers(**built)


def build_translator(settings: Settings) -> Translator:
    """Only the translation provider, checked alone: for the ops function's `translate-catalogue`."""
    (kind,) = [k for k in KINDS if k.name == "translation"]
    choice = check_choices(settings, (kind,))["translation"]
    return kind.build[choice](settings)


def build_public_address(settings: Settings) -> Callable[[str], str] | None:
    """A public file's permanent address from its key, for the ops function's `send-queue` worker, which
    holds no storage provider. None outside dev without the app's origin."""
    if settings.app_env == "dev":
        storage = _fake_storage(settings)
    elif settings.app_origin:
        from .aws import S3Storage

        storage = S3Storage.addresses_only(settings.app_origin)
    else:
        return None
    return lambda key: storage.public_address("public", key)


def build_inbound(settings: Settings):
    """Only the inbound provider, checked alone: for the ops function's `triage-inbound` job. In staging it
    hands over only mail from allow-listed senders (ADR-020)."""
    (kind,) = [k for k in KINDS if k.name == "inbound"]
    choice = check_choices(settings, (kind,))["inbound"]
    return _guarded_inbound(settings, kind.build[choice](settings))


def build_attachment_storage(settings: Settings) -> ObjectStorage:
    """The private bucket alone, for the `triage-inbound` job to put a Reply's attachments in."""
    if settings.app_env == "dev":
        return _fake_storage(settings)
    if not settings.private_bucket:
        raise ProviderConfigError("refusing to run: PRIVATE_BUCKET is missing")
    from .aws import build_s3_storage

    return build_s3_storage(settings.private_bucket, settings.public_bucket or "")


def _guarded_inbound(settings: Settings, inbound: object) -> object:
    if settings.app_env != "staging":
        return inbound
    from .staging_guard import AllowListInbound

    return AllowListInbound(inbound, settings.email_allow_list)  # type: ignore[arg-type]


def build_email_senders(settings: Settings) -> dict[str, object | None]:
    """Only the email senders, checked alone: for the ops function's `send-queue` worker.

    Maps each Sending Account to its sender (None where it can't send here), as `SendingAccount` takes them."""
    (kind,) = [k for k in KINDS if k.name == "email"]
    choice = check_choices(settings, (kind,))["email"]
    wedding = _guarded_email(settings, kind.build[choice](settings))
    gmail = _gmail(settings).sender
    return {"wedding_domain": wedding, "gmail": _guarded_email(settings, gmail) if gmail is not None else None}
