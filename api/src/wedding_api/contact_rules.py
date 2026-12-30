"""Which Contact can be written to, defined once, for Python and for SQL (`c` is the `contacts` alias).
Callers add what is theirs: the Household's link not removed, whose the Contact is, which Channels.

An email address carries Email and a phone carries its messaging apps, so a phone with none can't be
written to; a postal address carries no Personal Channel. An address SES reported (`bounce_state`:
bouncing, complained or unsubscribed) is a separate question, asked by Bulk Run, Auto-Reply and left
to reach. Personal sends don't ask it: the sender may still write from their own app."""

from __future__ import annotations


def channels(kind: str, apps: list[str]) -> tuple[str, ...]:
    """The Personal Channels a Contact carries."""
    if kind == "email":
        return ("email",)
    return tuple(apps) if kind == "phone" else ()


def writable(contact: dict) -> bool:
    return bool(channels(contact["kind"], contact["apps"]))


def bounced(bounce_state: str | None) -> bool:
    """None is an address that is no Contact."""
    return bounce_state not in (None, "none")


def writable_sql(c: str = "c") -> str:
    return f"({c}.kind = 'email' OR {c}.kind = 'phone' AND cardinality({c}.apps) > 0)"


def carries_sql(channel: str, c: str = "c") -> str:
    """`channel` is SQL: a column or a bound parameter."""
    return f"({c}.kind = 'email' AND {channel} = 'email' OR {c}.kind = 'phone' AND {channel} = ANY({c}.apps))"


def bounced_sql(c: str = "c") -> str:
    return f"{c}.bounce_state <> 'none'"


# `channels` in SQL: one row for each Channel of `c`.
CHANNEL_SQL = "CASE WHEN c.kind = 'email' THEN 'email' ELSE app END"
CHANNEL_JOIN_SQL = "LEFT JOIN LATERAL unnest(c.apps) app ON c.kind = 'phone'"
