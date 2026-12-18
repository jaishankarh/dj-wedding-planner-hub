"""AWS adapters: S3 for object storage, SES (v2 API) for email, both in ap-south-1.

The only module (with settings' SSM read) allowed to touch boto3. Clients are
passed in, so tests run them against moto; the registry builds the real ones.
"""

from __future__ import annotations

from . import ObjectNotFound, ProviderError, SentEmail, check_bucket, check_key, check_stream

REGION = "ap-south-1"


class S3Storage:
    provider = "s3"

    def __init__(self, client, bucket_names: dict[str, str]):
        self._s3 = client
        self._names = bucket_names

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


def build_s3_storage(private_bucket: str, public_bucket: str) -> S3Storage:
    import boto3

    return S3Storage(boto3.client("s3", region_name=REGION), {"private": private_bucket, "public": public_bucket})


def build_ses_sender(from_domain: str) -> SesEmailSender:
    import boto3

    return SesEmailSender(boto3.client("sesv2", region_name=REGION), from_domain)
