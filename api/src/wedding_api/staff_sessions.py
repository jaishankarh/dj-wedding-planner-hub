"""Staff sessions: server-side, hashed, absolute 30-day life.

A token is 256 random bits; only its SHA-256 hash is stored. A session lasts
exactly 30 days from sign-in and is never extended. Resolving a token reads the
User from the database on every request and refuses inactive Users, so
deactivation (and later Role changes) take effect on the next request.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import sqlalchemy as sa

SESSION_LIFE = timedelta(days=30)
LAST_SEEN_EVERY = timedelta(minutes=15)


@dataclass(frozen=True)
class SignedInUser:
    id: uuid.UUID
    name: str
    email: str
    role: str
    session_id: uuid.UUID


def device_label(user_agent: str | None) -> str:
    """A coarse, plain label such as "Chrome on Android"; never the raw user agent."""
    ua = user_agent or ""
    browser = next(
        (name for name, pattern in (("Edge", r"Edg/"), ("Firefox", r"Firefox/"), ("Chrome", r"Chrome/|CriOS/"), ("Safari", r"Safari/")) if re.search(pattern, ua)),
        "Browser",
    )
    system = next(
        (name for name, pattern in (("Android", "Android"), ("iPhone", "iPhone|iPad"), ("Windows", "Windows"), ("Mac", "Macintosh"), ("Linux", "Linux")) if re.search(pattern, ua)),
        "unknown device",
    )
    return f"{browser} on {system}"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Sessions:
    def __init__(self, engine: sa.Engine, clock: Callable[[], datetime]):
        self._engine = engine
        self._clock = clock

    def start(self, user_id: uuid.UUID, device: str) -> tuple[str, datetime]:
        """A new session; returns the token (shown once) and when it expires."""
        now = self._clock()
        token = secrets.token_urlsafe(32)
        expires = now + SESSION_LIFE
        with self._engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO sessions (id, user_id, token_hash, device_label, created_at, last_seen_at, expires_at)"
                    " VALUES (:id, :u, :h, :d, :now, :now, :exp)"
                ),
                {"id": uuid.uuid4(), "u": user_id, "h": hash_token(token), "d": device, "now": now, "exp": expires},
            )
        return token, expires

    def resolve(self, token: str | None) -> SignedInUser | None:
        if not token:
            return None
        now = self._clock()
        with self._engine.begin() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT s.id AS session_id, s.last_seen_at, u.id, u.name, u.email, u.role"
                    " FROM sessions s JOIN users u ON u.id = s.user_id"
                    " WHERE s.token_hash = :h AND s.ended_at IS NULL AND s.expires_at > :now AND u.active"
                ),
                {"h": hash_token(token), "now": now},
            ).one_or_none()
            if row is None:
                return None
            if now - row.last_seen_at >= LAST_SEEN_EVERY:
                conn.execute(sa.text("UPDATE sessions SET last_seen_at = :now WHERE id = :id"), {"now": now, "id": row.session_id})
        return SignedInUser(row.id, row.name, row.email, row.role, row.session_id)

    def end(self, session_id: uuid.UUID, reason: str = "signed-out") -> None:
        with self._engine.begin() as conn:
            conn.execute(
                sa.text("UPDATE sessions SET ended_at = :now, ended_reason = :r WHERE id = :id AND ended_at IS NULL"),
                {"now": self._clock(), "r": reason, "id": session_id},
            )
