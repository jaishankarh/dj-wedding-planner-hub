"""The Gmail account's adapter (Spec 4.5, #188; ADR-029): Google's OAuth and the Gmail API over plain HTTPS.

- `GmailSender` is an `EmailSender`: it refreshes an access token from the stored refresh token and sends
  with `users.messages.send` (a base64url RFC 822 message). Every Email Stream goes out from the account's
  one address (Gmail fills in the `From`). `invalid_grant` from Google is `GrantRefused`; any other refusal
  (a 400 for a bad address, 403, 429, an unreachable Google) is a `ProviderError`, recorded as a failed send.
- `GoogleOAuth` builds the consent address (authorization-code flow, PKCE S256, `access_type=offline`,
  `prompt=consent`, scope `gmail.send` and nothing else) and exchanges the code for the refresh token.

No Google SDK: only `urllib`. The endpoints and the HTTP client are injected, so the contract tests run
against a stub HTTP server. Nothing here logs or puts into an error message a token, a code, an address or
a response body.
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from email.message import EmailMessage
from typing import Protocol

from . import GmailGrant, GrantRefused, ProviderError, RefreshTokenStore, SentEmail, check_stream

SCOPE = "https://www.googleapis.com/auth/gmail.send"  # the only scope ever requested
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
TIMEOUT_SECONDS = 20
EXPIRY_MARGIN = 60  # renew an access token a minute before it expires


class Http(Protocol):
    def post(self, url: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict | None]:
        """POST; (status, parsed JSON body or None). Raises OSError when unreachable."""
        ...


class UrllibHttp:
    def post(self, url: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict | None]:
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - fixed https endpoints
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        except urllib.error.URLError as error:
            raise OSError("unreachable") from error
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        return status, parsed if isinstance(parsed, dict) else None


def _form(values: dict[str, str]) -> bytes:
    return urllib.parse.urlencode(values).encode()


def _error_code(answer: dict | None) -> str | None:
    value = answer.get("error") if answer else None
    return value if isinstance(value, str) else None


class GoogleOAuth:
    def __init__(self, client_id: str, client_secret: str, http: Http | None = None, authorize_url: str = AUTHORIZE_URL, token_url: str = TOKEN_URL):
        self._id, self._secret = client_id, client_secret
        self._http = http or UrllibHttp()
        self._authorize_url, self._token_url = authorize_url, token_url

    def authorization_url(self, redirect_uri: str, state: str, code_challenge: str, login_hint: str | None) -> str:
        params = {
            "client_id": self._id, "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPE,
            "state": state, "code_challenge": code_challenge, "code_challenge_method": "S256",
            "access_type": "offline", "prompt": "consent",
        }
        if login_hint:
            params["login_hint"] = login_hint
        return f"{self._authorize_url}?{urllib.parse.urlencode(params)}"

    def exchange(self, code: str, code_verifier: str, redirect_uri: str) -> GmailGrant:
        body = _form({
            "grant_type": "authorization_code", "code": code, "code_verifier": code_verifier, "redirect_uri": redirect_uri,
            "client_id": self._id, "client_secret": self._secret,
        })
        try:
            status, answer = self._http.post(self._token_url, body, {"Content-Type": "application/x-www-form-urlencoded"})
        except OSError:
            raise ProviderError("Google's token endpoint is unreachable") from None
        if status == 400 and _error_code(answer) == "invalid_grant":
            raise GrantRefused("Google refused the code")
        token = answer.get("refresh_token") if answer else None
        if status != 200 or not isinstance(token, str) or not token:
            raise ProviderError(f"Google's token endpoint refused the code (HTTP {status})")
        return GmailGrant(refresh_token=token)


class GmailSender:
    provider = "gmail"

    def __init__(
        self, client_id: str, client_secret: str, tokens: RefreshTokenStore, http: Http | None = None,
        token_url: str = TOKEN_URL, send_url: str = SEND_URL, now: Callable[[], float] = time.time,
    ):
        self._id, self._secret, self._tokens = client_id, client_secret, tokens
        self._http = http or UrllibHttp()
        self._token_url, self._send_url, self._now = token_url, send_url, now
        self._access: tuple[str, float] | None = None  # (access token, expires at)

    def send(
        self, stream: str, to: str, subject: str, text: str, html: str | None = None, unsubscribe_line: str | None = None
    ) -> SentEmail:
        check_stream(stream)
        message = EmailMessage()
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)
        if html:
            message.add_alternative(html, subtype="html")
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        body = json.dumps({"raw": raw}).encode()
        for attempt in (1, 2):
            token = self._access_token()
            try:
                status, answer = self._http.post(
                    self._send_url, body, {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
                )
            except OSError:
                raise ProviderError("Gmail is unreachable") from None
            if status == 401 and attempt == 1:
                self._access = None  # the access token was withdrawn: refresh once and try again
                continue
            break
        message_id = answer.get("id") if answer else None
        if status == 200 and isinstance(message_id, str):
            return SentEmail(self.provider, message_id)
        if status == 429:
            raise ProviderError("Gmail rate limit (HTTP 429)")
        raise ProviderError(f"Gmail refused the message (HTTP {status})")

    def _access_token(self) -> str:
        if self._access and self._access[1] > self._now():
            return self._access[0]
        refresh = self._tokens.get()
        if not refresh:
            raise GrantRefused("no refresh token is stored")
        body = _form({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": self._id, "client_secret": self._secret})
        try:
            status, answer = self._http.post(self._token_url, body, {"Content-Type": "application/x-www-form-urlencoded"})
        except OSError:
            raise ProviderError("Google's token endpoint is unreachable") from None
        if status == 400 and _error_code(answer) == "invalid_grant":
            raise GrantRefused("Google refused the grant")
        access = answer.get("access_token") if answer else None
        if status != 200 or not isinstance(access, str):
            raise ProviderError(f"Google's token endpoint refused the refresh (HTTP {status})")
        expires = answer.get("expires_in") if answer else None
        self._access = (access, self._now() + (expires if isinstance(expires, (int, float)) else 300) - EXPIRY_MARGIN)
        return access
