"""Provider-neutral interfaces (ADR-012). Domain code depends on these, never on an SDK.

- `ObjectStorage`: files in the `private` or `public` bucket, direct browser uploads to the
  public bucket, and permanent public addresses for the public asset paths (Spec 3.2).
- `EmailSender`: one email from a named stream, sent from `<stream>@<domain>`.
- `Translator`: short English texts into Kannada, Tamil or Hindi, placeholders kept (Spec 4.2).
  Only the translation store (`translations.py`) calls it, and only with fixed text, never Guest data.

Implementations: `fake.py` (dev and tests, local disk), `aws.py` (S3, SES) and `google.py`
(Google Cloud Translation). The
registry (`registry.py`) picks one per kind from settings and is the only place
that builds them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

BUCKETS = ("private", "public")
STREAMS = ("invites", "rsvp", "codes", "updates")
TRANSLATION_TARGETS = ("kn", "ta", "hi")  # the source is always English
MAX_TRANSLATION_BATCH = 128

# Paths of the public bucket served at a permanent public address (CloudFront's
# `/ceremony-assets/*` behaviour, Spec 3.2). The rest of the bucket is the web app itself:
# nothing may be uploaded into it directly, and no address is handed out for it.
PUBLIC_ASSET_PREFIXES = ("ceremony-assets/",)
UPLOAD_FORM_SECONDS = 300  # a direct upload form works for five minutes


class ProviderError(RuntimeError):
    """A provider call failed or was given something it can't accept."""


class ObjectNotFound(ProviderError):
    pass


@dataclass(frozen=True)
class UploadForm:
    """A browser POSTs `fields` (in this order), then the file as the last field, named `file`, to `url`."""

    url: str
    fields: dict[str, str]
    expires_at: int  # epoch seconds


@dataclass(frozen=True)
class ObjectInfo:
    size: int
    content_type: str


class ObjectStorage(Protocol):
    def put(self, bucket: str, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...

    def get(self, bucket: str, key: str) -> bytes:
        """Raises `ObjectNotFound` if there is no such file."""
        ...

    def delete(self, bucket: str, key: str) -> None:
        """Deleting a missing file is not an error."""
        ...

    def link(self, bucket: str, key: str, expires_in: int = 900) -> str:
        """A URL that serves the file for `expires_in` seconds, then stops."""
        ...

    def upload_form(
        self, bucket: str, key: str, content_type: str, content_disposition: str, max_size: int, min_size: int = 1
    ) -> UploadForm:
        """A form for one browser upload straight to the bucket, for `UPLOAD_FORM_SECONDS`.

        Only this key, exactly this content type and disposition, and a file of `min_size` to
        `max_size` bytes are accepted. Public asset paths only (`PUBLIC_ASSET_PREFIXES`)."""
        ...

    def stat(self, bucket: str, key: str) -> ObjectInfo:
        """Size and content type of a stored file; `ObjectNotFound` if there is none."""
        ...

    def first_bytes(self, bucket: str, key: str, count: int) -> bytes:
        """At most the first `count` bytes (content checks without downloading a video)."""
        ...

    def public_address(self, bucket: str, key: str) -> str:
        """The permanent address that serves a public asset (no expiry, no signature).

        Public asset paths only; refused for the private bucket."""
        ...


@dataclass(frozen=True)
class SentEmail:
    """What a sent message is recorded with, so history survives a provider change."""

    provider: str
    provider_message_id: str


class EmailSender(Protocol):
    def send(self, stream: str, to: str, subject: str, text: str, html: str | None = None) -> SentEmail:
        """`stream` is one of `STREAMS`; anything else raises `ProviderError`."""
        ...


class Translator(Protocol):
    def translate(self, texts: list[str], target_language: str) -> list[str]:
        """One translation per text, in order, every `{placeholder}` kept as it was. Source: English.

        At most `MAX_TRANSLATION_BATCH` texts; `target_language` is one of `TRANSLATION_TARGETS`.
        Anything else, an unreachable service or a rate limit raises `ProviderError`."""
        ...


def check_translation(texts: list[str], target_language: str) -> None:
    if target_language not in TRANSLATION_TARGETS:
        raise ProviderError(f"unknown target language {target_language!r}; expected one of {', '.join(TRANSLATION_TARGETS)}")
    if len(texts) > MAX_TRANSLATION_BATCH:
        raise ProviderError(f"at most {MAX_TRANSLATION_BATCH} texts per call; got {len(texts)}")


def check_bucket(bucket: str) -> None:
    if bucket not in BUCKETS:
        raise ProviderError(f"unknown bucket {bucket!r}; expected one of {', '.join(BUCKETS)}")


def check_key(key: str) -> None:
    parts = key.split("/")
    if not key or key.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ProviderError("object keys are relative paths without empty, '.' or '..' segments")


def check_public_asset(bucket: str, key: str) -> None:
    check_bucket(bucket)
    check_key(key)
    if bucket != "public" or not key.startswith(PUBLIC_ASSET_PREFIXES):
        raise ProviderError("only public asset paths have uploads and public addresses")


def check_stream(stream: str) -> None:
    if stream not in STREAMS:
        raise ProviderError(f"unknown email stream {stream!r}; expected one of {', '.join(STREAMS)}")
