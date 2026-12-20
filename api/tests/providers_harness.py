"""Builds each provider implementation for the contract suites.

The fake is reached the way the app reaches it (the registry, inside a dev app);
the AWS adapters run against moto in Mumbai. Each harness also knows how to
fetch a time-limited link and how to read what an email sender sent.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlparse

import boto3
import requests
from fastapi.testclient import TestClient
from moto import mock_aws
from s3_post_policy import refusal

from wedding_api.app import create_app
from wedding_api.providers import PURPOSES
from wedding_api.providers.aws import KmsSealedData, S3Storage, SesEmailSender
from wedding_api.settings import load_settings

REGION = "ap-south-1"


@dataclass
class Harness:
    storage: object
    email: object
    fetch: Callable[[str], tuple[int, bytes]]
    sent: Callable[[], list[dict]]
    stored_purpose: Callable[[str, str], str | None]  # the purpose a stored file's key belongs to, or None
    sealed_data: object
    # upload(form, data, change={field: value}, at=epoch seconds) -> HTTP status: a browser's
    # direct upload of `data` with the form, some fields changed, sent at a given time.
    upload: Callable[..., int] | None = None
    public_origin: str = ""  # what public addresses start with
    subject_prefix: str = ""  # "[TEST] " when the email sender is staging's guarded one


def fake_harness(tmp_path):
    settings = load_settings(
        {"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path), "EMAIL_FROM_DOMAIN": "wedding.test"}
    )
    app = create_app(settings)
    client = TestClient(app)
    providers = app.state.providers

    def fetch(url):
        response = client.get(url)
        return response.status_code, response.content

    def sent():
        return [
            {"from": m["from"], "to": m["to"], "subject": m["subject"], "text": m["text"]}
            for m in client.get("/api/dev/outbox.json").json()["messages"]
        ]

    def upload(form, data, change=None, at=None):
        storage = providers.storage
        clock = storage._now
        if at is not None:
            storage._now = lambda: at
        try:
            fields = {**form.fields, **(change or {})}
            response = client.post(form.url, data=fields, files={"file": ("upload", data)})
        finally:
            storage._now = clock
        return response.status_code

    return Harness(
        providers.storage, providers.email, fetch, sent, providers.storage.purpose, providers.sealed_data, upload, ""
    )


def aws_harness(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    mock = mock_aws()
    mock.start()
    s3 = boto3.client("s3", region_name=REGION)
    for name in ("wedding-test-private", "wedding-test-public"):
        s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": REGION})
    ses = boto3.client("ses", region_name=REGION)
    ses.verify_domain_identity(Domain="wedding.test")
    kms = boto3.client("kms", region_name=REGION)
    keys = {purpose: kms.create_key(Description=f"wedding-test-{purpose}")["KeyMetadata"]["Arn"] for purpose in PURPOSES}
    storage = S3Storage(
        s3,
        {"private": "wedding-test-private", "public": "wedding-test-public"},
        public_origin="https://wedding.test",
        id_proofs_key_arn=keys["id_proofs"],
    )
    sealed_data = KmsSealedData(kms, keys)
    email = SesEmailSender(boto3.client("sesv2", region_name=REGION), from_domain="wedding.test")

    def fetch(url):
        response = requests.get(url)
        return response.status_code, response.content

    def sent():
        from moto.core import DEFAULT_ACCOUNT_ID
        from moto.ses.models import ses_backends

        backend = ses_backends[DEFAULT_ACCOUNT_ID][REGION]
        out = []
        for message in backend.sent_messages:
            out.append(
                {
                    "from": message.source,
                    "to": message.destinations["ToAddresses"],
                    "subject": message.subject,
                    "text": message.body,
                }
            )
        return out

    def stored_purpose(bucket, key):
        name = {"private": "wedding-test-private", "public": "wedding-test-public"}[bucket]
        key_id = s3.head_object(Bucket=name, Key=key).get("SSEKMSKeyId")
        return next((purpose for purpose, arn in keys.items() if key_id in (arn, arn.split("/")[-1])), None)

    def upload(form, data, change=None, at=None):
        fields = {**form.fields, **(change or {})}
        bucket = urlparse(form.url).hostname.split(".s3.")[0]
        secret = s3._request_signer._credentials.secret_key  # moto's own test credentials
        if refusal(fields, bucket, len(data), time.time() if at is None else at, secret):
            return 403
        return requests.post(form.url, data=fields, files={"file": ("upload", data)}).status_code

    harness = Harness(storage, email, fetch, sent, stored_purpose, sealed_data, upload, "https://wedding.test")
    return harness, mock


# Staging's email guard, run through the same contract: the addresses the contract suites use.
CONTRACT_MAILBOXES = ["guest@example.test", "a@example.test", "b@example.test"]


def guarded(harness: Harness) -> Harness:
    from wedding_api.providers.staging_guard import SUBJECT_PREFIX, AllowListEmailSender

    return Harness(
        harness.storage,
        AllowListEmailSender(harness.email, CONTRACT_MAILBOXES),
        harness.fetch,
        harness.sent,
        harness.stored_purpose,
        harness.sealed_data,
        harness.upload,
        harness.public_origin,
        SUBJECT_PREFIX,
    )
