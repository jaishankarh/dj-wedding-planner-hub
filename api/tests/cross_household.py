"""The cross-Household test catalogue (ADR-024: every endpoint proves another Household's data
can't be read or written through it; Spec 0.2, #155).

One `Entry` per Magic Link route, keyed by (METHOD, path template). An entry says how to aim the
request at a given Household's data (`aim`: path parameters and a JSON body built from a seed
Household and one of its Guests) and what the route answers when the caller's own link is aimed
at another Household's ids (`ids_refusal`; `None` for a route that takes no ids, which then must
simply answer about the caller's own link).

`test_cross_household.py` runs every entry with the caller's own link (it must work: the probe is
live), another Household's link, the caller's link plus another Household's ids, a revoked link
and no link, and checks that no data of the other Household comes back. It also fails when a
Magic Link route (listed in `route_policy.MAGIC_LINK` or taking `link_scope`) has no entry here.

Adding a Magic Link route (Spec 2.1 and later): add it to `route_policy.MAGIC_LINK`, give the
handler `Depends(link_scope)`, and add an entry below. Staff routes that reach Household data join
this catalogue when Spec 2.1/2.2 add the staff side of the runner.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from wedding_api.magic_links import NOT_FOUND_BODY
from wedding_api.route_policy import MAGIC_LINK, magic_link_routes
from wedding_api.seed_data import SeedGuest, SeedHousehold


@dataclass(frozen=True)
class Target:
    """The Household (and one of its Guests) a request is aimed at."""

    household: SeedHousehold
    guest: SeedGuest


@dataclass(frozen=True)
class Probe:
    path_params: dict = field(default_factory=dict)
    json: dict | None = None


@dataclass(frozen=True)
class Entry:
    method: str
    path: str
    aim: Callable[[Target], Probe] = lambda target: Probe()
    ok_status: int = 200  # the caller's own link, aimed at its own data
    ids_refusal: tuple[int, dict] | None = None  # the caller's link aimed at another Household's ids

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.path)


LINK_REFUSAL = (404, NOT_FOUND_BODY)  # missing, unknown and revoked links, for every route

CATALOGUE: dict[tuple[str, str], Entry] = {
    entry.key: entry
    for entry in [
        # Takes no ids: it can only ever answer about the caller's own link.
        Entry("GET", "/api/link"),
    ]
}


def uncovered_routes(app, catalogue: dict = CATALOGUE) -> list[str]:
    """Magic Link routes (listed or taking `link_scope`) with no catalogue entry, as "METHOD path"."""
    routes = set(MAGIC_LINK) | set(magic_link_routes(app))
    return sorted(f"{method} {path}" for method, path in routes if (method, path) not in catalogue)


def markers(target: Target) -> list[str]:
    """What would show that a response carries this Household's data: its ids and its people's details."""
    found = [str(target.household.id), target.household.family_name]
    for guest in target.household.guests:
        found += [str(guest.id), guest.name, guest.email, guest.phone]
    return found
