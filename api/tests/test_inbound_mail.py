"""Receiving on the wedding domain (Spec 5.3, #289): the SES inbound adapter and the ops function's
`triage-inbound` job, with a recorded SES receipt event (tests/fixtures/ses_receipt_event.json) and the
raw message in a moto S3 bucket, as SES's receipt rule leaves it. What the job files is read back
through the HTTP API (or, for the staging run, the database)."""

import copy
import json
import pathlib

import boto3
import pytest
from moto import mock_aws

from conftest import query, roles_env
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401
from test_triage_inbox import raw_email
from wedding_api import logs, ops_lambda
from wedding_api.providers import ObjectNotFound, registry
from wedding_api.providers.aws import SesInbound
from wedding_api.seed_data import KNOWN_SEED_GUEST
from wedding_api.sending_account import SendingAccount

EVENT = json.loads((pathlib.Path(__file__).parent / "fixtures" / "ses_receipt_event.json").read_text())
MESSAGE_ID = EVENT["Records"][0]["ses"]["mail"]["messageId"]
BUCKET = "wedding-test-inbound-mail"
KEY = f"inbound-mail/{MESSAGE_ID}"
SUBJECT, TEXT = "Shatabdi tickets for Amma", "Coach C4 seat 21, she needs a wheelchair"


def event(**verdicts):
    given = copy.deepcopy(EVENT)
    for name, status in verdicts.items():
        given["Records"][0]["ses"]["receipt"][f"{name}Verdict"] = {"status": status}
    return given


@pytest.fixture
def s3(monkeypatch):
    """A moto S3 in Mumbai holding what the receipt rule stored."""
    for name, value in (("AWS_DEFAULT_REGION", "ap-south-1"), ("AWS_ACCESS_KEY_ID", "testing"), ("AWS_SECRET_ACCESS_KEY", "testing")):
        monkeypatch.setenv(name, value)
    with mock_aws():
        client = boto3.client("s3", region_name="ap-south-1")
        client.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
        yield client


def stored(s3, raw):
    s3.put_object(Bucket=BUCKET, Key=KEY, Body=raw.encode())


def keys(s3):
    return [o["Key"] for o in s3.list_objects_v2(Bucket=BUCKET).get("Contents", [])]


@pytest.fixture
def ses(s3, monkeypatch):
    """The job reads mail through the SES adapter (dev has no cloud credentials: swapped in here)."""
    monkeypatch.setattr(registry, "build_inbound", lambda settings: SesInbound(s3, BUCKET))
    return s3


@pytest.fixture
def admin(client, dev_db):
    query(dev_db, "DELETE FROM reply_attachments")
    query(dev_db, "DELETE FROM replies")  # the seed's own, so only what the job files shows
    sign_in_as(client, "admin-1")
    return client


def replies(c):
    return c.get("/api/replies").json()["replies"]


def test_the_job_files_the_message_ses_stored_as_a_matched_reply(ses, admin):
    stored(ses, raw_email(KNOWN_SEED_GUEST["email"], subject=SUBJECT, text=TEXT))

    report = ops_lambda.handler(EVENT)

    assert report == {"command": "triage-inbound", "result": "filed", "filed": 1, "skipped": 0}
    (row,) = replies(admin)
    assert row["match"] == "matched" and row["subject"] == SUBJECT
    reply = admin.get(f"/api/replies/{row['id']}").json()
    assert reply["text"] == TEXT
    assert reply["verdicts"] == {"spam": "pass", "spf": "pass", "dkim": "gray", "dmarc": "gray"}
    assert keys(ses) == [KEY]  # the raw object stays until the bucket's lifecycle expires it


def test_a_retried_invocation_files_it_once(ses, admin):
    stored(ses, raw_email(KNOWN_SEED_GUEST["email"]))

    ops_lambda.handler(EVENT)
    again = ops_lambda.handler(EVENT)

    assert again["filed"] == 0 and again["skipped"] == 1
    assert len(replies(admin)) == 1


def test_a_virus_fail_is_never_filed(ses, admin):
    stored(ses, raw_email(KNOWN_SEED_GUEST["email"]))

    report = ops_lambda.handler(event(virus="FAIL"))

    assert report["filed"] == 0 and report["skipped"] == 1
    assert replies(admin) == []


def test_an_attachment_is_kept_in_the_private_bucket_not_the_inbound_one(ses, admin):
    boundary = "x-boundary"
    raw = (
        f"From: {KNOWN_SEED_GUEST['email']}\r\nSubject: ticket\r\nMIME-Version: 1.0\r\n"
        f"Content-Type: multipart/mixed; boundary={boundary}\r\n\r\n--{boundary}\r\nContent-Type: text/plain\r\n\r\nsee photo\r\n"
        f"--{boundary}\r\nContent-Type: image/jpeg\r\nContent-Disposition: attachment; filename=ticket.jpg\r\n"
        f"Content-Transfer-Encoding: base64\r\n\r\n/9j/4AAQ\r\n--{boundary}--\r\n"
    )
    stored(ses, raw)

    ops_lambda.handler(EVENT)

    (row,) = replies(admin)
    (attachment,) = admin.get(f"/api/replies/{row['id']}").json()["attachments"]
    assert attachment["stored"] is True
    assert admin.get(attachment["url"]).content.startswith(b"\xff\xd8\xff")


def test_neither_the_senders_address_nor_the_reply_reaches_a_log_line(ses, admin):
    stored(ses, raw_email(KNOWN_SEED_GUEST["email"], subject=SUBJECT, text=TEXT))

    with logs.capture() as lines:
        ops_lambda.handler(EVENT)
        ops_lambda.handler(event(virus="FAIL"))

    written = "\n".join(str(line) for line in lines).lower()
    assert lines
    for secret in (KNOWN_SEED_GUEST["email"], SUBJECT, TEXT, "bounce-address"):
        assert secret.lower() not in written


def test_a_message_ses_did_not_store_fails_the_invocation_without_personal_data(ses, admin):
    with pytest.raises(ops_lambda.OpsFailed) as failed:
        ops_lambda.handler(EVENT)

    assert "triage-inbound" in str(failed.value) and MESSAGE_ID not in str(failed.value)


def test_the_adapter_reads_only_ses_receipt_records(s3):
    stored(s3, raw_email(KNOWN_SEED_GUEST["email"]))
    inbound = SesInbound(s3, BUCKET)

    (received,) = inbound.from_event(EVENT)

    assert received.provider_message_id == MESSAGE_ID and received.raw.startswith(b"From: Ravi")
    assert inbound.from_event({"Records": [{"eventSource": "aws:s3"}]}) == []
    s3.delete_object(Bucket=BUCKET, Key=KEY)
    with pytest.raises(ObjectNotFound):
        inbound.from_event(EVENT)


@pytest.mark.parametrize("bad", ["../private/x", "a/b", ""])
def test_the_adapter_never_reads_outside_the_inbound_prefix(s3, bad):
    given = copy.deepcopy(EVENT)
    given["Records"][0]["ses"]["mail"]["messageId"] = bad

    assert SesInbound(s3, BUCKET).from_event(given) == []


# ---- Staging: only allow-listed senders (ADR-020) ---------------------------------------------


@pytest.fixture
def staging(dev_db, app_env, monkeypatch, s3):
    """The ops function in staging: its settings from SSM, as the stack and the builder write them."""
    ssm = boto3.client("ssm", region_name="ap-south-1")
    values = {
        "migrator-database-url": roles_env(dev_db)["migrator_database_url"],
        "email-allow-list": "family@seed.invalid",
        "inbound-mail-bucket": BUCKET,
        "private-bucket": "wedding-test-private",
    }
    for name, value in values.items():
        ssm.put_parameter(Name=f"/wedding/staging/ops/{name}", Value=value, Type="String")
    s3.create_bucket(Bucket="wedding-test-private", CreateBucketConfiguration={"LocationConstraint": "ap-south-1"})
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MIGRATOR_DATABASE_URL", raising=False)
    monkeypatch.delenv("FAKE_PROVIDER_DIR", raising=False)
    app_env(app_env="staging", ssm_prefix="/wedding/staging/ops/")
    return s3


def filed(db):
    return query(db, "SELECT count(*) FROM replies")[0][0]


def test_staging_never_files_mail_from_an_address_off_the_allow_list_and_drops_the_raw_message(dev_db, staging):
    before = filed(dev_db)
    stored(staging, raw_email("stranger@elsewhere.example", subject=SUBJECT, text=TEXT))

    with logs.capture() as lines:
        report = ops_lambda.handler(EVENT)

    assert report["filed"] == 0 and filed(dev_db) == before
    assert keys(staging) == []  # nothing real stays in staging
    written = "\n".join(str(line) for line in lines)
    assert "stranger" not in written and "off_allow_list" in written


def test_staging_files_mail_from_an_allow_listed_address_with_a_plus_tag(dev_db, staging):
    before = filed(dev_db)
    stored(staging, raw_email("Family+meera@seed.invalid"))

    assert ops_lambda.handler(EVENT)["filed"] == 1
    assert filed(dev_db) == before + 1


def test_a_staging_stack_without_an_allow_list_files_nothing(dev_db, staging):
    boto3.client("ssm", region_name="ap-south-1").delete_parameter(Name="/wedding/staging/ops/email-allow-list")
    before = filed(dev_db)
    stored(staging, raw_email("family@seed.invalid"))

    assert ops_lambda.handler(EVENT)["filed"] == 0 and filed(dev_db) == before


def test_real_inbound_mail_is_answered_with_an_auto_reply(ses, admin, dev_db):
    stored(ses, raw_email(KNOWN_SEED_GUEST["email"], subject=SUBJECT, text=TEXT))

    ops_lambda.handler(EVENT)

    ((decision, recipient),) = query(
        dev_db,
        "SELECT r.auto_reply, e.recipient FROM replies r JOIN emails e ON e.id::text = r.auto_reply_email_id::text",
    )
    assert (decision, recipient) == ("link_and_help", KNOWN_SEED_GUEST["email"])


class FailsOnce:
    """The attachment storage, whose first `put` fails as a passing S3 error does."""

    def __init__(self, storage):
        self.storage, self.puts = storage, []

    def put(self, bucket, key, data, content_type="application/octet-stream", purpose=None):
        self.puts.append(key)
        if len(self.puts) == 1:
            raise OSError("storage is away")
        self.storage.put(bucket, key, data, content_type, purpose)

    def __getattr__(self, name):
        return getattr(self.storage, name)


def test_a_retry_finishes_a_filing_whose_attachments_could_not_be_stored(ses, admin, dev_db, monkeypatch):
    build = registry.build_attachment_storage
    flaky = []
    monkeypatch.setattr(
        registry, "build_attachment_storage", lambda settings: flaky[0] if flaky else flaky.append(FailsOnce(build(settings))) or flaky[0]
    )
    boundary = "x-boundary"
    photo = (
        f"--{boundary}\r\nContent-Type: image/jpeg\r\nContent-Disposition: attachment; filename=ticket.jpg\r\n"
        f"Content-Transfer-Encoding: base64\r\n\r\n/9j/4AAQ\r\n"
    )
    stored(ses, (
        f"From: {KNOWN_SEED_GUEST['email']}\r\nSubject: ticket\r\nMIME-Version: 1.0\r\n"
        f"Content-Type: multipart/mixed; boundary={boundary}\r\n\r\n--{boundary}\r\nContent-Type: text/plain\r\n\r\nsee photo\r\n"
        f"{photo}--{boundary}--\r\n"
    ))
    with pytest.raises(Exception, match="could not be filed"):
        ops_lambda.handler(EVENT)

    ops_lambda.handler(EVENT)  # Lambda's retry
    ops_lambda.handler(EVENT)  # and a redelivery after that

    (row,) = replies(admin)
    (attachment,) = admin.get(f"/api/replies/{row['id']}").json()["attachments"]
    assert admin.get(attachment["url"]).content.startswith(b"\xff\xd8\xff")
    assert len(set(flaky[0].puts)) == 1  # the retry wrote the same object, and the redelivery none
    assert len(flaky[0].puts) == 2
    assert query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply'") == [(1,)]
    assert query(dev_db, "SELECT auto_reply FROM replies") == [("link_and_help",)]


def answering_fails_once(monkeypatch, method):
    real, calls = getattr(SendingAccount, method), []

    def flaky(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("the database is away")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(SendingAccount, method, flaky)


def test_a_retry_answers_a_reply_whose_answering_failed_and_only_once(ses, admin, dev_db, monkeypatch):
    answering_fails_once(monkeypatch, "queue_on")
    stored(ses, f"From: {KNOWN_SEED_GUEST['email']}\r\nSubject: hi\r\n\r\nWill be there\r\n")
    with pytest.raises(ops_lambda.OpsFailed, match="could not be filed"):
        ops_lambda.handler(EVENT)
    assert len(replies(admin)) == 1  # its words are kept meanwhile

    ops_lambda.handler(EVENT)  # Lambda's retry
    ops_lambda.handler(EVENT)  # and a redelivery after that

    assert len(replies(admin)) == 1
    assert query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply'") == [(1,)]
    assert query(dev_db, "SELECT auto_reply FROM replies") == [("link_and_help",)]


def test_an_auto_reply_already_queued_is_left_to_the_queue_when_the_hand_over_fails(ses, admin, dev_db, monkeypatch):
    answering_fails_once(monkeypatch, "nudge")
    stored(ses, f"From: {KNOWN_SEED_GUEST['email']}\r\nSubject: hi\r\n\r\nWill be there\r\n")

    ops_lambda.handler(EVENT)

    assert query(dev_db, "SELECT count(*) FROM emails WHERE origin = 'auto_reply' AND status = 'queued'") == [(1,)]
