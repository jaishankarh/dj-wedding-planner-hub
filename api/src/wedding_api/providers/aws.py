"""AWS adapters: S3 for object storage, SES (v2 API) for email, both in ap-south-1.

The only module (with settings' SSM read) allowed to touch boto3. Clients are
passed in, so tests run them against moto; the registry builds the real ones.
"""

from __future__ import annotations

import logging
import time
from urllib.parse import quote

from . import (
    UPLOAD_FORM_SECONDS,
    ObjectInfo,
    ObjectNotFound,
    ProviderError,
    SentEmail,
    UploadForm,
    check_bucket,
    check_key,
    check_public_asset,
    check_stream,
)

log = logging.getLogger("wedding_api.storage")

REGION = "ap-south-1"


class S3Storage:
    provider = "s3"

    def __init__(self, client, bucket_names: dict[str, str], public_origin: str | None = None):
        self._s3 = client
        self._names = bucket_names
        self._public_origin = (public_origin or "").rstrip("/")

    def _name(self, bucket, key) -> str:
        check_bucket(bucket)
        check_key(key)
        name = self._names.get(bucket)
        if not name:
            raise ProviderError(f"no S3 bucket configured for {bucket!r}")
        return name

    def put(self, bucket, key, data, content_type="application/octet-stream"):
        self._s3.put_object(Bucket=self._name(bucket, key), Key=key, Body=data, ContentType=content_type)

    def get(self, bucket, key):
        try:
            response = self._s3.get_object(Bucket=self._name(bucket, key), Key=key)
        except self._s3.exceptions.NoSuchKey:
            raise ObjectNotFound(f"{bucket}/{key}") from None
        return response["Body"].read()

    def delete(self, bucket, key):
        self._s3.delete_object(Bucket=self._name(bucket, key), Key=key)

    def link(self, bucket, key, expires_in=900):
        return self._s3.generate_presigned_url(
            "get_object", Params={"Bucket": self._name(bucket, key), "Key": key}, ExpiresIn=int(expires_in)
        )


    def upload_form(self, bucket, key, content_type, content_disposition, max_size, min_size=1):
        check_public_asset(bucket, key)
        name = self._name(bucket, key)
        fields = {"Content-Type": content_type, "Content-Disposition": content_disposition}
        post = self._s3.generate_presigned_post(
            name,
            key,
            Fields=fields,
            Conditions=[
                {"Content-Type": content_type},
                {"Content-Disposition": content_disposition},
                ["content-length-range", int(min_size), int(max_size)],
            ],
            ExpiresIn=UPLOAD_FORM_SECONDS,
        )
        # The regional endpoint, not the global one: a new bucket's global name can answer
        # with a redirect, which a browser's cross-origin POST won't follow. It is also the
        # one host the app's Content Security Policy allows in connect-src.
        region = self._s3.meta.region_name or REGION
        log.info("storage upload-form bucket=%s outcome=issued", bucket)
        return UploadForm(
            url=f"https://{name}.s3.{region}.amazonaws.com/",
            fields={"key": key, **post["fields"]},
            expires_at=int(time.time()) + UPLOAD_FORM_SECONDS,
        )

    def stat(self, bucket, key):
        try:
            head = self._s3.head_object(Bucket=self._name(bucket, key), Key=key)
        except self._s3.exceptions.ClientError as error:
            if _missing(error):
                raise ObjectNotFound(f"{bucket} object") from None
            raise
        return ObjectInfo(int(head["ContentLength"]), head.get("ContentType") or "application/octet-stream")

    def first_bytes(self, bucket, key, count):
        name = self._name(bucket, key)
        if self.stat(bucket, key).size == 0:  # a range on an empty object is an error in S3
            return b""
        response = self._s3.get_object(Bucket=name, Key=key, Range=f"bytes=0-{int(count) - 1}")
        return response["Body"].read()

    def public_address(self, bucket, key):
        check_public_asset(bucket, key)
        if not self._public_origin:
            raise ProviderError("no public origin configured (APP_ORIGIN)")
        return f"{self._public_origin}/{quote(key)}"


def _missing(error) -> bool:
    return error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound")


class SesEmailSender:
    provider = "ses"

    def __init__(self, client, from_domain: str):
        self._ses = client
        self._domain = from_domain

    def send(self, stream, to, subject, text, html=None):
        check_stream(stream)
        body = {"Text": {"Data": text, "Charset": "UTF-8"}}
        if html is not None:
            body["Html"] = {"Data": html, "Charset": "UTF-8"}
        response = self._ses.send_email(
            FromEmailAddress=f"{stream}@{self._domain}",
            Destination={"ToAddresses": [to]},
            Content={"Simple": {"Subject": {"Data": subject, "Charset": "UTF-8"}, "Body": body}},
            EmailTags=[{"Name": "stream", "Value": stream}],
        )
        return SentEmail(self.provider, response["MessageId"])


def build_s3_storage(private_bucket: str, public_bucket: str, public_origin: str | None = None) -> S3Storage:
    import boto3

    return S3Storage(
        boto3.client("s3", region_name=REGION), {"private": private_bucket, "public": public_bucket}, public_origin
    )


def build_ses_sender(from_domain: str) -> SesEmailSender:
    import boto3

    return SesEmailSender(boto3.client("sesv2", region_name=REGION), from_domain)
