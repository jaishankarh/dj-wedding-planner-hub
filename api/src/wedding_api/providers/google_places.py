"""Google Places adapter (Spec 6.1, #301): Places API (New) Autocomplete and Place Details.

India only (`includedRegionCodes` and `regionCode` `in`), English names, one **session token** per search
(its autocomplete calls and the details call that ends it share it, so Google bills the session once), and
a **field mask** on every call so only the fields we use are returned (and billed). The key travels in the
`X-Goog-Api-Key` header, never in a URL. Search sends only the typed text and the token: no Guest or
Household identity (ADR-015).

The HTTP client is injected, so tests run against a stub; `build_google_place_search` makes the real one.
While the key is the stack's placeholder `unset`, `NotSetUpPlaceSearch` fails every call with
`PlaceSearchUnavailable("not_set_up")`, so the API starts. Nothing here logs the key, the text, a result
or an answer: failures carry a code and, for a refusal, the HTTP status, nothing else.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Protocol

from . import (
    PLACE_SUGGESTIONS,
    PlaceDetails,
    PlaceNotFound,
    PlacePin,
    PlaceSearchUnavailable,
    PlaceSuggestion,
    check_place_session,
)

NOT_SET_UP = "unset"  # the stack's placeholder GOOGLE_MAPS_KEY until the Google Maps Platform setup is done
AUTOCOMPLETE_URL = "https://places.googleapis.com/v1/places:autocomplete"
DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
AUTOCOMPLETE_MASK = "suggestions.placePrediction.placeId,suggestions.placePrediction.structuredFormat"
DETAILS_MASK = "id,displayName,formattedAddress,location,addressComponents"
REFRESH_MASK = "id,location"
MAX_TEXT = 200
TIMEOUT_SECONDS = 15
_PLACE_ID = re.compile(r"[A-Za-z0-9_-]{1,300}")
_CITY_LEVELS = ("locality", "administrative_area_level_3", "administrative_area_level_2")


class Http(Protocol):
    def request(self, method: str, url: str, headers: dict[str, str], body: dict | None = None) -> tuple[int, dict | None]:
        """One call; (status, parsed JSON body or None). Raises OSError when unreachable."""
        ...


class UrllibHttp:
    """The real HTTP client: the standard library, JSON in and out, a short timeout."""

    def request(self, method, url, headers, body=None):
        data = json.dumps(body).encode() if body is not None else None
        call = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(call, timeout=TIMEOUT_SECONDS) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read() or b"null")
            except ValueError:
                return error.code, None
        except ValueError:
            return 200, None  # an answer that isn't JSON: treated as an unexpected shape


class GooglePlaceSearch:
    provider = "google"

    def __init__(self, key: str, http: Http):
        self._key = key
        self._http = http

    def suggest(self, text, session, near_city=None):
        check_place_session(session)
        text = " ".join(text.split())[:MAX_TEXT]
        if not text:
            return []
        body = {"input": text, "sessionToken": session, "includedRegionCodes": ["in"], "regionCode": "in", "languageCode": "en"}
        answer = self._call("POST", AUTOCOMPLETE_URL, AUTOCOMPLETE_MASK, body)
        try:
            found = []
            for item in answer.get("suggestions", []):
                prediction = item.get("placePrediction")
                if prediction is None:  # a query prediction: not a place
                    continue
                structured = prediction["structuredFormat"]
                found.append(PlaceSuggestion(
                    prediction["placeId"], structured["mainText"]["text"], structured.get("secondaryText", {}).get("text", ""), None
                ))
        except (KeyError, TypeError, AttributeError):
            raise PlaceSearchUnavailable("bad_answer") from None
        if near_city:
            wanted = near_city.strip().casefold()
            found.sort(key=lambda s: wanted not in s.secondary.casefold())
        return found[:PLACE_SUGGESTIONS]

    def details(self, place_ref, session):
        check_place_session(session)
        url = DETAILS_URL.format(place_id=self._place_id(place_ref)) + "?" + urllib.parse.urlencode({"sessionToken": session, "languageCode": "en"})
        answer = self._call("GET", url, DETAILS_MASK, None, not_found=True)
        try:
            return PlaceDetails(
                name=answer["displayName"]["text"], address=answer.get("formattedAddress", ""),
                city=_city(answer.get("addressComponents", [])),
                lat=float(answer["location"]["latitude"]), lng=float(answer["location"]["longitude"]),
                google_place_id=answer["id"],
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            raise PlaceSearchUnavailable("bad_answer") from None

    def refresh(self, google_place_id):
        answer = self._call("GET", DETAILS_URL.format(place_id=self._place_id(google_place_id)), REFRESH_MASK, None, not_found=True)
        try:
            return PlacePin(float(answer["location"]["latitude"]), float(answer["location"]["longitude"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise PlaceSearchUnavailable("bad_answer") from None

    @staticmethod
    def _place_id(place_ref: str) -> str:
        if not isinstance(place_ref, str) or not _PLACE_ID.fullmatch(place_ref):
            raise PlaceNotFound("not a Google place ID")  # never put anything else into the address called
        return place_ref

    def _call(self, method, url, mask, body, not_found=False) -> dict:
        headers = {"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": mask}
        if body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
        try:
            status, answer = self._http.request(method, url, headers, body)
        except OSError:
            raise PlaceSearchUnavailable("unreachable") from None
        error_status = ((answer or {}).get("error") or {}).get("status") if isinstance(answer, dict) else None
        if status == 404 and not_found:
            raise PlaceNotFound("Google has no such place")
        if status == 429 or error_status == "RESOURCE_EXHAUSTED":
            raise PlaceSearchUnavailable("quota")
        if status != 200:
            raise PlaceSearchUnavailable("refused", status)
        if not isinstance(answer, dict):
            raise PlaceSearchUnavailable("bad_answer")
        return answer


def _city(components: list) -> str | None:
    """The locality, else the third, else the second administrative level."""
    for level in _CITY_LEVELS:
        for component in components:
            if level in component.get("types", ()) and component.get("longText"):
                return component["longText"]
    return None


class NotSetUpPlaceSearch:
    """While GOOGLE_MAPS_KEY is the stack's placeholder: every call fails, so the API starts and place
    search says it is unavailable until someone does the Google Maps Platform setup."""

    provider = "google"

    def suggest(self, text, session, near_city=None):
        raise PlaceSearchUnavailable("not_set_up")

    def details(self, place_ref, session):
        raise PlaceSearchUnavailable("not_set_up")

    def refresh(self, google_place_id):
        raise PlaceSearchUnavailable("not_set_up")


def build_google_place_search(key: str):
    """The real adapter, or the not-set-up one for the stack's placeholder key. Needs no network."""
    return NotSetUpPlaceSearch() if key == NOT_SET_UP else GooglePlaceSearch(key, UrllibHttp())
