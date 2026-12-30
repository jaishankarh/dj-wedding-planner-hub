"""Provider-neutral interfaces (ADR-012). Domain code depends on these, never on an SDK.

- `ObjectStorage`: files in the `private` or `public` bucket, direct browser uploads to the
  public asset paths with permanent public addresses (Spec 3.2). Private files under the upload
  prefixes (invoices, bills) are written by the API (`private_uploads.py`, ADR-033) and read through
  links of at most five minutes (Spec 7.1).
- `EmailSender`: one email from a named stream, sent from `<stream>@<domain>`.
- `SealedData`: seal and open bytes for a named purpose (`id_proofs`, `health_notes`),
  each with its own key, the context bound to the sealed bytes (Spec 0.2, #158).
- `Translator`: short English texts into Kannada, Tamil or Hindi, placeholders kept (Spec 4.2).
  Only the translation store (`translations.py`) calls it, and only with fixed text, never Guest data.
- `InboundMail`: one email received at a wedding address, as `ReceivedEmail` (provider message id,
  raw MIME bytes, the provider's verdicts), for the Triage module (Spec 5.3). Domain code never
  parses a provider's events.

- `Scheduler`: one recurring warm-ping schedule per Hot Period, created, updated and deleted by name
  (Spec 4.5, #185). Only `hot_periods.py` calls it.

- `PlaceSearch`: suggestions as you type, the chosen place's details and pin, and a fresh pin for a
  Google place ID (Spec 6.1, #301). Search text and results are personal data: never logged.

- `BillReader`: a bill's files (photos or PDFs) read into a `BillReading`, a draft a person
  confirms (Spec 7.2, ADR-025). Only the files and a fixed prompt go to the model.

- `HeadcountEstimator`: a second opinion on a Headcount from de-identified aggregates (Spec 6c.1,
  ADR-018). Only `headcount_ai.py`'s allow-listed counts and a fixed prompt go to the model.

Implementations: `fake.py` (dev and tests, local disk), `aws.py` (S3, SES, KMS) and `google.py`
(Google Cloud Translation) and
`google_places.py` (Google Places API (New)). The
registry (`registry.py`) picks one per kind from settings and is the only place
that builds them.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

BUCKETS = ("private", "public")
STREAMS = ("invites", "rsvp", "codes", "updates")
# The per-Stream Reply-To setting (Spec 5.3, #289): the Streams whose email expects a reply carry
# `Reply-To: rsvp@<receiving domain>` when sent from the Wedding domain. Codes never do (no receipt
# rule takes `codes@`), and a Gmail account sets none (its replies land in its own inbox).
STREAM_REPLY_TO = {"invites": True, "rsvp": True, "codes": False, "updates": True}
PURPOSES = ("id_proofs", "health_notes")  # each has its own KMS key (ADR-024)
STORAGE_PURPOSES = {"id_proofs": ("private",)}  # purpose -> buckets a file may be stored in for it
TRANSLATION_TARGETS = ("kn", "ta", "hi")  # the source is always English
MAX_TRANSLATION_BATCH = 128

# Paths of the public bucket served at a permanent public address (CloudFront's
# `/ceremony-assets/*` behaviour, Spec 3.2). The rest of the bucket is the web app itself:
# nothing may be uploaded into it directly, and no address is handed out for it.
PUBLIC_ASSET_PREFIXES = ("ceremony-assets/",)
UPLOAD_FORM_SECONDS = 300  # a direct upload form works for five minutes

# Paths of the private bucket for uploaded invoices and bills (Spec 7.1): Expense invoice files
# and Submitted Bills. The API writes them (a browser never posts to S3, ADR-033). Keys are `<prefix><128-bit random id as 32 hex>/<ascii-safe name>`
# (`private_upload_key`), and a link to one works for at most `PRIVATE_LINK_SECONDS`.
PRIVATE_UPLOAD_PREFIXES = ("invoices/", "bills/")
PRIVATE_LINK_SECONDS = 300
_SAFE_NAME = r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"
_PRIVATE_UPLOAD_KEY = re.compile(
    "(?:" + "|".join(re.escape(p) for p in PRIVATE_UPLOAD_PREFIXES) + r")[0-9a-f]{32}/" + _SAFE_NAME
)


class ProviderError(RuntimeError):
    """A provider call failed or was given something it can't accept."""


class GrantRefused(ProviderError):
    """The Gmail account's grant was refused by Google: nothing can be sent until it is reconnected."""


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
        """A URL that serves the file for `expires_in` seconds, then stops.

        Private upload keys: at most `PRIVATE_LINK_SECONDS`, whatever is asked (`link_seconds`)."""
        ...

    def upload_form(
        self, bucket: str, key: str, content_type: str, content_disposition: str, max_size: int, min_size: int = 1
    ) -> UploadForm:
        """A form for one browser upload straight to the bucket, for `UPLOAD_FORM_SECONDS`.

        Only this key, exactly this content type and disposition, and a file of `min_size` to
        `max_size` bytes are accepted. Public asset paths only (`PUBLIC_ASSET_PREFIXES`); private
        files are never uploaded by a browser directly (ADR-033)."""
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


UNSUBSCRIBE_URL_MARKER = "{unsubscribe_url}"  # where a provider puts its unsubscribe address


class EmailSender(Protocol):
    def send(
        self, stream: str, to: str, subject: str, text: str, html: str | None = None, unsubscribe_line: str | None = None
    ) -> SentEmail:
        """`stream` is one of `STREAMS`; anything else raises `ProviderError`.

        `unsubscribe_line` is given only for mail a person may stop (Bulk Invitations): a translated line
        holding `UNSUBSCRIBE_URL_MARKER`. A provider that can unsubscribe people itself (SES list
        management) adds the line with its own address in place of the marker; the others ignore it."""
        ...


class RefreshTokenStore(Protocol):
    """Where the Gmail account's refresh token lives: one SSM SecureString, nowhere else (Spec 4.5, #188).
    Never the database, a response, a log line or the web app."""

    def put(self, token: str) -> None: ...

    def get(self) -> str | None:
        """The token, or None if Gmail isn't connected."""
        ...

    def delete(self) -> None: ...


@dataclass(frozen=True)
class GmailGrant:
    """What Google gave back for a code: the refresh token (stored by the caller, never shown)."""

    refresh_token: str


class GmailOAuth(Protocol):
    """Google's OAuth for the Gmail account: authorization-code flow with PKCE, scope `gmail.send` only."""

    def authorization_url(self, redirect_uri: str, state: str, code_challenge: str, login_hint: str | None) -> str: ...

    def exchange(self, code: str, code_verifier: str, redirect_uri: str) -> GmailGrant:
        """Raises `GrantRefused` if Google refuses the code (`invalid_grant`), `ProviderError` otherwise."""
        ...


class Scheduler(Protocol):
    def put(self, name: str, starts_at: datetime, ends_at: datetime, payload: dict) -> None:
        """Create the schedule `name`, or update it if it exists: `rate(5 minutes)` between the two
        instants (timezone-aware), delivering `payload` to the API function. Raises `ProviderError`
        (no details) when the scheduler refuses or can't be reached."""
        ...

    def delete(self, name: str) -> None:
        """Delete the schedule; deleting a missing one is not an error. `ProviderError` on a failed call."""
        ...


SCHEDULE_EXPRESSION = "rate(5 minutes)"
SCHEDULE_TIMEZONE = "Asia/Kolkata"  # a Hot Period's dates are India time (Spec 4.5)


def check_schedule(name: str, starts_at: datetime, ends_at: datetime) -> None:
    if not name or len(name) > 64 or not all(c.isalnum() or c in "-_." for c in name):
        raise ProviderError("schedule names are 1-64 letters, digits, '-', '_' or '.'")
    if starts_at.tzinfo is None or ends_at.tzinfo is None or ends_at <= starts_at:
        raise ProviderError("a schedule runs between two timezone-aware instants, the end after the start")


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


VERDICTS = ("spam", "virus", "spf", "dkim", "dmarc")  # each "pass", "fail" or "gray" (unknown)


@dataclass(frozen=True)
class ReceivedEmail:
    """One received message: what the Triage module files (Spec 5.3, #287)."""

    provider_message_id: str
    raw: bytes
    verdicts: dict[str, str]  # VERDICTS -> "pass" | "fail" | "gray"


class InboundMail(Protocol):
    def from_event(self, event: dict) -> list[ReceivedEmail]:
        """The messages a delivery notification is about (records that aren't ones are skipped);
        `ObjectNotFound` if a message it names isn't stored."""
        ...

    def discard(self, provider_message_id: str) -> None:
        """Delete the stored raw message (staging's guard: nothing off the allow-list stays)."""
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


def check_private_upload_key(key: str) -> None:
    """A key in the private bucket's upload prefixes: `<prefix><32 hex>/<ascii-safe name>`."""
    check_key(key)
    if not _PRIVATE_UPLOAD_KEY.fullmatch(key):
        raise ProviderError("not a private upload key (invoices/ or bills/ with a random id and a safe name)")


def link_seconds(bucket: str, key: str, expires_in: int) -> int:
    """How long a link may work: private upload keys are capped at `PRIVATE_LINK_SECONDS`."""
    if bucket == "private" and key.startswith(PRIVATE_UPLOAD_PREFIXES):
        return min(int(expires_in), PRIVATE_LINK_SECONDS)
    return int(expires_in)


def private_upload_key(prefix: str, file_name: str) -> str:
    """A new key for a private upload: the prefix, a 128-bit random id and an ASCII-safe name.

    The original name may hold anything (a person's name, Kannada script); only letters, digits,
    `.`, `_` and `-` survive, and the stored original name lives in the database, not the key."""
    if prefix not in PRIVATE_UPLOAD_PREFIXES:
        raise ProviderError(f"unknown private upload prefix {prefix!r}; expected one of {', '.join(PRIVATE_UPLOAD_PREFIXES)}")
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", file_name).lstrip(".-_")[:100] or "file"
    return f"{prefix}{secrets.token_hex(16)}/{name}"


def reply_to_address(stream: str, domain: str | None) -> str | None:
    """The Wedding domain's Reply-To for this Stream; None where the Stream takes no reply or no
    domain receives mail."""
    return f"rsvp@{domain}" if domain and STREAM_REPLY_TO.get(stream) else None


def check_stream(stream: str) -> None:
    if stream not in STREAMS:
        raise ProviderError(f"unknown email stream {stream!r}; expected one of {', '.join(STREAMS)}")


@dataclass(frozen=True)
class HeadcountSuggestion:
    number: int
    explanation: str  # the model's words: shown as text, never as HTML, never logged
    cached: bool = False
    outside_india: bool = False  # answered by the fallback profile
    fell_back_from: str | None = None  # why India didn't answer (an enum for logs)


@dataclass(frozen=True)
class HeadcountUnavailable:
    reason: str  # "not_set_up" | "misconfigured" | "throttled" | "service" | "model" | "access" | "network" | "timeout" | "bad_answer"


class HeadcountEstimator(Protocol):
    provider: str

    def suggest(self, aggregates: dict, allow_fallback: bool = False) -> HeadcountSuggestion | HeadcountUnavailable:
        """Never raises for a model or network failure. `allow_fallback` is the Super Admin's setting:
        only with it may the aggregates leave India."""
        ...
