"""AWS adapters, all in ap-south-1: S3 for object storage, SES (v2 API) for email, KMS for
sealed data.

The only module (with settings' SSM read) allowed to touch boto3. Clients are
passed in, so tests run them against moto; the registry builds the real ones.
"""

from __future__ import annotations

import base64
import json

from . import (
    ObjectNotFound, ProviderError, SealRefused, SentEmail, check_bucket, check_key, check_storage_purpose,
    check_stream,
)
from . import sealed_format

REGION = "ap-south-1"


class S3Storage:
    provider = "s3"

    def __init__(self, client, bucket_names: dict[str, str], id_proofs_key_arn: str | None = None):
        self._s3 = client
        self._names = bucket_names
        self._purpose_keys = {"id_proofs": id_proofs_key_arn}

    def _name(self, bucket, key) -> str:
        check_bucket(bucket)
        check_key(key)
        name = self._names.get(bucket)
        if not name:
            raise ProviderError(f"no S3 bucket configured for {bucket!r}")
        return name

    def put(self, bucket, key, data, content_type="application/octet-stream", purpose=None):
        name = self._name(bucket, key)
        check_storage_purpose(bucket, purpose)
        extra = {}
        if purpose is not None:
            key_arn = self._purpose_keys.get(purpose)
            if not key_arn:
                raise ProviderError(f"no KMS key configured for purpose {purpose!r}")
            # SSE-KMS with the purpose's key. The purpose rides in the encryption context, which
            # the key policy requires; no bucket key, so every object is its own KMS call (audited).
            extra = {
                "ServerSideEncryption": "aws:kms",
                "SSEKMSKeyId": key_arn,
                "SSEKMSEncryptionContext": base64.b64encode(json.dumps({"purpose": purpose}).encode()).decode(),
                "BucketKeyEnabled": False,
            }
        self._s3.put_object(Bucket=name, Key=key, Body=data, ContentType=content_type, **extra)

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


class KmsSealedData:
    """A KMS data key per seal, from the purpose's own key, with the binding as encryption context."""

    provider = "kms"
    _REFUSALS = ("InvalidCiphertextException", "IncorrectKeyException")

    def __init__(self, client, key_arns: dict[str, str]):
        self._kms = client
        self._keys = key_arns

    def seal(self, purpose, context, plaintext):
        bound = sealed_format.binding(purpose, context)
        response = self._kms.generate_data_key(KeyId=self._key(purpose), KeySpec="AES_256", EncryptionContext=bound)
        return sealed_format.pack(response["CiphertextBlob"], response["Plaintext"], plaintext, bound)

    def open(self, purpose, context, sealed):
        bound = sealed_format.binding(purpose, context)
        parts = sealed_format.unpack(sealed)
        try:
            response = self._kms.decrypt(
                CiphertextBlob=parts.wrapped_key, EncryptionContext=bound, KeyId=self._key(purpose)
            )
        except self._kms.exceptions.ClientError as error:
            if error.response.get("Error", {}).get("Code") in self._REFUSALS:
                raise SealRefused("sealed data did not open") from None
            raise ProviderError(f"KMS refused: {error.response.get('Error', {}).get('Code')}") from None
        return sealed_format.decrypt(parts, response["Plaintext"], bound)

    def _key(self, purpose: str) -> str:
        key_arn = self._keys.get(purpose)
        if not key_arn:
            raise ProviderError(f"no KMS key configured for purpose {purpose!r}")
        return key_arn


def build_s3_storage(private_bucket: str, public_bucket: str, id_proofs_key_arn: str | None = None) -> S3Storage:
    import boto3

    return S3Storage(
        boto3.client("s3", region_name=REGION), {"private": private_bucket, "public": public_bucket}, id_proofs_key_arn
    )


def build_kms_sealed_data(id_proofs_key_arn: str, health_notes_key_arn: str) -> KmsSealedData:
    import boto3

    return KmsSealedData(
        boto3.client("kms", region_name=REGION), {"id_proofs": id_proofs_key_arn, "health_notes": health_notes_key_arn}
    )


def build_ses_sender(from_domain: str) -> SesEmailSender:
    import boto3

    return SesEmailSender(boto3.client("sesv2", region_name=REGION), from_domain)
