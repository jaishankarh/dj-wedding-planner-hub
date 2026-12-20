"""A Household's Home location (Spec 2.1, #136): a pure parser, with no network call.

    parse_home_location("12.971599, 77.594566")                         -> (12.971599, 77.594566)
    parse_home_location("https://www.google.com/maps/@12.97,77.59,15z") -> (12.97, 77.59)
    parse_home_location({"lat": 12.97, "lng": 77.59})                   -> (12.97, 77.59)

Takes what an Admin pastes, a Google Maps long link or typed "latitude, longitude", or a pin as
numbers (what Spec 6.1's place search will pass), and returns (lat, lng) rounded to 6 decimal
places (about 10 cm). In a link a place's pin (`!3d<lat>!4d<lng>`) wins, then a `q=`, `query=`,
`ll=`, `destination=` or `center=` parameter, then the map's centre (`@<lat>,<lng>`).

Short links (`maps.app.goo.gl/…`, `goo.gl/…`) hide the coordinates behind a redirect; reading one
would mean fetching it, which this never does (no Google call before Spec 6.1), so they are refused
with `maps_short_link` and the screen asks for the long link or the coordinates.

Raises `InvalidLocation(code)`: `maps_short_link`, `invalid_location` (no coordinates found) or
`location_out_of_range` (latitude beyond ±90 or longitude beyond ±180). Never carries the value:
a location is personal data, like an address, and is never logged (ADR-021).
"""

from __future__ import annotations

import math
import re
from urllib.parse import unquote_plus

INPUT_MAX = 2000
PLACES = 6

_NUM = r"([-+]?\d{1,3}(?:\.\d+)?)"
_TYPED = re.compile(rf"^{_NUM}\s*(?:,|\s)\s*{_NUM}$")
_SHORT_LINK = re.compile(r"^(?:https?://)?(?:www\.)?(?:maps\.app\.goo\.gl|goo\.gl|g\.co)(?:/|$)", re.IGNORECASE)
_IN_LINK = (
    re.compile(rf"!3d{_NUM}!4d{_NUM}"),
    re.compile(rf"[?&](?:q|query|ll|destination|center)={_NUM}\s*,\s*{_NUM}(?:$|[&#,\s])"),
    re.compile(rf"@{_NUM},{_NUM}"),
)


class InvalidLocation(ValueError):
    """One code, e.g. "maps_short_link". Never carries the value."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def parse_home_location(raw) -> tuple[float, float]:
    if isinstance(raw, dict):
        return _pin(raw.get("lat"), raw.get("lng"))
    if not isinstance(raw, str) or not raw.strip() or len(raw) > INPUT_MAX:
        raise InvalidLocation("invalid_location")
    text = raw.strip()
    if _SHORT_LINK.match(text):
        raise InvalidLocation("maps_short_link")
    typed = _TYPED.match(text)
    if typed:
        return _pin(typed.group(1), typed.group(2))
    link = unquote_plus(text)
    for pattern in _IN_LINK:
        found = pattern.search(link)
        if found:
            return _pin(found.group(1), found.group(2))
    raise InvalidLocation("invalid_location")


def _pin(lat, lng) -> tuple[float, float]:
    numbers = []
    for value in (lat, lng):
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise InvalidLocation("invalid_location")
        try:
            number = float(value)
        except ValueError:
            raise InvalidLocation("invalid_location") from None
        if not math.isfinite(number):
            raise InvalidLocation("invalid_location")
        numbers.append(number)
    lat_n, lng_n = numbers
    if not (-90 <= lat_n <= 90 and -180 <= lng_n <= 180):
        raise InvalidLocation("location_out_of_range")
    return round(lat_n, PLACES) + 0.0, round(lng_n, PLACES) + 0.0
