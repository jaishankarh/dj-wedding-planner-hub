"""Email sender contract: the same behaviour from the fake and from SES (under moto)."""

import pytest

from wedding_api.providers import ProviderError


@pytest.mark.parametrize("stream", ["invites", "rsvp", "codes", "updates"])
def test_sending_from_a_stream_delivers_the_message(provider_harness, stream):
    provider_harness.email.send(stream, "guest@example.test", "Your invitation", "Hello from the wedding")

    [message] = provider_harness.sent()
    assert message["to"] == ["guest@example.test"]
    assert message["subject"] == provider_harness.subject_prefix + "Your invitation"
    assert "Hello from the wedding" in message["text"]
    assert message["from"] == f"{stream}@wedding.test"


def test_send_returns_a_generic_provider_and_message_id(email_sender):
    first = email_sender.send("codes", "a@example.test", "Your code", "123456")
    second = email_sender.send("codes", "b@example.test", "Your code", "654321")

    assert first.provider in ("fake", "ses")
    assert first.provider_message_id and second.provider_message_id
    assert first.provider_message_id != second.provider_message_id


def test_sending_from_an_unknown_stream_is_refused_and_sends_nothing(provider_harness):
    with pytest.raises(ProviderError):
        provider_harness.email.send("marketing", "a@example.test", "Hi", "text")

    assert provider_harness.sent() == []

