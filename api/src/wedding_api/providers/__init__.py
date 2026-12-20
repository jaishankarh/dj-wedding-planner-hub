"""Provider-neutral interfaces (ADR-012). Domain code depends on these, never on an SDK.

- `ObjectStorage`: files in the `private` or `public` bucket, direct browser uploads to the
  public bucket, and permanent public addresses for the public asset paths (Spec 3.2).
- `EmailSender`: one email from a named stream, sent from `<stream>@<domain>`.
- `SealedData`: seal and open bytes for a named purpose (`id_proofs`, `health_notes`),
  each with its own key, the context bound to the sealed bytes (Spec 0.2, #158).
- `Translator`: short English texts into Kannada, Tamil or Hindi, placeholders kept (Spec 4.2).
  Only the translation store (`translations.py`) calls it, and only with fixed text, never Guest data.
- `PlaceSearch`: suggestions as you type, the chosen place's details and pin, and a fresh pin for a
  Google place ID (Spec 6.1, #301). Search text and results are personal data: never logged.

Implementations: `fake.py` (dev and tests, local disk), `aws.py` (S3, SES, KMS) and `google.py`
(Google Cloud Translation) and
`google_places.py` (Google Places API (New)). The
registry (`registry.py`) picks one per kind from settings and is the only place
that builds them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

BUCKETS = ("private", "public")
STREAMS = ("invites", "rsvp", "codes", "updates")
PURPOSES = ("id_proofs", "health_notes")  # each has its own KMS key (ADR-024)
STORAGE_PURPOSES = {"id_proofs": ("private",)}  # purpose -> buckets a file may be stored in for it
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


class SealRefused(ProviderError):
    """Sealed bytes didn't open: another purpose or context, tampered, or never sealed here."""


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
    def put(
        self, bucket: str, key: str, data: bytes, content_type: str = "application/octet-stream",
        purpose: str | None = None,
    ) -> None:
        """`purpose="id_proofs"` (private bucket only) encrypts the file with the ID Proofs key;
        without one the bucket's own encryption applies. Any other purpose raises `ProviderError`."""
        ...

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


class SealedData(Protocol):
    def seal(self, purpose: str, context: dict[str, str], plaintext: bytes) -> bytes:
        """Encrypt with the purpose's key; `context` (e.g. `{"record": <id>}`) must be given again to open."""
        ...

    def open(self, purpose: str, context: dict[str, str], sealed: bytes) -> bytes:
        """Raises `SealRefused` for another purpose or context, tampered or foreign bytes."""
        ...


def check_purpose(purpose: str) -> None:
    if purpose not in PURPOSES:
        raise ProviderError(f"unknown purpose {purpose!r}; expected one of {', '.join(PURPOSES)}")


def check_context(context: dict) -> None:
    """Context names are plain words (not `purpose`, nothing `aws:`), values are strings."""
    for name, value in context.items():
        if not isinstance(name, str) or not name or name == "purpose" or name.startswith("aws:"):
            raise ProviderError("context names must be non-empty and not 'purpose' or 'aws:...'")
        if not isinstance(value, str):
            raise ProviderError("context values must be strings")


def check_storage_purpose(bucket: str, purpose: str | None) -> None:
    if purpose is not None and bucket not in STORAGE_PURPOSES.get(purpose, ()):
        raise ProviderError(f"files can't be stored in {bucket!r} for purpose {purpose!r}")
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


PLACE_SESSION = re.compile(r"[A-Za-z0-9_-]{8,36}")  # a search session's token: URL-safe, at most 36 (Google's limit)
PLACE_SUGGESTIONS = 5  # at most this many suggestions per search


class PlaceNotFound(ProviderError):
    """No such place (any more): an unknown place ref, or a Google place ID Google no longer has."""


class PlaceSearchUnavailable(ProviderError):
    """Place search can't answer now. `code`: `not_set_up` (the key is still the stack's placeholder),
    `quota`, `unreachable`, `refused` (with the HTTP `status`) or `bad_answer`. The message never holds
    the search text, a result or the key. Callers show `error` (`place_search_unavailable`) and `code`."""

    error = "place_search_unavailable"

    def __init__(self, code: str, status: int | None = None):
        self.code, self.status = code, status
        super().__init__(f"place search unavailable ({code}{f', HTTP {status}' if status else ''})")


@dataclass(frozen=True)
class PlaceSuggestion:
    place_ref: str  # opaque: give it to `details`
    name: str
    secondary: str  # the rest of the address, as search shows it under the name
    city: str | None = None  # when the provider knows it before `details`


@dataclass(frozen=True)
class PlaceDetails:
    name: str
    address: str
    city: str | None
    lat: float
    lng: float
    google_place_id: str


@dataclass(frozen=True)
class PlacePin:
    lat: float
    lng: float


class PlaceSearch(Protocol):
    def suggest(self, text: str, session: str, near_city: str | None = None) -> list[PlaceSuggestion]:
        """At most `PLACE_SUGGESTIONS` places for what is typed so far; those in `near_city` first.

        `session` is one search session's token (`PLACE_SESSION`), shared by its `suggest` calls and the
        `details` that ends it. Blank text gives `[]`. Never a Guest or Household identity."""
        ...

    def details(self, place_ref: str, session: str) -> PlaceDetails:
        """The chosen suggestion's name, address, city, pin and Google place ID; `PlaceNotFound` if none."""
        ...

    def refresh(self, google_place_id: str) -> PlacePin:
        """The place's pin now, outside a session; `PlaceNotFound` if Google no longer has it."""
        ...


def check_place_session(session: str) -> None:
    if not isinstance(session, str) or not PLACE_SESSION.fullmatch(session):
        raise ProviderError("a place search session is 8 to 36 letters, digits, '-' or '_'")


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
