"""Reply-To on outgoing email (Spec 5.3, #289): `rsvp@` on the Wedding domain for the `invites`,
`updates` and `rsvp` Email Streams, never for `codes`, none from a Gmail account. In dev the Dev Outbox
shows each message's headers."""

import boto3
import pytest

from staff_harness import client, clock, dev_db, make_client, outbox, sign_in_as  # noqa: F401
from wedding_api.providers import STREAMS, registry
from wedding_api.providers.aws import SesEmailSender
from wedding_api.providers.fake import FakeEmailSender, FakeGmailSender
from wedding_api.seed_data import seed_email
from wedding_api.settings import load_settings

WITH_REPLY_TO = ("invites", "rsvp", "updates")


def headers(sender, stream):
    sender.send(stream, "family@seed.invalid", "Hello", "Text")
    return sender.messages()[-1]["headers"]


@pytest.mark.parametrize("stream", STREAMS)
def test_the_wedding_domain_sets_reply_to_on_every_stream_but_codes(tmp_path, stream):
    sender = FakeEmailSender(tmp_path, reply_to_domain="dev.invalid")

    expected = {"Reply-To": "rsvp@dev.invalid"} if stream in WITH_REPLY_TO else {}

    assert headers(sender, stream) == expected


@pytest.mark.parametrize("stream", STREAMS)
def test_a_gmail_account_never_sets_reply_to(tmp_path, stream):
    assert headers(FakeGmailSender(tmp_path), stream) == {}


class Ses:
    def send_email(self, **request):
        self.request = request
        return {"MessageId": "ses-1"}


@pytest.mark.parametrize("stream", STREAMS)
def test_ses_names_reply_to_only_on_streams_that_expect_a_reply(stream):
    ses = Ses()

    SesEmailSender(ses, "wedding.example", reply_to_domain="staging.wedding.example").send(stream, "a@b.example", "s", "t")

    expected = ["rsvp@staging.wedding.example"] if stream in WITH_REPLY_TO else None
    assert ses.request.get("ReplyToAddresses") == expected


def test_without_a_receiving_domain_ses_sets_no_reply_to():
    ses = Ses()

    SesEmailSender(ses, "wedding.example").send("invites", "a@b.example", "s", "t")

    assert "ReplyToAddresses" not in ses.request


def test_outside_dev_the_reply_to_domain_is_what_the_stack_wrote(app_env, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    from moto import mock_aws

    with mock_aws():
        ssm = boto3.client("ssm", region_name="ap-south-1")
        ssm.put_parameter(Name="/wedding/production/ops/reply-to-domain", Value="wedding.example", Type="String")
        app_env(app_env="production", ssm_prefix="/wedding/production/ops/")

        assert load_settings().reply_to_domain == "wedding.example"


def test_the_dev_outbox_shows_headers_and_a_sign_in_code_has_no_reply_to(client, app_env):
    sign_in_as(client, "admin-1")

    (message,) = outbox(client, seed_email("admin-1"))
    assert message["stream"] == "codes" and message["headers"] == {}
    registry.build_providers(load_settings()).email.send("invites", "family@seed.invalid", "Invitation", "Come")
    (invitation,) = outbox(client, "family@seed.invalid")[-1:]
    assert invitation["headers"] == {"Reply-To": "rsvp@dev.invalid"}
    assert "Reply-To: rsvp@dev.invalid" in client.get("/api/dev/outbox").text
