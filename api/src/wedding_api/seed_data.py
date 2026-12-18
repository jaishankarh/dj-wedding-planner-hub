"""Invented, fixed identities for the seed wedding. Never real people.

`KNOWN_SEED_STAFF` is exported for tests: the log-scrubbing test (ADR-021) looks
for this person's details and must never find them in a log line. Dev emails use
the reserved `.invalid` top-level domain, which can never be a real address.
"""

from __future__ import annotations

import uuid

SEED_NAMESPACE = uuid.UUID("5d0b9a1e-3c52-4b7e-9a57-0d2f6c8e1a40")

KNOWN_SEED_STAFF = {
    "key": "super-admin",
    "name": "Meera Seedwell",
    "email": "meera.seedwell@seed.invalid",
    "role": "super_admin",
}


def staff_id(key: str) -> uuid.UUID:
    """Deterministic id for a seeded staff person, so later seeds can refer to them."""
    return uuid.uuid5(SEED_NAMESPACE, f"staff:{key}")
