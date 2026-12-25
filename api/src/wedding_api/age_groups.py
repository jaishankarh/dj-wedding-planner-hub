"""Age Group (Spec 2.1, #140): worked out on every read, never stored.

    age_on(birth_date, stated_age, on)                  whole years on a date, or None for neither
    age_group(edges, birth_date, stated_age, on)        "infant" | "child" | "teen" | "adult"
    first_ceremony_date(conn, today)                    the reference date

A stated age is the Guest's age on the reference date. A Guest with neither is an Adult, unless they were
a minor whose age was erased with their guardian consent (`erased_minor`, Spec 4.1): then a Child. The band
edges come from Spec 1.2's settings (`planning_settings.bands`). The reference date is the first
live Ceremony's date (Spec 3.1's `ceremonies.first_ceremony_date`); with no dated Ceremony (none yet, or
every one Date to be announced) it is today.
"""

from __future__ import annotations

from datetime import date

from . import ceremonies
from .planning_settings import group_for


def first_ceremony_date(conn, today: date) -> date:
    """The one place the reference date comes from: C, the earliest date among live Ceremonies (Spec 3.1's
    public reader), or today while there are none or every one is Date to be announced."""
    first = ceremonies.first_ceremony_date(conn)
    return first if first is not None else today


def age_on(birth_date: date | None, stated_age: int | None, on: date) -> int | None:
    if stated_age is not None:
        return stated_age
    if birth_date is None:
        return None
    years = on.year - birth_date.year - ((on.month, on.day) < (birth_date.month, birth_date.day))
    return max(years, 0)


def age_group(edges: dict, birth_date: date | None, stated_age: int | None, on: date, erased_minor: bool = False) -> str:
    age = age_on(birth_date, stated_age, on)
    if age is None:
        return "child" if erased_minor else "adult"
    return group_for(edges, age)
