"""Builds each place search implementation for the contract suite (Spec 6.1, #301).

The fake is reached the way the app reaches it (the registry inside a dev app). The Google adapter runs
against `StubPlaces`, a stand-in for Places API (New) Autocomplete and Place Details that answers from the
fake's own list of places, in Google's JSON shapes, and records each request."""

from __future__ import annotations

import json

from wedding_api.app import create_app
from wedding_api.providers.fake_places import PLACES
from wedding_api.providers.google_places import GooglePlaceSearch
from wedding_api.settings import load_settings

KEY = "test-maps-key"
_BY_ID = {f"ChIJ{p.slug}": p for p in PLACES}


class StubPlaces:
    """The injected HTTP client: records each request and answers like Google (or refuses)."""

    def __init__(self, status: int = 200, answer=None, error_status: str | None = None):
        self.requests: list[dict] = []
        self.status, self.answer, self.error_status = status, answer, error_status

    def request(self, method, url, headers, body=None):
        self.requests.append({"method": method, "url": url, "headers": dict(headers), "body": json.loads(json.dumps(body))})
        if self.status != 200:
            return self.status, {"error": {"status": self.error_status, "message": "stub refusal: secret text"}}
        if self.answer is not None:
            return 200, self.answer
        if method == "POST" and url.endswith("/places:autocomplete"):
            text = body["input"].lower()
            hits = [
                p for p in PLACES
                if any(p.name.lower().startswith(text, i) for i in range(len(p.name)) if i == 0 or not p.name[i - 1].isalnum())
            ]
            return 200, {"suggestions": [
                {"placePrediction": {
                    "placeId": f"ChIJ{p.slug}", "text": {"text": f"{p.name}, {p.secondary}"},
                    "structuredFormat": {"mainText": {"text": p.name}, "secondaryText": {"text": p.secondary}},
                }} for p in hits
            ]}
        place = _BY_ID.get(url.split("/v1/places/")[1].split("?")[0])
        if place is None:
            return 404, {"error": {"status": "NOT_FOUND"}}
        return 200, {
            "id": f"ChIJ{place.slug}", "displayName": {"text": place.name}, "formattedAddress": place.address,
            "location": {"latitude": place.lat, "longitude": place.lng},
            "addressComponents": [
                {"longText": "Somewhere Road", "types": ["route"]},
                {"longText": place.city, "types": ["locality", "political"]},
            ],
        }


def build(choice: str, tmp_path, http: StubPlaces | None = None):
    if choice == "fake":
        settings = load_settings({"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path)})
        return create_app(settings).state.providers.place_search
    if choice == "google":
        return GooglePlaceSearch(KEY, http or StubPlaces())
    raise ValueError(choice)
