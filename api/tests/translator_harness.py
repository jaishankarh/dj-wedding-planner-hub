"""Builds each translator implementation for the translator contract suite (Spec 4.2).

The fake is reached the way the app reaches it (the registry inside a dev app). The Google adapter runs
against `StubGoogle`, a stand-in for Cloud Translation v3 `translateText` that behaves as the real one
does with HTML: it translates around `translate="no"` spans and returns HTML with entities."""

from __future__ import annotations

import html
import json
import re

from wedding_api.app import create_app
from wedding_api.providers.google import GoogleTranslator
from wedding_api.settings import load_settings

MARKS = {"kn": "ಕ", "ta": "த", "hi": "ह"}


class StubGoogle:
    """The injected HTTP client: records each request and answers like Google."""

    def __init__(self, status: int = 200, answer=None):
        self.requests: list[dict] = []
        self.status, self.answer = status, answer

    def post(self, url, body, headers):
        self.requests.append({"url": url, "body": json.loads(json.dumps(body)), "headers": dict(headers)})
        if self.status != 200:
            return self.status, {"error": {"message": "stub refusal"}}
        if self.answer is not None:
            return 200, self.answer
        mark = MARKS[body["targetLanguageCode"]]
        # Google keeps translate="no" spans but may rewrite their attribute quoting, and encodes apostrophes.
        out = [
            f"[{mark}] " + re.sub(r'<span translate="no">', "<span translate=\"no\" >", content).replace("'", "&#39;")
            for content in body["contents"]
        ]
        return 200, {"translations": [{"translatedText": text} for text in out]}


def build(choice: str, tmp_path, http: StubGoogle | None = None):
    if choice == "fake":
        settings = load_settings({"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path)})
        return create_app(settings).state.providers.translation
    if choice == "google":
        return GoogleTranslator("wedding-test", http or StubGoogle(), token=lambda: "test-access-token")
    raise ValueError(choice)


__all__ = ["StubGoogle", "build", "html"]
