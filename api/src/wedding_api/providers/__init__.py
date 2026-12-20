"""Provider-neutral interfaces (ADR-012). Domain code depends on these, never on an SDK.

- `ObjectStorage`: files in the `private` or `public` bucket.
- `EmailSender`: one email from a named stream, sent from `<stream>@<domain>`.
- `SealedData`: seal and open bytes for a named purpose (`id_proofs`, `health_notes`),
  each with its own key, the context bound to the sealed bytes (Spec 0.2, #158).

Implementations: `fake.py` (dev and tests, local disk) and `aws.py` (S3, SES, KMS). The
registry (`registry.py`) picks one per kind from settings and is the only place
that builds them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

BUCKETS = ("private", "public")
STREAMS = ("invites", "rsvp", "codes", "updates")
PURPOSES = ("id_proofs", "health_notes")  # each has its own KMS key (ADR-024)
STORAGE_PURPOSES = {"id_proofs": ("private",)}  # purpose -> buckets a file may be stored in for it


class ProviderError(RuntimeError):
    """A provider call failed or was given something it can't accept."""


class ObjectNotFound(ProviderError):
    pass


class SealRefused(ProviderError):
    """Sealed bytes didn't open: another purpose or context, tampered, or never sealed here."""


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


def check_bucket(bucket: str) -> None:
    if bucket not in BUCKETS:
        raise ProviderError(f"unknown bucket {bucket!r}; expected one of {', '.join(BUCKETS)}")


def check_key(key: str) -> None:
    parts = key.split("/")
    if not key or key.startswith("/") or any(p in ("", ".", "..") for p in parts):
        raise ProviderError("object keys are relative paths without empty, '.' or '..' segments")


def check_stream(stream: str) -> None:
    if stream not in STREAMS:
        raise ProviderError(f"unknown email stream {stream!r}; expected one of {', '.join(STREAMS)}")
