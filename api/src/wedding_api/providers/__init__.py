"""Provider-neutral interfaces (ADR-012). Domain code depends on these, never on an SDK.

- `ObjectStorage`: files in the `private` or `public` bucket, direct browser uploads to the
  public bucket, and permanent public addresses for the public asset paths (Spec 3.2).
- `EmailSender`: one email from a named stream, sent from `<stream>@<domain>`.
- `SealedData`: seal and open bytes for a named purpose (`id_proofs`, `health_notes`),
  each with its own key, the context bound to the sealed bytes (Spec 0.2, #158).
- `Translator`: short English texts into Kannada, Tamil or Hindi, placeholders kept (Spec 4.2).
  Only the translation store (`translations.py`) calls it, and only with fixed text, never Guest data.
- `BillReader`: a bill's files (photos or PDFs) read into a `BillReading`, a draft a person
  confirms (Spec 7.2, ADR-025). Only the files and a fixed prompt go to the model.

Implementations: `fake.py` (dev and tests, local disk), `aws.py` (S3, SES, KMS) and `google.py`
(Google Cloud Translation). The
registry (`registry.py`) picks one per kind from settings and is the only place
that builds them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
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


class BillReaderUnavailable(ProviderError):
    """The Bill Reader couldn't be reached or refused the call (throttled, down, not set up).
    `kind` names the error for logs (an enum, never a message); the bill waits for entry by hand."""

    def __init__(self, kind: str):
        super().__init__(f"bill reader unavailable: {kind}")
        self.kind = kind


class BillUnreadable(ProviderError):
    """This bill can't be read: files outside the caps, or an answer that isn't a reading.
    `kind` names why, for logs; trying the same files again won't help."""

    def __init__(self, kind: str):
        super().__init__(f"bill unreadable: {kind}")
        self.kind = kind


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


# --- Bill Reading (Spec 7.2, #256; ADR-025) ---------------------------------------------------

BILL_CONTENT_TYPES = ("application/pdf", "image/jpeg", "image/png", "image/webp")
MAX_BILL_FILES = 10
MAX_BILL_PAGES = 30  # an image is one page
MAX_BILL_PDFS = 5  # Bedrock's Converse takes at most five documents per request
EXPENSE_CATEGORIES = ("catering", "accommodation", "transport", "decor", "venue", "printing", "other")
CONFIDENCES = ("sure", "unsure")
# The fields a reading carries a confidence for.
BILL_FIELDS = (
    "vendor_name", "invoice_number", "invoice_date", "gstin",
    "base", "extras", "tax", "total", "line_items", "suggested_category",
)


@dataclass(frozen=True)
class BillLineItem:
    """One printed line: amounts in paise; what the line itself prints, nothing inferred."""

    description: str | None
    quantity: Decimal | None
    rate: int | None
    amount: int | None
    dates: tuple[date, ...] = ()
    room_numbers: tuple[str, ...] = ()
    vehicle_numbers: tuple[str, ...] = ()


@dataclass(frozen=True)
class BillReading:
    """What a Bill Reader read from one bill. A draft: nothing here counts until a person confirms it.

    Amounts are in paise. `confidence` gives `sure` or `unsure` for every field in `BILL_FIELDS`
    (a field the reader left out, or couldn't read, is `unsure`)."""

    vendor_name: str | None
    invoice_number: str | None
    invoice_date: date | None
    gstin: str | None
    base: int | None
    extras: int | None
    tax: int | None
    total: int | None
    line_items: tuple[BillLineItem, ...]
    suggested_category: str | None
    confidence: Mapping[str, str]
    input_tokens: int
    output_tokens: int
    pages: int
    raw: Mapping = field(default_factory=dict, compare=False)  # the reader's answer, kept on the draft Expense

    def unsure_fields(self) -> set[str]:
        return {name for name in BILL_FIELDS if self.confidence.get(name) != "sure"}


class BillReader(Protocol):
    provider: str

    def read(self, files: list[tuple[str, bytes]]) -> BillReading:
        """Read one bill's files, each `(content_type, bytes)`, in page order.

        Refuses before any call (`BillUnreadable`) files outside `BILL_CONTENT_TYPES`, whose bytes
        don't match their type, more than `MAX_BILL_FILES` files, `MAX_BILL_PDFS` PDFs or
        `MAX_BILL_PAGES` pages. A reader that can't be reached raises `BillReaderUnavailable`; it
        never tries anywhere else (ADR-025). An answer that isn't a reading raises `BillUnreadable`."""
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
