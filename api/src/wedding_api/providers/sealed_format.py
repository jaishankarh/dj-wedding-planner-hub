"""The sealed bytes format both sealed data providers share (Spec 0.2, #158).

    b"WS1" | wrapped key length (2 bytes, big-endian) | wrapped data key | nonce (12) | AES-256-GCM ciphertext and tag

A fresh 256-bit data key seals each plaintext. The data key is stored only wrapped by the
purpose's key (KMS in staging and production, a local key in the fake). The binding,
`{"purpose": <purpose>, **context}`, is the KMS encryption context and, as canonical JSON,
the GCM associated data, so another purpose or context can't open the bytes.
"""

from __future__ import annotations

import json
import os
import struct
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import SealRefused, check_context, check_purpose

MAGIC = b"WS1"
NONCE_BYTES = 12


def binding(purpose: str, context: dict[str, str]) -> dict[str, str]:
    """The encryption context: the purpose plus the caller's context. Checks both."""
    check_purpose(purpose)
    check_context(context)
    return {"purpose": purpose, **context}


def associated_data(bound: dict[str, str]) -> bytes:
    return MAGIC + json.dumps(bound, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class Parts:
    wrapped_key: bytes
    nonce: bytes
    ciphertext: bytes


def pack(wrapped_key: bytes, data_key: bytes, plaintext: bytes, bound: dict[str, str]) -> bytes:
    nonce = os.urandom(NONCE_BYTES)
    ciphertext = AESGCM(data_key).encrypt(nonce, plaintext, associated_data(bound))
    return MAGIC + struct.pack(">H", len(wrapped_key)) + wrapped_key + nonce + ciphertext


def unpack(sealed: bytes) -> Parts:
    header = len(MAGIC) + 2
    if len(sealed) < header or not sealed.startswith(MAGIC):
        raise SealRefused("not sealed data")
    (length,) = struct.unpack(">H", sealed[len(MAGIC):header])
    body = sealed[header:]
    if length == 0 or len(body) < length + NONCE_BYTES + 16:
        raise SealRefused("not sealed data")
    return Parts(body[:length], body[length:length + NONCE_BYTES], body[length + NONCE_BYTES:])


def decrypt(parts: Parts, data_key: bytes, bound: dict[str, str]) -> bytes:
    try:
        return AESGCM(data_key).decrypt(parts.nonce, parts.ciphertext, associated_data(bound))
    except (InvalidTag, ValueError):
        raise SealRefused("sealed data did not open") from None
