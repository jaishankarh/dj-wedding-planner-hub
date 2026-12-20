"""Google Cloud Translation adapter (Spec 4.2, #166): Cloud Translation v3 `translateText`.

The `global` location (Google offers no India location for this API; ADR-012 accepts it for fixed
text only), the NMT model (`general/nmt`), English source, and the HTML mime type: each
`{placeholder}` is sent inside `<span translate="no">…</span>`, so Google keeps it, and the rest of
the text is HTML-escaped first and unescaped after. Only the texts passed in are sent: no ids, no
Guest data (the translation store sends only fixed text).

The HTTP client and the access-token source are injected, so tests run against a stub. The registry
builds the real ones from `GOOGLE_PROJECT_ID` and `GOOGLE_TRANSLATION_KEY` (a service account's JSON
key, from SSM; the account holds only the Cloud Translation API User role). With the import guard's
allowance, this module and settings are the only ones that touch the `google` SDK (`google-auth`,
for the token). Nothing here logs the key, the token, a request or a response.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.request
from typing import Callable, Protocol

from . import ProviderError, check_translation

NOT_SET_UP = "unset"  # the stack's placeholder GOOGLE_PROJECT_ID until the Google Cloud setup is done
ENDPOINT = "https://translation.googleapis.com/v3/projects/{project}/locations/global:translateText"
MODEL = "projects/{project}/locations/global/models/general/nmt"
SCOPE = "https://www.googleapis.com/auth/cloud-translation"
TIMEOUT_SECONDS = 20

_PLACEHOLDER = re.compile(r"\{[a-z][a-z0-9_]*\}")
_KEPT = re.compile(r"""<span\b[^>]*\btranslate\s*=\s*["']?no["']?[^>]*>\s*(\{[a-z][a-z0-9_]*\})\s*</span>""", re.IGNORECASE)


class Http(Protocol):
    def post(self, url: str, body: dict, headers: dict[str, str]) -> tuple[int, dict | None]:
        """POST JSON; (status, parsed JSON body or None). Raises OSError when unreachable."""
        ...


def to_html(text: str) -> str:
    """English text as HTML for Google: escaped, each placeholder in a translate="no" span."""
    return _PLACEHOLDER.sub(lambda m: f'<span translate="no">{m.group(0)}</span>', html.escape(text, quote=False))


def from_html(translated: str) -> str:
    """Google's HTML back to text: the spans unwrapped, entities decoded."""
    return html.unescape(_KEPT.sub(r"\1", translated))


class GoogleTranslator:
    provider = "google"

    def __init__(self, project_id: str, http: Http, token: Callable[[], str]):
        self._project = project_id
        self._http = http
        self._token = token

    def translate(self, texts, target_language):
        check_translation(texts, target_language)
        if not texts:
            return []
        try:
            token = self._token()
        except Exception:  # noqa: BLE001 - its message may name the account; say only what failed
            raise ProviderError("could not get a Google access token (check the service account key)") from None
        body = {
            "contents": [to_html(text) for text in texts],
            "mimeType": "text/html",
            "sourceLanguageCode": "en",
            "targetLanguageCode": target_language,
            "model": MODEL.format(project=self._project),
        }
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=utf-8"}
        try:
            status, answer = self._http.post(ENDPOINT.format(project=self._project), body, headers)
        except OSError:
            raise ProviderError("Google Cloud Translation is unreachable") from None
        if status == 429:
            raise ProviderError("Google Cloud Translation rate limit (HTTP 429); try again later")
        if status != 200:
            raise ProviderError(f"Google Cloud Translation refused the request (HTTP {status})")
        try:
            translated = [item["translatedText"] for item in answer["translations"]]  # type: ignore[index]
        except (KeyError, TypeError):
            raise ProviderError("Google Cloud Translation answered in an unexpected shape") from None
        if len(translated) != len(texts) or not all(isinstance(text, str) for text in translated):
            raise ProviderError("Google Cloud Translation answered with the wrong number of texts")
        return [from_html(text) for text in translated]


class NotSetUpTranslator:
    """While GOOGLE_PROJECT_ID is the stack's placeholder: every call fails, so the catalogue sync
    leaves strings pending and Guests see English until someone does the Google Cloud setup."""

    provider = "google"

    def translate(self, texts, target_language):
        check_translation(texts, target_language)
        if not texts:
            return []
        raise ProviderError("Google Cloud Translation is not set up yet (GOOGLE_PROJECT_ID is 'unset')")


class UrllibHttp:
    """The real HTTP client: the standard library, JSON in and out, a short timeout."""

    def post(self, url, body, headers):
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, None


def _service_account(key_json: str) -> dict:
    from .registry import ProviderConfigError

    problem = "GOOGLE_TRANSLATION_KEY is not a Google service account JSON key"
    try:
        info = json.loads(key_json)
    except (TypeError, ValueError):
        raise ProviderConfigError(problem) from None
    needed = ("client_email", "private_key", "token_uri")
    if not isinstance(info, dict) or info.get("type") != "service_account" or not all(info.get(k) for k in needed):
        raise ProviderConfigError(problem)
    return info


def build_google_translator(project_id: str, key_json: str) -> GoogleTranslator:
    """The real adapter. Checks the key's shape at start-up; the token is made on first use."""
    info = _service_account(key_json)
    credentials = None

    def token() -> str:
        nonlocal credentials
        import urllib3
        from google.auth.transport.urllib3 import Request
        from google.oauth2 import service_account

        if credentials is None:
            credentials = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
        if not credentials.valid:
            credentials.refresh(Request(urllib3.PoolManager()))
        return credentials.token

    return GoogleTranslator(project_id, UrllibHttp(), token)
