"""The Google Cloud Translation adapter (Spec 4.2, #166) against a stubbed HTTP client: the requests
are shaped as Google expects, placeholders travel inside translate="no" spans, HTML entities are
decoded, and errors and rate limits become the provider's own error. No key or text is logged."""

import json

import pytest

from translator_harness import StubGoogle, build
from wedding_api import logs
from wedding_api.providers import ProviderError
from wedding_api.providers.google import ENDPOINT, GoogleTranslator, build_google_translator

from conftest import FAKE_GOOGLE_KEY


@pytest.fixture
def http():
    return StubGoogle()


@pytest.fixture
def google(http, tmp_path):
    return build("google", tmp_path, http)


def test_a_request_is_shaped_as_google_expects(google, http):
    google.translate(["Namaste, {guest_name}!"], "kn")

    (request,) = http.requests
    assert request["url"] == ENDPOINT.format(project="wedding-test")
    assert request["url"] == "https://translation.googleapis.com/v3/projects/wedding-test/locations/global:translateText"
    assert request["headers"]["Authorization"] == "Bearer test-access-token"
    assert request["body"] == {
        "contents": ['Namaste, <span translate="no">{guest_name}</span>!'],
        "mimeType": "text/html",
        "sourceLanguageCode": "en",
        "targetLanguageCode": "kn",
        "model": "projects/wedding-test/locations/global/models/general/nmt",
    }


def test_only_the_texts_passed_in_are_sent(google, http):
    google.translate(["Attending", "Save answers"], "hi")

    assert http.requests[0]["body"]["contents"] == ["Attending", "Save answers"]


def test_markup_in_the_english_is_escaped_before_sending_and_entities_decoded_after(google, http):
    result = google.translate(["Ravi's <b> & {name}"], "ta")

    assert http.requests[0]["body"]["contents"] == ['Ravi\'s &lt;b&gt; &amp; <span translate="no">{name}</span>']
    assert result == ["[த] Ravi's <b> & {name}"]


def test_a_rate_limit_is_the_providers_own_error(tmp_path):
    with pytest.raises(ProviderError, match="rate limit"):
        build("google", tmp_path, StubGoogle(status=429)).translate(["Attending"], "kn")


@pytest.mark.parametrize("status", [400, 403, 500, 503])
def test_other_http_errors_are_the_providers_own_error_without_the_body(tmp_path, status):
    with pytest.raises(ProviderError) as failure:
        build("google", tmp_path, StubGoogle(status=status)).translate(["Attending"], "kn")

    assert str(status) in str(failure.value) and "stub refusal" not in str(failure.value)


@pytest.mark.parametrize("answer", [{}, {"translations": "x"}, {"translations": [{"no": "text"}]}, None])
def test_an_unexpected_answer_is_the_providers_own_error(tmp_path, answer):
    stub = StubGoogle(answer=answer if answer is not None else {"translations": []})

    with pytest.raises(ProviderError):
        build("google", tmp_path, stub).translate(["Attending"], "kn")


def test_a_token_failure_is_the_providers_own_error(http):
    def no_token():
        raise RuntimeError("refresh failed: invalid_grant for translator@...")

    with pytest.raises(ProviderError) as failure:
        GoogleTranslator("wedding-test", http, token=no_token).translate(["Attending"], "kn")

    assert "translator@" not in str(failure.value)
    assert http.requests == []


def test_a_network_failure_is_the_providers_own_error():
    class Unreachable:
        def post(self, url, body, headers):
            raise OSError("connection reset")

    with pytest.raises(ProviderError):
        GoogleTranslator("wedding-test", Unreachable(), token=lambda: "t").translate(["Attending"], "kn")


def test_nothing_is_logged_with_the_key_the_token_or_the_text(google):
    with logs.capture() as lines:
        google.translate(["Secret wording {x}"], "kn")
        with pytest.raises(ProviderError):
            GoogleTranslator("wedding-test", StubGoogle(status=500), token=lambda: "test-access-token").translate(["Secret wording"], "kn")

    text = json.dumps(lines)
    assert "Secret wording" not in text and "test-access-token" not in text


def test_the_builder_checks_the_key_is_a_service_account_key_and_needs_no_network():
    translator = build_google_translator("wedding-test", FAKE_GOOGLE_KEY)

    assert translator.provider == "google"


@pytest.mark.parametrize("key", ["not json", "[]", '{"type": "authorized_user"}', '{"type": "service_account"}'])
def test_the_builder_refuses_a_key_that_is_not_a_service_account_key_without_echoing_it(key):
    from wedding_api.providers.registry import ProviderConfigError

    with pytest.raises(ProviderConfigError, match="GOOGLE_TRANSLATION_KEY") as failure:
        build_google_translator("wedding-test", key)

    assert key not in str(failure.value) or key in ("[]",)
