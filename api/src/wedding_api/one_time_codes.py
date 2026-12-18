"""One-Time Codes (ADR-024: one module for every code).

A code is 6 digits for a *purpose* and an opaque *subject*; this module knows
nothing about who the subject is. Rules:

- valid 10 minutes, single use, at most 5 wrong tries (the 5th kills it);
- issuing a new code for the same subject voids the earlier ones;
- only an HMAC of the digits is stored, keyed by a server secret;
- request rate limits per address and per client address live in the database.

Time comes from an injected clock so expiries are testable. Expired rows are
deleted whenever a new code is written, so no scheduled job is needed.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import sqlalchemy as sa

CODE_LIFE = timedelta(minutes=10)
MAX_TRIES = 5
RATE_WINDOW = timedelta(hours=1)
REQUESTS_PER_ADDRESS = 5
REQUESTS_PER_CLIENT = 30
KEEP_EXPIRED_FOR = timedelta(hours=1)  # so "expired" can still be told apart from "wrong"

OK, WRONG, EXPIRED, USED, REPLACED, LOCKED = "ok", "wrong", "expired", "used", "replaced", "locked"


class OneTimeCodes:
    def __init__(
        self,
        engine: sa.Engine,
        key: str,
        clock: Callable[[], datetime],
        requests_per_address: int = REQUESTS_PER_ADDRESS,
        requests_per_client: int = REQUESTS_PER_CLIENT,
    ):
        self._engine = engine
        self._key = key.encode()
        self._clock = clock
        self._limits = {"address": requests_per_address, "client": requests_per_client}

    def _hash(self, *parts: str) -> str:
        return hmac.new(self._key, "\n".join(parts).encode(), hashlib.sha256).hexdigest()

    def allow_request(self, address: str, client_address: str) -> bool:
        """Record one code request and say whether both limits still allow it."""
        now = self._clock()
        keys = {"address": self._hash("address", address), "client": self._hash("client", client_address)}
        with self._engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM code_request_hits WHERE hit_at < :old"), {"old": now - RATE_WINDOW})
            allowed = True
            for scope, key_hash in keys.items():
                conn.execute(
                    sa.text("INSERT INTO code_request_hits (scope, key_hash, hit_at) VALUES (:s, :k, :t)"),
                    {"s": scope, "k": key_hash, "t": now},
                )
                count = conn.execute(
                    sa.text("SELECT count(*) FROM code_request_hits WHERE scope = :s AND key_hash = :k"),
                    {"s": scope, "k": key_hash},
                ).scalar_one()
                if count > self._limits[scope]:
                    allowed = False
        return allowed

    def issue(self, purpose: str, subject: str) -> str:
        """A new code for the subject; every earlier one stops working."""
        now = self._clock()
        code = f"{secrets.randbelow(10**6):06d}"
        with self._engine.begin() as conn:
            conn.execute(
                sa.text("DELETE FROM one_time_codes WHERE expires_at < :old"), {"old": now - KEEP_EXPIRED_FOR}
            )
            conn.execute(
                sa.text(
                    "UPDATE one_time_codes SET voided_at = :now"
                    " WHERE purpose = :p AND subject = :s AND voided_at IS NULL"
                ),
                {"now": now, "p": purpose, "s": subject},
            )
            conn.execute(
                sa.text(
                    "INSERT INTO one_time_codes (id, purpose, subject, code_hash, created_at, expires_at)"
                    " VALUES (:id, :p, :s, :h, :now, :exp)"
                ),
                {
                    "id": uuid.uuid4(),
                    "p": purpose,
                    "s": subject,
                    "h": self._hash(purpose, subject, code),
                    "now": now,
                    "exp": now + CODE_LIFE,
                },
            )
        return code

    def verify(self, purpose: str, subject: str, code: str) -> str:
        """`OK` (the code is now used up) or the reason it was refused."""
        now = self._clock()
        digest = self._hash(purpose, subject, code)
        with self._engine.begin() as conn:
            rows = conn.execute(
                sa.text(
                    "SELECT id, code_hash, tries, used_at, voided_at, expires_at FROM one_time_codes"
                    " WHERE purpose = :p AND subject = :s ORDER BY created_at DESC FOR UPDATE"
                ),
                {"p": purpose, "s": subject},
            ).all()
            match = next((r for r in rows if hmac.compare_digest(r.code_hash, digest)), None)
            if match is not None:
                if match.used_at is not None:
                    return USED
                if match.voided_at is not None:
                    return REPLACED
                if match.tries >= MAX_TRIES:
                    return LOCKED
                if match.expires_at <= now:
                    return EXPIRED
                conn.execute(sa.text("UPDATE one_time_codes SET used_at = :now WHERE id = :id"), {"now": now, "id": match.id})
                return OK
            live = rows[0] if rows and rows[0].voided_at is None and rows[0].used_at is None else None
            if live is None:
                return WRONG
            if live.tries >= MAX_TRIES:
                return LOCKED
            if live.expires_at <= now:
                return EXPIRED
            conn.execute(sa.text("UPDATE one_time_codes SET tries = tries + 1 WHERE id = :id"), {"id": live.id})
            return WRONG
