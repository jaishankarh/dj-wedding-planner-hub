"""The provider registry: which implementation serves each kind, from settings.

Each kind is set by an environment variable or SSM parameter named
`<KIND>_PROVIDER` (`STORAGE_PROVIDER`, `EMAIL_PROVIDER`, `SEALED_DATA_PROVIDER`,
`TRANSLATION_PROVIDER`, `BILL_READER_PROVIDER`). It defaults to `fake` in dev and, in staging and
production, to `aws` (storage, email, sealed data), `google` (translation) or `bedrock` (Bill Reader). Startup refuses a fake in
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

from ..settings import Settings
from . import BillReader, EmailSender, ObjectStorage, ProviderError, SealedData, Translator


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

    return FakeEmailSender(_fake_dir(settings), from_domain=settings.email_from_domain or "dev.invalid")


def _s3_storage(settings):
    from .aws import build_s3_storage

    return build_s3_storage(
        settings.private_bucket, settings.public_bucket, settings.app_origin, settings.id_proofs_key_arn
    )


def _ses_email(settings):
    from .aws import build_ses_sender
    from .email_failures import FailureLoggingEmailSender

    return FailureLoggingEmailSender(build_ses_sender(settings.email_from_domain))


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
    Kind(
        "bill_reader",
        {"fake": _fake_bill_reader, "bedrock": _bedrock_bill_reader},
        {"bedrock": ("bill_reader_profile_id",)},
    ),
)


def _guarded_email(settings: Settings, email: object) -> object:
    """Staging only: refuse recipients off the allow-list and mark subjects [TEST] (ADR-020)."""
    if settings.app_env != "staging":
        return email
    from .staging_guard import AllowListEmailSender

    return AllowListEmailSender(email, settings.email_allow_list)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Providers:
    storage: ObjectStorage
    email: EmailSender
    sealed_data: SealedData
    translation: Translator
    bill_reader: BillReader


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
    return Providers(**built)


def build_translator(settings: Settings) -> Translator:
    """Only the translation provider, checked alone: for the ops function's `translate-catalogue`."""
    (kind,) = [k for k in KINDS if k.name == "translation"]
    choice = check_choices(settings, (kind,))["translation"]
    return kind.build[choice](settings)
