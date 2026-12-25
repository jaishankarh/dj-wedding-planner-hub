"""What an AI model may see of a Ceremony's Guests, and nothing else (Spec 6c.1, #310; ADR-018).

    aggregates(guests, kind, include_infants, city=..., days_to_ceremony=..., days_to_rsvp_deadline=...)

Pure functions. The result is counts in **buckets** of Guests who share a Side, whether they are local
to the Ceremony's city and how their Household answered for other Ceremonies. A bucket's id is random,
made for the one request. No Household or Guest id, name, Contact, address, city, Health Note or free
text has a way in: `HEADCOUNT_AI_FIELDS` lists every field that may be sent, and `allow_listed` drops
anything else. Adding an input means adding it there deliberately (and reviewing ADR-018 §3).
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable

from .households import DIETS, FOOD_NEEDS
from .headcounts import SIDES, Invitee, is_local, leaves_infants_out
from .planning_settings import AGE_GROUPS

_COUNTS = {"diet": DIETS, "food_need": FOOD_NEEDS, "age_group": AGE_GROUPS}

# Every field that may be sent to a model, as dotted paths (a list's items share their list's path).
HEADCOUNT_AI_FIELDS = frozenset(
    {
        "days_to_ceremony",  # from today; null while the Ceremony has no date
        "days_to_rsvp_deadline",
        "buckets",
        "buckets.bucket",  # an id made for this request only
        "buckets.side",
        "buckets.local",
        "buckets.elsewhere",  # "attending" | "not_attending" | "mixed" | "none"
        "buckets.invited",
        "buckets.attending",
        "buckets.not_attending",
        "buckets.unanswered",
        "buckets.diet",
        *(f"buckets.diet.{value}" for value in DIETS),
        "buckets.food_need",
        *(f"buckets.food_need.{value}" for value in FOOD_NEEDS),
        "buckets.age_group",
        *(f"buckets.age_group.{value}" for value in AGE_GROUPS),
    }
)
assert len(SIDES) == 2  # "buckets.side" is one of these two


def allow_listed(value, path: str = ""):
    """`value` with every field that isn't in HEADCOUNT_AI_FIELDS dropped."""
    if isinstance(value, dict):
        kept = {}
        for key, child in value.items():
            name = f"{path}{key}"
            if name in HEADCOUNT_AI_FIELDS:
                kept[key] = allow_listed(child, f"{name}.")
        return kept
    if isinstance(value, list):
        return [allow_listed(child, path) for child in value]
    return value


def _elsewhere(answers: frozenset[str]) -> str:
    return next(iter(answers)) if len(answers) == 1 else "mixed" if answers else "none"


def unfiltered(guests: Iterable[Invitee], *, city: str, days_to_ceremony, days_to_rsvp_deadline) -> dict:
    """The aggregates before the allow-list; only `aggregates` sends anything."""
    grouped: dict[tuple, list[Invitee]] = {}
    for g in guests:
        grouped.setdefault((g.side, is_local(g, city), _elsewhere(g.elsewhere)), []).append(g)
    buckets = []
    for (side, local, elsewhere), members in sorted(grouped.items()):
        values = {
            "diet": [g.diet for g in members],
            "food_need": [need for g in members for need in g.food_needs],
            "age_group": [g.age_group for g in members],
        }
        buckets.append(
            {
                "bucket": secrets.token_hex(4),
                "side": side,
                "local": local,
                "elsewhere": elsewhere,
                "invited": len(members),
                "attending": sum(g.answer == "attending" for g in members),
                "not_attending": sum(g.answer == "not_attending" for g in members),
                "unanswered": sum(g.answer is None for g in members),
                **{name: {key: values[name].count(key) for key in keys} for name, keys in _COUNTS.items()},
            }
        )
    return {"days_to_ceremony": days_to_ceremony, "days_to_rsvp_deadline": days_to_rsvp_deadline, "buckets": buckets}


def aggregates(
    guests: Iterable[Invitee], kind: str, include_infants: bool, *, city: str, days_to_ceremony, days_to_rsvp_deadline
) -> dict:
    """What is sent for one Item: the Guests it counts (and those of them who declined)."""
    if leaves_infants_out(kind, include_infants):
        guests = [g for g in guests if g.age_group != "infant"]
    return allow_listed(
        unfiltered(guests, city=city, days_to_ceremony=days_to_ceremony, days_to_rsvp_deadline=days_to_rsvp_deadline)
    )
