"""Fake providers for dev sessions and tests: everything lands on local disk.

Layout under the fake directory (`FAKE_PROVIDER_DIR`):

    storage/<bucket>/<key>      stored files
    outbox/<seq>-<id>.json      one file per email "sent"
    translator/calls.jsonl      one line per translate() call: language and texts (the privacy guard reads it)
    link-secret                 signs time-limited links (made on first use)

Links point at the dev-only route `/api/dev/files/...`, which checks the
signature and expiry. Only `create_app` in dev mounts that route.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
import uuid
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlencode

from . import ObjectNotFound, SentEmail, check_bucket, check_key, check_stream, check_translation

FILES_ROUTE = "/api/dev/files"


class FakeStorage:
    provider = "fake"

    def __init__(self, root: Path, now: Callable[[], float] = time.time):
        self.root = Path(root) / "storage"
        self._secret_file = Path(root) / "link-secret"
        self._now = now

    def _path(self, bucket: str, key: str) -> Path:
        check_bucket(bucket)
        check_key(key)
        return self.root / bucket / key

    def put(self, bucket, key, data, content_type="application/octet-stream"):
        path = self._path(bucket, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _meta(path).write_text(content_type)

    def get(self, bucket, key):
        path = self._path(bucket, key)
        if not path.is_file():
            raise ObjectNotFound(f"{bucket}/{key}")
        return path.read_bytes()

    def content_type(self, bucket, key) -> str:
        meta = _meta(self._path(bucket, key))
        return meta.read_text() if meta.is_file() else "application/octet-stream"

    def delete(self, bucket, key):
        path = self._path(bucket, key)
        path.unlink(missing_ok=True)
        _meta(path).unlink(missing_ok=True)

    def link(self, bucket, key, expires_in=900):
        self._path(bucket, key)
        expires = int(self._now()) + int(expires_in)
        query = urlencode({"expires": expires, "signature": self._sign(bucket, key, expires)})
        return f"{FILES_ROUTE}/{bucket}/{quote(key)}?{query}"

    def verify(self, bucket: str, key: str, expires: int, signature: str) -> bool:
        """True if the link was made here and hasn't expired."""
        good = hmac.compare_digest(self._sign(bucket, key, expires), signature)
        return good and self._now() < expires

    def _sign(self, bucket, key, expires) -> str:
        message = f"{bucket}\n{key}\n{expires}".encode()
        return hmac.new(self._secret(), message, hashlib.sha256).hexdigest()

    def _secret(self) -> bytes:
        if not self._secret_file.is_file():
            self._secret_file.parent.mkdir(parents=True, exist_ok=True)
            self._secret_file.write_text(secrets.token_hex(32))
        return self._secret_file.read_text().encode()


def _meta(path: Path) -> Path:
    return path.with_name(path.name + ".~content-type")


class FakeEmailSender:
    provider = "fake"

    def __init__(self, root: Path, from_domain: str = "dev.invalid", now: Callable[[], float] = time.time):
        self.outbox = Path(root) / "outbox"
        self._domain = from_domain
        self._now = now

    def send(self, stream, to, subject, text, html=None):
        check_stream(stream)
        self.outbox.mkdir(parents=True, exist_ok=True)
        message_id = f"fake-{uuid.uuid4().hex}"
        seq = len(list(self.outbox.glob("*.json"))) + 1
        record = {
            "provider": self.provider,
            "provider_message_id": message_id,
            "sent_at": self._now(),
            "stream": stream,
            "from": f"{stream}@{self._domain}",
            "to": [to],
            "subject": subject,
            "text": text,
            "html": html,
        }
        (self.outbox / f"{seq:06d}-{message_id}.json").write_text(json.dumps(record))
        return SentEmail(self.provider, message_id)

    def messages(self) -> list[dict]:
        """Everything sent, oldest first."""
        if not self.outbox.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(self.outbox.glob("*.json"))]


# The target script's first letter, so dev screenshots show which strings went through the layer.
SCRIPT_MARKS = {"kn": "ಕ", "ta": "த", "hi": "ह"}


class FakeTranslator:
    """Deterministic: `[ಕ] Attending`. Placeholders are untouched because nothing else is."""

    provider = "fake"

    def __init__(self, root: Path):
        self._log = Path(root) / "translator" / "calls.jsonl"

    def translate(self, texts, target_language):
        check_translation(texts, target_language)
        if not texts:
            return []
        self._log.parent.mkdir(parents=True, exist_ok=True)
        with self._log.open("a", encoding="utf-8") as log:
            log.write(json.dumps({"language": target_language, "texts": list(texts)}, ensure_ascii=False) + "\n")
        return [f"[{SCRIPT_MARKS[target_language]}] {text}" for text in texts]

    def calls(self) -> list[dict]:
        """Every call made, oldest first: what was sent to the "translator"."""
        if not self._log.is_file():
            return []
        return [json.loads(line) for line in self._log.read_text(encoding="utf-8").splitlines() if line]
