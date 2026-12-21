"""The Gmail adapter against a stub HTTP server (Spec 4.5, #188): token refresh, send, a 400 for a bad address
(a recorded Failed), `invalid_grant` (the connection marked, the event raised), the code exchange, and the SSM
refresh-token store against moto. The adapter speaks plain HTTPS: no Google SDK."""

import base64
import json
import threading
from email import message_from_bytes
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import boto3
import pytest

from wedding_api.providers import GrantRefused, ProviderError
from wedding_api.providers.aws import SsmRefreshTokenStore
from wedding_api.providers.fake import FakeRefreshTokenStore
from wedding_api.providers.gmail import SCOPE, GmailSender, GoogleOAuth


class Stub:
    """A local server that plays Google's token endpoint and the Gmail API, and keeps what it was asked."""

    def __init__(self):
        self.requests: list[dict] = []
        self.token_answer = (200, {"access_token": "access-1", "expires_in": 3600})
        self.send_answers = [(200, {"id": "gmail-msg-1", "threadId": "t"})]
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                stub.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                status, answer = stub.token_answer if self.path == "/token" else (stub.send_answers.pop(0) if len(stub.send_answers) > 1 else stub.send_answers[0])
                payload = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()

    def calls(self, path):
        return [r for r in self.requests if r["path"] == path]


@pytest.fixture
def stub():
    server = Stub()
    yield server
    server.close()


@pytest.fixture
def tokens(tmp_path):
    store = FakeRefreshTokenStore(tmp_path)
    store.put("the-refresh-token")
    return store


def sender(stub, tokens, **extra):
    return GmailSender("client-id", "client-secret", tokens, token_url=f"{stub.base}/token", send_url=f"{stub.base}/send", **extra)


def test_it_refreshes_an_access_token_and_sends_a_message_through_users_messages_send(stub, tokens):
    sent = sender(stub, tokens).send("codes", "guest@example.org", "Your code", "123456", "<p>123456</p>")

    assert (sent.provider, sent.provider_message_id) == ("gmail", "gmail-msg-1")
    refresh = parse_qs(stub.calls("/token")[0]["body"].decode())
    assert refresh == {"grant_type": ["refresh_token"], "refresh_token": ["the-refresh-token"], "client_id": ["client-id"], "client_secret": ["client-secret"]}
    call = stub.calls("/send")[0]
    assert call["headers"]["Authorization"] == "Bearer access-1"
    raw = base64.urlsafe_b64decode(json.loads(call["body"])["raw"])
    mail = message_from_bytes(raw)
    assert (mail["To"], mail["Subject"]) == ("guest@example.org", "Your code")
    assert "123456" in raw.decode()


def test_the_access_token_is_reused_until_it_is_about_to_expire(stub, tokens):
    now = [1000.0]
    gmail = sender(stub, tokens, now=lambda: now[0])
    gmail.send("codes", "a@example.org", "s", "t")
    gmail.send("codes", "b@example.org", "s", "t")
    assert len(stub.calls("/token")) == 1

    now[0] += 3600
    gmail.send("codes", "c@example.org", "s", "t")
    assert len(stub.calls("/token")) == 2


def test_a_400_for_a_bad_address_is_a_provider_error_not_a_refused_grant(stub, tokens):
    stub.send_answers = [(400, {"error": {"code": 400, "message": "Invalid To header"}})]

    with pytest.raises(ProviderError) as refused:
        sender(stub, tokens).send("invites", "not-an-address", "s", "t")

    assert not isinstance(refused.value, GrantRefused) and "not-an-address" not in str(refused.value)


def test_invalid_grant_on_refresh_is_a_refused_grant(stub, tokens):
    stub.token_answer = (400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})

    with pytest.raises(GrantRefused):
        sender(stub, tokens).send("codes", "a@example.org", "s", "t")
    assert stub.calls("/send") == []


def test_with_no_stored_refresh_token_it_is_a_refused_grant(stub, tokens):
    tokens.delete()

    with pytest.raises(GrantRefused):
        sender(stub, tokens).send("codes", "a@example.org", "s", "t")


def test_a_withdrawn_access_token_is_refreshed_once_and_the_send_tried_again(stub, tokens):
    stub.send_answers = [(401, {"error": {"code": 401}}), (200, {"id": "gmail-msg-2"})]

    assert sender(stub, tokens).send("codes", "a@example.org", "s", "t").provider_message_id == "gmail-msg-2"
    assert len(stub.calls("/token")) == 2


def test_it_never_puts_a_token_in_an_error_message(stub, tokens):
    stub.token_answer = (500, {"error": "backend_error"})
    with pytest.raises(ProviderError) as failure:
        sender(stub, tokens).send("codes", "a@example.org", "s", "t")
    assert "the-refresh-token" not in str(failure.value) and "client-secret" not in str(failure.value)


def test_an_unreachable_google_is_a_provider_error(tokens):
    gmail = GmailSender("id", "secret", tokens, token_url="http://127.0.0.1:9/token", send_url="http://127.0.0.1:9/send")
    with pytest.raises(ProviderError):
        gmail.send("codes", "a@example.org", "s", "t")


# ---- The authorization-code flow -----------------------------------------------------------------


def oauth(stub):
    return GoogleOAuth("client-id", "client-secret", authorize_url="https://accounts.example/auth", token_url=f"{stub.base}/token")


def test_the_consent_address_asks_for_gmail_send_alone_with_pkce_and_offline_access(stub):
    url = oauth(stub).authorization_url("https://app.example/cb", "the-state", "the-challenge", "me@gmail.com")

    assert url.startswith("https://accounts.example/auth?")
    assert {k: v[0] for k, v in parse_qs(urlparse(url).query).items()} == {
        "client_id": "client-id", "redirect_uri": "https://app.example/cb", "response_type": "code", "scope": SCOPE,
        "state": "the-state", "code_challenge": "the-challenge", "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent", "login_hint": "me@gmail.com",
    }
    assert SCOPE == "https://www.googleapis.com/auth/gmail.send"


def test_the_code_is_exchanged_with_its_verifier_for_the_refresh_token(stub):
    stub.token_answer = (200, {"access_token": "a", "refresh_token": "fresh-refresh", "expires_in": 3600})

    grant = oauth(stub).exchange("the-code", "the-verifier", "https://app.example/cb")

    assert grant.refresh_token == "fresh-refresh"
    assert parse_qs(stub.calls("/token")[0]["body"].decode()) == {
        "grant_type": ["authorization_code"], "code": ["the-code"], "code_verifier": ["the-verifier"],
        "redirect_uri": ["https://app.example/cb"], "client_id": ["client-id"], "client_secret": ["client-secret"],
    }


def test_a_refused_code_and_an_answer_without_a_refresh_token_are_refused(stub):
    stub.token_answer = (400, {"error": "invalid_grant"})
    with pytest.raises(GrantRefused):
        oauth(stub).exchange("c", "v", "https://app.example/cb")

    stub.token_answer = (200, {"access_token": "a", "expires_in": 3600})
    with pytest.raises(ProviderError):
        oauth(stub).exchange("c", "v", "https://app.example/cb")


# ---- The SSM parameter ---------------------------------------------------------------------------


def test_the_refresh_token_store_puts_reads_and_deletes_one_secure_string(ssm):
    client = boto3.client("ssm", region_name="ap-south-1")
    store = SsmRefreshTokenStore(client, "/wedding/staging/gmail/refresh-token")
    assert store.get() is None

    store.put("tok-1")
    store.put("tok-2")  # reconnecting overwrites

    assert store.get() == "tok-2"
    assert client.get_parameter(Name="/wedding/staging/gmail/refresh-token")["Parameter"]["Type"] == "SecureString"
    store.delete()
    store.delete()
    assert store.get() is None


# ---- Through the Sending Account, with the real adapter ------------------------------------------

from conftest import query, role_url  # noqa: E402
from staff_harness import clock, dev_db  # noqa: E402,F401
from wedding_api.db import create_engine  # noqa: E402
from wedding_api.sending_account import PlainMessage, SendingAccount  # noqa: E402


@pytest.fixture
def account(dev_db, stub, tokens):
    engine = create_engine(role_url(dev_db, "wedding_app"))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE sending_account_settings SET gmail_state = 'connected', gmail_address = 'x@gmail.invalid', chosen_account = 'gmail'"
        )
    return SendingAccount(engine, {"wedding_domain": None, "gmail": sender(stub, tokens)})


def test_a_400_for_a_bad_address_is_recorded_as_a_failed_email(account, stub, dev_db):
    stub.send_answers = [(400, {"error": {"code": 400}})]

    record = account.submit("invites", "bad@example.org", PlainMessage("s", "t"), "normal", "test")

    assert (record.status, record.error_code) == ("failed", "provider_error")
    assert query(dev_db, "SELECT sending_account, status, error_code FROM emails") == [("gmail", "failed", "provider_error")]
    assert query(dev_db, "SELECT gmail_state FROM sending_account_settings") == [("connected",)]


def test_invalid_grant_marks_the_connection_and_raises_the_event(account, stub, dev_db, caplog):
    stub.token_answer = (400, {"error": "invalid_grant"})

    record = account.submit("invites", "a@example.org", PlainMessage("s", "t"), "normal", "test")

    assert (record.status, record.error_code) == ("failed", "grant_refused")
    assert query(dev_db, "SELECT gmail_state FROM sending_account_settings") == [("grant_refused",)]
    assert sum(1 for r in caplog.records if r.getMessage() == "email send failed") == 1


def test_a_handed_over_email_is_recorded_as_sent_by_the_gmail_account(account, dev_db):
    record = account.submit("codes", "a@example.org", PlainMessage("s", "t"), "code", "test")

    assert (record.status, record.provider, record.provider_message_id) == ("handed_over", "gmail", "gmail-msg-1")
