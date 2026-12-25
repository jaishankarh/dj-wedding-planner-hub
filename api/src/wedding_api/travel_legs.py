"""Travel Legs (Spec 4.3, #201): the journeys the RSVP asks a Guest about, derived and never stored.

    derive(home_city, cities, gateways) -> [Leg]   pure: `cities` of the dated Ceremonies the Guest
                                                   attends, in date order
    gateways_for(conn, city) -> [name]             the "Gateways for a city" provider
    set_gateway_provider(provider)                 Spec 6.1 (#33) supplies them; none until then

Home to the first city, between consecutive cities that differ, the last city home. Without a home
city the journeys from and to home aren't known, so there are none. A journey is split at a Gateway
of its destination city; the way home is split at the Gateway of the city it leaves, so it goes back
the same way. A part remembers the `whole` leg it came from, whose answer it takes until it has its
own. Answers are stored against a leg's `key` (direction, from, to, however they are typed).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import sqlalchemy as sa

OUTBOUND, BETWEEN, RETURN = "outbound", "between", "return"
DIRECTIONS = (OUTBOUND, BETWEEN, RETURN)


def place_key(name: str) -> str:
    return " ".join(name.split()).casefold()


@dataclass(frozen=True)
class Leg:
    direction: str
    origin: str
    destination: str
    whole: tuple[str, str] | None = None  # (from, to) before a Gateway split it

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.direction, place_key(self.origin), place_key(self.destination))

    @property
    def whole_key(self) -> tuple[str, str, str] | None:
        return Leg(self.direction, *self.whole).key if self.whole else None


def derive(home_city: str | None, cities: list[str], gateways: Callable[[str], list[str]]) -> list[Leg]:
    cities = [c for i, c in enumerate(cities) if i == 0 or place_key(c) != place_key(cities[i - 1])]  # one visit
    if not cities:
        return []
    home = home_city if home_city and home_city.strip() else None
    stops = [(OUTBOUND, home, cities[0])]
    stops += [(BETWEEN, a, b) for a, b in zip(cities, cities[1:])]
    stops += [(RETURN, cities[-1], home)]
    legs: list[Leg] = []
    for direction, origin, destination in stops:
        if origin is None or destination is None or place_key(origin) == place_key(destination):
            continue
        ends = {place_key(origin), place_key(destination)}
        at = gateways(origin if direction == RETURN else destination)
        if at and place_key(at[0]) not in ends:
            whole = (origin, destination)
            legs += [Leg(direction, origin, at[0], whole), Leg(direction, at[0], destination, whole)]
        else:
            legs.append(Leg(direction, origin, destination))
    return legs


def no_gateways(conn: sa.Connection, city: str) -> list[str]:
    return []


_provider: Callable[[sa.Connection, str], list[str]] = no_gateways


def set_gateway_provider(provider: Callable[[sa.Connection, str], list[str]]) -> None:
    global _provider
    _provider = provider


def gateways_for(conn: sa.Connection, city: str) -> list[str]:
    return _provider(conn, city)
