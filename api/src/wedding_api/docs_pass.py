"""The Docs Pass: a 15-minute, HMAC-signed cookie for the docs site (ADR-028).

It carries only an opaque user id, the docs area (`manuals` or `all`) and an
expiry, plus the environment so a production pass can't be shown to staging.

Format (shared with the edge function, `docs-site/edge/edge.js`; both sides are
tested against the same vectors, `docs-site/edge/vectors.json`):

    v1.<base64url(JSON {"u": user id, "a": area, "e": expiry seconds, "n": environment})>.<base64url(HMAC-SHA256)>

where the HMAC is over the text before the last dot and keyed by the Docs Pass key.

`docs_area` is the one place the area is decided: `all` for holders of
View Developer Docs (the Super Admin among them) (Spec 1.1, #84), else `manuals`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

PASS_LIFE_SECONDS = 15 * 60
VERSION = "v1"
AREAS = ("manuals", "all")


def docs_area(permissions: Iterable[str]) -> str:
    """The docs a User may read: `all` for anyone who holds View Developer Docs, else the manuals.
    Pass the User's effective Permissions (`Access.effective_permissions`); the Super Admin holds every
    Permission, so needs no special case here."""
    return "all" if "view_developer_docs" in permissions else "manuals"


def cookie_name(environment: str) -> str:
    return f"__Secure-docs-pass-{environment}"


@dataclass(frozen=True)
class Claims:
    user: str
    area: str
    expires: int


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _mac(key: str, text: str) -> str:
    return _b64(hmac.new(key.encode(), text.encode(), hashlib.sha256).digest())


def sign(user: str, area: str, expires: int, key: str, environment: str) -> str:
    if area not in AREAS:
        raise ValueError(f"unknown docs area {area!r}")
    payload = _b64(json.dumps({"u": user, "a": area, "e": expires, "n": environment}, separators=(",", ":")).encode())
    body = f"{VERSION}.{payload}"
    return f"{body}.{_mac(key, body)}"


def decode_payload(value: str) -> dict:
    """The claims without checking the signature (tests only)."""
    return json.loads(_unb64(value.split(".")[1]))


def verify(value: str, keys: list[str], environment: str, now: float) -> Claims | None:
    """The claims of a valid, unexpired pass for this environment, else None. Any key may have signed it."""
    try:
        version, payload, mac = value.split(".")
        if version != VERSION:
            return None
        body = f"{version}.{payload}"
        if not any(hmac.compare_digest(mac, _mac(key, body)) for key in keys):
            return None
        claims = json.loads(_unb64(payload))
        if claims["n"] != environment or claims["a"] not in AREAS or not isinstance(claims["e"], int) or now >= claims["e"]:
            return None
        return Claims(str(claims["u"]), claims["a"], claims["e"])
    except (ValueError, KeyError, TypeError):
        return None


def wanted_page(wanted: str | None, docs_origin: str) -> str:
    """Where to send the reader: a path on the docs host, or a full URL on exactly the docs host.

    Anything else (another host, another scheme, userinfo, a relative path, control
    characters) goes to the docs root. The fragment is dropped.
    """
    root = docs_origin + "/"
    if not wanted or any(ord(c) < 0x20 or ord(c) == 0x7F or c == "\\" for c in wanted):
        return root
    if wanted.startswith("/") and not wanted.startswith("//"):
        path_query = wanted.split("#", 1)[0]
        return docs_origin + path_query
    parts = urlsplit(wanted)
    docs = urlsplit(docs_origin)
    if (parts.scheme, parts.netloc) == (docs.scheme, docs.netloc) and parts.path.startswith("/"):
        return docs_origin + parts.path + (f"?{parts.query}" if parts.query else "")
    return root
