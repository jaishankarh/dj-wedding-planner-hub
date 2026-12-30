"""Fake providers for dev sessions and tests: everything lands on local disk.

Layout under the fake directory (`FAKE_PROVIDER_DIR`):

    storage/<bucket>/<key>      stored files (each with .~content-type, and .~purpose when put for one)
    sealed-keys/<purpose>       the fake sealed data's local key per purpose (made on first use)
    outbox/<seq>-<id>.json      one file per email "sent"
    scheduler/schedules.json    the schedules the fake scheduler holds (Hot Periods)
    translator/calls.jsonl      one line per translate() call: language and texts (the privacy guard reads it)
    inbound/<id>.eml            one raw email "received" (with <id>.json: its verdicts), Spec 5.3
    place-search/refresh-fails  one place ref per line: refresh() raises PlaceNotFound for these (tests)
    bill-reader/calls.jsonl     one line per Bill Reader read(): each file's type and SHA-256, the pages
    bill-reader/unavailable     present while the fake Bill Reader is "down" (`make_unavailable()`)
    link-secret                 signs time-limited links (made on first use)

Links point at the dev-only route `/api/dev/files/...`, which checks the
signature and expiry. Direct upload forms post to `/api/dev/uploads/<bucket>`,
signed and expiring the same way, and public addresses point at
`/api/dev/public/<key>`, which serves public asset paths with the headers
CloudFront adds to them. Only `create_app` in dev mounts those routes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlencode

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import (
    SCHEDULE_EXPRESSION,
    SCHEDULE_TIMEZONE,
    GmailGrant,
    GrantRefused,
    BILL_FIELDS,
    UPLOAD_FORM_SECONDS,
    BillReaderUnavailable,
    HeadcountSuggestion,
    HeadcountUnavailable,
    ObjectInfo,
    VERDICTS,
    ObjectNotFound,
    ReceivedEmail,
    ProviderError,
    SealRefused,
    SentEmail,
    UploadForm,
    check_bucket,
    check_key,
    check_public_asset,
    link_seconds,
    check_schedule,
    check_storage_purpose,
    check_stream,
    check_translation,
    reply_to_address,
)
from . import sealed_format

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
FILES_ROUTE = "/api/dev/files"
UPLOADS_ROUTE = "/api/dev/uploads"
PUBLIC_ROUTE = "/api/dev/public"
# The upload form's own fields, besides key, Content-Type and Content-Disposition.
EXPIRES, SIZE_RANGE, SIGNATURE = "x-fake-expires", "x-fake-size-range", "x-fake-signature"


class FakeStorage:
    provider = "fake"

    def __init__(self, root: Path, now: Callable[[], float] = time.time, public_origin: str | None = None):
        self.root = Path(root) / "storage"
        self._secret_file = Path(root) / "link-secret"
        self._now = now
        self._public_origin = (public_origin or "").rstrip("/")

    def _path(self, bucket: str, key: str) -> Path:
        check_bucket(bucket)
        check_key(key)
        return self.root / bucket / key

    def put(self, bucket, key, data, content_type="application/octet-stream", purpose=None):
        path = self._path(bucket, key)
        check_storage_purpose(bucket, purpose)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        _meta(path).write_text(content_type)
        if purpose is None:
            _purpose_file(path).unlink(missing_ok=True)
        else:
            _purpose_file(path).write_text(purpose)

    def purpose(self, bucket, key) -> str | None:
        """The purpose the file was put for (whose key would encrypt it in S3), or None."""
        marker = _purpose_file(self._path(bucket, key))
        return marker.read_text() if marker.is_file() else None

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
        _purpose_file(path).unlink(missing_ok=True)

    def link(self, bucket, key, expires_in=900):
        self._path(bucket, key)
        expires = int(self._now()) + link_seconds(bucket, key, expires_in)
        query = urlencode({"expires": expires, "signature": self._sign(bucket, key, expires)})
        return f"{FILES_ROUTE}/{bucket}/{quote(key)}?{query}"

    def upload_form(self, bucket, key, content_type, content_disposition, max_size, min_size=1):
        check_public_asset(bucket, key)
        expires = int(self._now()) + UPLOAD_FORM_SECONDS
        fields = {
            "key": key,
            "Content-Type": content_type,
            "Content-Disposition": content_disposition,
            EXPIRES: str(expires),
            SIZE_RANGE: f"{int(min_size)}-{int(max_size)}",
        }
        fields[SIGNATURE] = self._sign_form(bucket, fields)
        return UploadForm(url=f"{UPLOADS_ROUTE}/{bucket}", fields=fields, expires_at=expires)

    def accept_upload(self, bucket: str, fields: dict[str, str], data: bytes) -> str | None:
        """Stores a browser upload if its form is genuine, unexpired and the file in range.

        Returns why it was refused, or None once stored. Used by the dev upload route."""
        try:
            check_public_asset(bucket, fields.get("key", ""))
        except Exception:
            return "not a public asset path"
        if not hmac.compare_digest(self._sign_form(bucket, fields), fields.get(SIGNATURE, "")):
            return "form does not match its signature"
        if self._now() >= int(fields[EXPIRES]):
            return "form expired"
        low, high = (int(n) for n in fields[SIZE_RANGE].split("-"))
        if not low <= len(data) <= high:
            return "file size out of range"
        self.put(bucket, fields["key"], data, content_type=fields["Content-Type"])
        return None

    def stat(self, bucket, key):
        path = self._path(bucket, key)
        if not path.is_file():
            raise ObjectNotFound(f"{bucket} object")
        return ObjectInfo(path.stat().st_size, self.content_type(bucket, key))

    def first_bytes(self, bucket, key, count):
        path = self._path(bucket, key)
        if not path.is_file():
            raise ObjectNotFound(f"{bucket} object")
        with path.open("rb") as handle:
            return handle.read(int(count))

    def public_address(self, bucket, key):
        check_public_asset(bucket, key)
        return f"{self._public_origin}{PUBLIC_ROUTE}/{quote(key)}"

    def _sign_form(self, bucket: str, fields: dict[str, str]) -> str:
        parts = [bucket] + [fields.get(name, "") for name in ("key", "Content-Type", "Content-Disposition", EXPIRES, SIZE_RANGE)]
        return hmac.new(self._secret(), "\n".join(["upload", *parts]).encode(), hashlib.sha256).hexdigest()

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


def _purpose_file(path: Path) -> Path:
    return path.with_name(path.name + ".~purpose")


class FakeSealedData:
    """The sealed format of the KMS adapter, with a local key per purpose wrapping each data key."""

    provider = "fake"

    def __init__(self, root: Path):
        self._keys = Path(root) / "sealed-keys"

    def seal(self, purpose, context, plaintext):
        bound = sealed_format.binding(purpose, context)
        data_key = AESGCM.generate_key(bit_length=256)
        nonce = secrets.token_bytes(sealed_format.NONCE_BYTES)
        wrapped = nonce + AESGCM(self._key(purpose)).encrypt(nonce, data_key, sealed_format.associated_data(bound))
        return sealed_format.pack(wrapped, data_key, plaintext, bound)

    def open(self, purpose, context, sealed):
        bound = sealed_format.binding(purpose, context)
        parts = sealed_format.unpack(sealed)
        nonce, wrapped = parts.wrapped_key[:sealed_format.NONCE_BYTES], parts.wrapped_key[sealed_format.NONCE_BYTES:]
        try:
            data_key = AESGCM(self._key(purpose)).decrypt(nonce, wrapped, sealed_format.associated_data(bound))
        except (InvalidTag, ValueError):
            raise SealRefused("sealed data did not open") from None
        return sealed_format.decrypt(parts, data_key, bound)

    def _key(self, purpose: str) -> bytes:
        path = self._keys / purpose
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(AESGCM.generate_key(bit_length=256))
        return path.read_bytes()


GMAIL_FAKE_ADDRESS = "wedding.dev@gmail.invalid"


class FakeEmailSender:
    """Stands in for the Wedding domain (`provider="fake"`, one address per Stream) and, built with
    `from_address` and `provider="fake-gmail"`, for a Gmail account (all Streams from its one address).
    Both write to the same outbox, so the Dev Outbox shows which account sent each message."""

    def __init__(
        self, root: Path, from_domain: str = "dev.invalid", now: Callable[[], float] = time.time,
        provider: str = "fake", from_address: str | None = None, reply_to_domain: str | None = None,
    ):
        self.provider = provider
        self.outbox = Path(root) / "outbox"
        self._domain = from_domain
        self._from_address = from_address
        self._reply_to_domain = reply_to_domain
        self._now = now

    def send(self, stream, to, subject, text, html=None, unsubscribe_line=None):
        check_stream(stream)
        self.outbox.mkdir(parents=True, exist_ok=True)
        message_id = f"fake-{uuid.uuid4().hex}"
        seq = len(list(self.outbox.glob("*.json"))) + 1
        reply_to = reply_to_address(stream, self._reply_to_domain)
        record = {
            "headers": {"Reply-To": reply_to} if reply_to else {},
            "provider": self.provider,
            "provider_message_id": message_id,
            "sent_at": self._now(),
            "stream": stream,
            "from": self._from_address or f"{stream}@{self._domain}",
            "to": [to],
            "subject": subject,
            "text": text,
            "html": html,
            "unsubscribe_line": unsubscribe_line,  # what SES would add, with its own unsubscribe address
        }
        (self.outbox / f"{seq:06d}-{message_id}.json").write_text(json.dumps(record))
        return SentEmail(self.provider, message_id)

    def messages(self) -> list[dict]:
        """Everything sent, oldest first."""
        if not self.outbox.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(self.outbox.glob("*.json"))]


class FakeInbound:
    """Received email for dev: the dev-only route `POST /api/dev/inbound` ("Receive an email" on the
    Dev Outbox page) calls `receive`, then the Triage module `fetch`es it, as the SES job will."""

    provider = "fake"

    def __init__(self, root: Path):
        self.inbox = Path(root) / "inbound"

    def receive(self, raw: bytes, verdicts: dict[str, str] | None = None, message_id: str | None = None) -> str:
        """Store one message as if the wedding domain had received it; its provider message id."""
        given = {**{v: "pass" for v in VERDICTS}, **(verdicts or {})}
        message_id = message_id or f"fake-in-{uuid.uuid4().hex}"
        name = hashlib.sha256(message_id.encode()).hexdigest()[:32]
        self.inbox.mkdir(parents=True, exist_ok=True)
        (self.inbox / f"{name}.eml").write_bytes(raw)
        (self.inbox / f"{name}.json").write_text(json.dumps({"id": message_id, "verdicts": given}))
        return message_id

    def fetch(self, provider_message_id: str) -> ReceivedEmail:
        name = hashlib.sha256(provider_message_id.encode()).hexdigest()[:32]
        meta, raw = self.inbox / f"{name}.json", self.inbox / f"{name}.eml"
        if not meta.is_file() or not raw.is_file():
            raise ObjectNotFound("no such received email")
        return ReceivedEmail(provider_message_id, raw.read_bytes(), json.loads(meta.read_text())["verdicts"])

    def from_event(self, event: dict) -> list[ReceivedEmail]:
        ids = (r.get("ses", {}).get("mail", {}).get("messageId") for r in event.get("Records") or [])
        return [self.fetch(i) for i in ids if i]

    def discard(self, provider_message_id: str) -> None:
        name = hashlib.sha256(provider_message_id.encode()).hexdigest()[:32]
        for suffix in ("eml", "json"):
            (self.inbox / f"{name}.{suffix}").unlink(missing_ok=True)


class FakeGmailSender(FakeEmailSender):
    """The Gmail account in dev (`provider="fake-gmail"`, one address). Like Google, it refuses (`GrantRefused`)
    once the fake grant has been revoked (`POST /api/dev/google/revoke`) and works again after a new Connect."""

    def __init__(self, root: Path, now: Callable[[], float] = time.time):
        super().__init__(root, now=now, provider="fake-gmail", from_address=GMAIL_FAKE_ADDRESS)
        self._google = FakeGoogleOAuth(root)

    def send(self, stream, to, subject, text, html=None, unsubscribe_line=None):
        if self._google.revoked:
            raise GrantRefused("the fake grant is revoked")
        return super().send(stream, to, subject, text, html)  # Gmail has no list management


class FakeRefreshTokenStore:
    """The refresh token in one file under the fake directory, standing in for the SSM parameter."""

    def __init__(self, root: Path):
        self._file = Path(root) / "gmail" / "refresh-token"

    def put(self, token: str) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(token)

    def get(self) -> str | None:
        return self._file.read_text() if self._file.is_file() else None

    def delete(self) -> None:
        self._file.unlink(missing_ok=True)


class FakeGoogleOAuth:
    """A stand-in for Google's OAuth in dev: `/api/dev/google/authorize` (dev_routes.py) is its consent
    screen, which approves at once (an address containing `deny` is declined, to try that path). It checks
    what Google checks: the scope is `gmail.send` alone, PKCE is S256, and the code goes with its verifier."""

    def __init__(self, root: Path):
        self._dir = Path(root) / "google"

    @property
    def revoked(self) -> bool:
        return (self._dir / "revoked").exists()

    def revoke(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        (self._dir / "revoked").write_text("1")

    def authorization_url(self, redirect_uri: str, state: str, code_challenge: str, login_hint: str | None) -> str:
        params = {
            "redirect_uri": redirect_uri, "response_type": "code", "scope": GMAIL_SCOPE, "state": state,
            "code_challenge": code_challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
        }
        if login_hint:
            params["login_hint"] = login_hint
        return "/api/dev/google/authorize?" + urlencode(params)

    def authorize(self, params: dict[str, str]) -> str | None:
        """The consent screen: a code bound to the challenge, or None when the request is one Google would refuse."""
        if params.get("scope") != GMAIL_SCOPE or params.get("code_challenge_method") != "S256" or not params.get("code_challenge"):
            return None
        code = f"fake-code-{uuid.uuid4().hex}"
        self._dir.mkdir(parents=True, exist_ok=True)
        (self._dir / f"code-{code}").write_text(params["code_challenge"])
        return code

    def exchange(self, code: str, code_verifier: str, redirect_uri: str) -> GmailGrant:
        path = self._dir / f"code-{code}"
        if not re.fullmatch(r"fake-code-[0-9a-f]{32}", code) or not path.is_file():
            raise GrantRefused("unknown code")
        challenge = path.read_text()
        path.unlink()
        digest = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode()).digest()).rstrip(b"=").decode()
        if digest != challenge:
            raise GrantRefused("PKCE verifier mismatch")
        (self._dir / "revoked").unlink(missing_ok=True)  # a new grant works
        return GmailGrant(refresh_token=f"fake-refresh-{uuid.uuid4().hex}{uuid.uuid4().hex}")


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


# --- Bill Reader (Spec 7.2, #256) ------------------------------------------------------------------

def _seed_answers() -> dict[str, dict]:
    """The model's answer for each seed bill (`seed_bills.py`), keyed by the file's SHA-256: what a
    good reading of the invented files looks like. The Bedrock contract tests' stand-in model gives
    the same answers, so the fake and the adapter are held to one contract."""
    from ..seed_bills import SEED_BILLS, sha256

    sure = {name: "sure" for name in BILL_FIELDS}
    folio = {
        "readable": True,
        "vendor_name": "Hotel Invented Residency",
        "invoice_number": "HIR-0042",
        "invoice_date": "2027-02-14",
        "gstin": "29AAACI1234F1Z5",
        "base": 18000, "extras": 1000, "tax": 2280, "total": 21280,
        "line_items": [
            {"description": "Room 204, 2 nights", "quantity": 2, "rate": 4500, "amount": 9000,
             "dates": ["2027-02-13", "2027-02-14"], "room_numbers": ["204"], "vehicle_numbers": []},
            {"description": "Room 205, 2 nights", "quantity": 2, "rate": 4500, "amount": 9000,
             "dates": ["2027-02-13", "2027-02-14"], "room_numbers": ["205"], "vehicle_numbers": []},
            {"description": "Extra mattress", "quantity": 2, "rate": 500, "amount": 1000,
             "dates": [], "room_numbers": ["205"], "vehicle_numbers": []},
            {"description": "GST 12%", "quantity": None, "rate": None, "amount": 2280,
             "dates": [], "room_numbers": [], "vehicle_numbers": []},
        ],
        "suggested_category": "accommodation",
        "confidence": {**sure, "gstin": "unsure"},
    }
    cab = {
        "readable": True,
        "vendor_name": "Invented Cabs",
        "invoice_number": None,
        "invoice_date": "2027-02-13",
        "gstin": None,
        "base": 3200, "extras": 300, "tax": 175, "total": 3675,
        "line_items": [
            {"description": "Airport to hotel, Innova", "quantity": 1, "rate": 3200, "amount": 3200,
             "dates": ["2027-02-13"], "room_numbers": [], "vehicle_numbers": ["KA01AB1234"]},
            {"description": "Toll and parking", "quantity": None, "rate": None, "amount": 300,
             "dates": [], "room_numbers": [], "vehicle_numbers": []},
        ],
        "suggested_category": "transport",
        "confidence": {**sure, "invoice_number": "unsure", "gstin": "unsure"},
    }
    unreadable = {"readable": False, "line_items": [], "confidence": {}}
    answers = {"hotel-folio.pdf": folio, "cab-bill.png": cab, "unreadable-photo.png": unreadable}
    return {sha256(SEED_BILLS[name][1]): answer for name, answer in answers.items()}


SEED_ANSWERS: dict[str, dict] = _seed_answers()
# A file the fake doesn't know: a reading with nothing filled in, every field unsure.
UNKNOWN_BILL_ANSWER = {"readable": True, "line_items": [], "confidence": {}}


class FakeBillReader:
    """Deterministic Bill Reading for dev and tests: the seed bills read to fixed answers (the
    unreadable photo raises `BillUnreadable`), any other bill to an empty, all-unsure reading.
    `make_unavailable()` makes every later read raise `BillReaderUnavailable`, as Bedrock does when
    throttled or down. Each read is logged to `bill-reader/calls.jsonl` (types and hashes only)."""

    provider = "fake"

    def __init__(self, root: Path):
        self._dir = Path(root) / "bill-reader"

    def make_unavailable(self, unavailable: bool = True) -> None:
        flag = self._dir / "unavailable"
        if unavailable:
            self._dir.mkdir(parents=True, exist_ok=True)
            flag.touch()
        else:
            flag.unlink(missing_ok=True)

    def read(self, files):
        from .bill_files import check_bill_files
        from .bill_reading_prompt import parse_answer

        pages = check_bill_files(files)
        hashes = [hashlib.sha256(data).hexdigest() for _, data in files]
        self._dir.mkdir(parents=True, exist_ok=True)
        with (self._dir / "calls.jsonl").open("a", encoding="utf-8") as log:
            call = {"files": [{"content_type": t, "sha256": h} for (t, _), h in zip(files, hashes)], "pages": pages}
            log.write(json.dumps(call) + "\n")
        if (self._dir / "unavailable").exists():
            raise BillReaderUnavailable("throttled")
        answer = next((SEED_ANSWERS[h] for h in hashes if h in SEED_ANSWERS), UNKNOWN_BILL_ANSWER)
        return parse_answer(answer, input_tokens=1100 * pages, output_tokens=350, pages=pages)

    def calls(self) -> list[dict]:
        log = self._dir / "calls.jsonl"
        if not log.is_file():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]


class FakeScheduler:
    """Records the schedules it would create, in one JSON file under the fake directory.

    `failing = True` makes every call raise `ProviderError`, to try the "not in place" paths."""

    provider = "fake"

    def __init__(self, root: Path):
        self._file = Path(root) / "scheduler" / "schedules.json"
        self.failing = False

    def put(self, name, starts_at, ends_at, payload):
        check_schedule(name, starts_at, ends_at)
        self._check_working()
        held = self._read()
        held[name] = {
            "expression": SCHEDULE_EXPRESSION,
            "timezone": SCHEDULE_TIMEZONE,
            "starts_at": starts_at.isoformat(),
            "ends_at": ends_at.isoformat(),
            "payload": payload,
        }
        self._write(held)

    def delete(self, name):
        self._check_working()
        held = self._read()
        if held.pop(name, None) is not None:
            self._write(held)

    def schedules(self) -> dict[str, dict]:
        return self._read()

    def _check_working(self) -> None:
        if self.failing:
            raise ProviderError("the fake scheduler is set to fail")

    def _read(self) -> dict:
        return json.loads(self._file.read_text()) if self._file.exists() else {}

    def _write(self, held: dict) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(held, indent=1, sort_keys=True))


class FakePlaceSearch:
    """Answers from the fixed list in `fake_places.py`, by the start of any word of a place's name, in any
    case. Nothing leaves the process and nothing is remembered but the places tests made `refresh` fail."""

    provider = "fake"

    def __init__(self, root: Path):
        self._failing = Path(root) / "place-search" / "refresh-fails"

    def suggest(self, text, session, near_city=None):
        from . import PLACE_SUGGESTIONS, PlaceSuggestion, check_place_session
        from .fake_places import PLACES

        check_place_session(session)
        wanted = " ".join(text.lower().split())
        if not wanted:
            return []
        found = [place for place in PLACES if _word_starts(place.name.lower(), wanted)]
        if near_city:
            found.sort(key=lambda place: place.city.casefold() != near_city.strip().casefold())
        return [PlaceSuggestion(f"fake:{p.slug}", p.name, p.secondary, p.city) for p in found[:PLACE_SUGGESTIONS]]

    def details(self, place_ref, session):
        from . import PlaceDetails, check_place_session

        check_place_session(session)
        place = self._place(place_ref)
        return PlaceDetails(place.name, place.address, place.city, place.lat, place.lng, place_ref)

    def refresh(self, google_place_id):
        from . import PlaceNotFound, PlacePin

        place = self._place(google_place_id)
        if google_place_id in self._failing_refs():
            raise PlaceNotFound("the fake place was made to fail its refresh")
        return PlacePin(place.lat, place.lng)

    # --- for tests (#311's refresh job): make `refresh` of one place fail, and work again ---

    def fail_refresh(self, google_place_id: str) -> None:
        self._failing.parent.mkdir(parents=True, exist_ok=True)
        self._failing.write_text("\n".join(sorted(self._failing_refs() | {google_place_id})) + "\n", encoding="utf-8")

    def restore_refresh(self, google_place_id: str | None = None) -> None:
        """Make this place's refresh work again, or every place's when none is named."""
        remaining = set() if google_place_id is None else self._failing_refs() - {google_place_id}
        if self._failing.is_file():
            self._failing.write_text("".join(f"{ref}\n" for ref in sorted(remaining)), encoding="utf-8")

    def _failing_refs(self) -> set[str]:
        return set(self._failing.read_text(encoding="utf-8").split()) if self._failing.is_file() else set()

    @staticmethod
    def _place(ref):
        from . import PlaceNotFound
        from .fake_places import BY_REF

        place = BY_REF.get(ref)
        if place is None:
            raise PlaceNotFound("no such fake place")
        return place


def _word_starts(name: str, wanted: str) -> bool:
    """Whether `wanted` starts at the beginning of some word of `name` (a word starts after a non-letter or digit)."""
    return any(name.startswith(wanted, i) for i in range(len(name)) if i == 0 or not name[i - 1].isalnum())


class FakeHeadcountEstimator:
    """A deterministic second opinion for dev and tests: everyone attending plus half (rounded up) of
    those not yet answered. Each request's aggregates are kept in `headcount-estimator/calls.jsonl`;
    `make_unavailable()` makes it unavailable, as Bedrock is when throttled."""

    provider = "fake"

    def __init__(self, root: Path):
        self._dir = Path(root) / "headcount-estimator"

    def make_unavailable(self, unavailable: bool = True) -> None:
        flag = self._dir / "unavailable"
        if unavailable:
            self._dir.mkdir(parents=True, exist_ok=True)
            flag.touch()
        else:
            flag.unlink(missing_ok=True)

    def suggest(self, aggregates: dict, allow_fallback: bool = False):
        self._dir.mkdir(parents=True, exist_ok=True)
        with (self._dir / "calls.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"aggregates": aggregates, "allow_fallback": allow_fallback}) + "\n")
        if (self._dir / "unavailable").exists():
            return HeadcountUnavailable("throttled")
        attending = sum(b["attending"] for b in aggregates["buckets"])
        unanswered = sum(b["unanswered"] for b in aggregates["buckets"])
        return HeadcountSuggestion(
            attending + (unanswered + 1) // 2,
            f"Stand-in suggestion: {attending} attending, plus about half of the {unanswered} not yet answered.",
        )

    def calls(self) -> list[dict]:
        log = self._dir / "calls.jsonl"
        if not log.is_file():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line]
