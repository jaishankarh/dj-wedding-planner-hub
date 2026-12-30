"""AWS adapters, all in ap-south-1: S3 for object storage, SES (v2 API) for email, KMS for
sealed data, EventBridge Scheduler for the Hot Periods' warm pings.

The only module (with settings' SSM read) allowed to touch boto3. Clients are
passed in, so tests run them against moto; the registry builds the real ones.
"""

from __future__ import annotations

import base64
import json
import re
import time
from html import escape
from urllib.parse import quote

from .. import logs
from . import (
    SCHEDULE_EXPRESSION,
    SCHEDULE_TIMEZONE,
    UNSUBSCRIBE_URL_MARKER,
    UPLOAD_FORM_SECONDS,
    ObjectInfo,
    ObjectNotFound,
    ProviderError,
    SealRefused,
    SentEmail,
    UploadForm,
    check_bucket,
    check_key,
    check_public_asset,
    link_seconds,
    check_schedule,
    check_storage_purpose,
    check_stream,
    VERDICTS,
    ReceivedEmail,
    reply_to_address,
)
from . import sealed_format

REGION = "ap-south-1"
SES_UNSUBSCRIBE_URL = "{{amazonSESUnsubscribeUrl}}"  # SES replaces it in text and HTML, at most twice


class S3Storage:
    provider = "s3"

    def __init__(
        self, client, bucket_names: dict[str, str], public_origin: str | None = None, id_proofs_key_arn: str | None = None
    ):
        self._s3 = client
        self._names = bucket_names
        self._public_origin = (public_origin or "").rstrip("/")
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
            "get_object", Params={"Bucket": self._name(bucket, key), "Key": key},
            ExpiresIn=link_seconds(bucket, key, expires_in),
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
        # with a redirect, which a browser's cross-origin POST won't follow.
        region = self._s3.meta.region_name or REGION
        logs.event("storage upload form", outcome="issued")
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

    @classmethod
    def addresses_only(cls, public_origin: str) -> "S3Storage":
        """For building public addresses alone (the Email Queue worker): no client, no buckets."""
        storage = cls.__new__(cls)
        storage._public_origin = public_origin.rstrip("/")
        return storage

    def public_address(self, bucket, key):
        check_public_asset(bucket, key)
        if not self._public_origin:
            raise ProviderError("no public origin configured (APP_ORIGIN)")
        return f"{self._public_origin}/{quote(key)}"


def _missing(error) -> bool:
    return error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound")


class SesEmailSender:
    provider = "ses"

    def __init__(
        self, client, from_domain: str, configuration_set: str | None = None, contact_list: tuple[str, str] | None = None,
        reply_to_domain: str | None = None,
    ):
        self._ses = client
        self._domain = from_domain
        # Where replies are received (Spec 5.3); None sends without a Reply-To.
        self._reply_to_domain = reply_to_domain
        # (contact list, topic) for SES list management (ADR-029, 2026-12-23); None until the bootstrap made it.
        self._contact_list = contact_list
        # The environment's configuration set: SES publishes delivery events only for sends naming it.
        self._configuration_set = configuration_set

    def send(self, stream, to, subject, text, html=None, unsubscribe_line=None):
        check_stream(stream)
        managed = {}
        if unsubscribe_line is not None and self._contact_list:
            # SES adds the unsubscribe headers, hosts the page, puts each recipient's address where the
            # placeholder is, and refuses (a bounce) a recipient who unsubscribed from the topic.
            name, topic = self._contact_list
            managed = {"ListManagementOptions": {"ContactListName": name, "TopicName": topic}}
            line = unsubscribe_line.replace(UNSUBSCRIBE_URL_MARKER, SES_UNSUBSCRIBE_URL)
            text = f"{text}\n\n{line}"
            if html is not None:
                link = f'<a href="{SES_UNSUBSCRIBE_URL}">{SES_UNSUBSCRIBE_URL}</a>'
                html += f"<p>{escape(unsubscribe_line).replace(UNSUBSCRIBE_URL_MARKER, link)}</p>"
        body = {"Text": {"Data": text, "Charset": "UTF-8"}}
        if html is not None:
            body["Html"] = {"Data": html, "Charset": "UTF-8"}
        reply_to = reply_to_address(stream, self._reply_to_domain)
        response = self._ses.send_email(
            FromEmailAddress=f"{stream}@{self._domain}",
            Destination={"ToAddresses": [to]},
            Content={"Simple": {"Subject": {"Data": subject, "Charset": "UTF-8"}, "Body": body}},
            EmailTags=[{"Name": "stream", "Value": stream}],
            **({"ConfigurationSetName": self._configuration_set} if self._configuration_set else {}),
            **managed,
            **({"ReplyToAddresses": [reply_to]} if reply_to else {}),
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


def build_s3_storage(
    private_bucket: str, public_bucket: str, public_origin: str | None = None, id_proofs_key_arn: str | None = None
) -> S3Storage:
    import boto3

    return S3Storage(
        boto3.client("s3", region_name=REGION),
        {"private": private_bucket, "public": public_bucket},
        public_origin,
        id_proofs_key_arn,
    )


def build_kms_sealed_data(id_proofs_key_arn: str, health_notes_key_arn: str) -> KmsSealedData:
    import boto3

    return KmsSealedData(
        boto3.client("kms", region_name=REGION), {"id_proofs": id_proofs_key_arn, "health_notes": health_notes_key_arn}
    )


def build_ses_sender(
    from_domain: str, configuration_set: str | None = None, contact_list: tuple[str, str] | None = None,
    reply_to_domain: str | None = None,
) -> SesEmailSender:
    import boto3

    return SesEmailSender(
        boto3.client("sesv2", region_name=REGION), from_domain, configuration_set, contact_list, reply_to_domain
    )


INBOUND_PREFIX = "inbound-mail/"  # the receipt rule's object key prefix (infra/bootstrap/inbound.tf)
_SES_MESSAGE_ID = re.compile(r"[A-Za-z0-9]{1,128}")


class SesInbound:
    """Mail SES received: the receipt rule stored the raw message in the inbound bucket under its
    SES message id, then invoked the ops function with the receipt (the verdicts). Spec 5.3, #289."""

    provider = "ses"

    def __init__(self, client, bucket: str | None):
        self._s3 = client
        self._bucket = bucket

    def _key(self, message_id: str) -> str:
        if not self._bucket:
            raise ProviderError("no inbound mail bucket configured")
        if not _SES_MESSAGE_ID.fullmatch(message_id):
            raise ProviderError("not an SES message id")
        return INBOUND_PREFIX + message_id

    def from_event(self, event: dict) -> list[ReceivedEmail]:
        received = []
        for record in event.get("Records") or []:
            if not isinstance(record, dict) or record.get("eventSource") != "aws:ses":
                continue
            ses = record.get("ses") or {}
            message_id = str((ses.get("mail") or {}).get("messageId") or "")
            if not _SES_MESSAGE_ID.fullmatch(message_id):
                continue
            receipt = ses.get("receipt") or {}
            verdicts = {
                name: str((receipt.get(f"{name}Verdict") or {}).get("status") or "gray").lower() for name in VERDICTS
            }
            try:
                response = self._s3.get_object(Bucket=self._bucket, Key=self._key(message_id))
            except self._s3.exceptions.NoSuchKey:
                raise ObjectNotFound("no such received email") from None
            received.append(ReceivedEmail(message_id, response["Body"].read(), verdicts))
        return received

    def discard(self, provider_message_id: str) -> None:
        self._s3.delete_object(Bucket=self._bucket, Key=self._key(provider_message_id))


def build_ses_inbound(bucket: str | None) -> SesInbound:
    import boto3

    return SesInbound(boto3.client("s3", region_name=REGION), bucket)


class SsmRefreshTokenStore:
    """The Gmail refresh token as one SSM SecureString; the API role may put and delete exactly this
    parameter (infra/modules/app), the ops function (the queue worker) may read it."""

    def __init__(self, client, name: str):
        self._client, self._name = client, name

    def put(self, token: str) -> None:
        try:
            self._client.put_parameter(Name=self._name, Value=token, Type="SecureString", Overwrite=True)
        except Exception:  # noqa: BLE001 - its text could hold the parameter's value
            raise ProviderError("could not store the Gmail refresh token") from None

    def get(self) -> str | None:
        try:
            return self._client.get_parameter(Name=self._name, WithDecryption=True)["Parameter"]["Value"]
        except self._client.exceptions.ParameterNotFound:
            return None
        except Exception:  # noqa: BLE001
            raise ProviderError("could not read the Gmail refresh token") from None

    def delete(self) -> None:
        try:
            self._client.delete_parameter(Name=self._name)
        except self._client.exceptions.ParameterNotFound:
            return
        except Exception:  # noqa: BLE001
            raise ProviderError("could not delete the Gmail refresh token") from None


def build_refresh_token_store(name: str) -> SsmRefreshTokenStore:
    import boto3

    return SsmRefreshTokenStore(boto3.client("ssm", region_name=REGION), name)


class EventBridgeScheduler:
    """One `rate(5 minutes)` EventBridge Scheduler schedule per Hot Period, in the stack's schedule
    group, invoking the API function through the scheduler role (Spec 4.5). It ends itself: the
    end date passes and the schedule deletes itself (`ActionAfterCompletion=DELETE`)."""

    provider = "eventbridge-scheduler"

    def __init__(self, client, group: str, target_arn: str, role_arn: str):
        self._client = client
        self._group = group
        self._target = {"Arn": target_arn, "RoleArn": role_arn}

    def put(self, name, starts_at, ends_at, payload):
        check_schedule(name, starts_at, ends_at)
        details = dict(
            Name=name,
            GroupName=self._group,
            ScheduleExpression=SCHEDULE_EXPRESSION,
            ScheduleExpressionTimezone=SCHEDULE_TIMEZONE,
            StartDate=starts_at,
            EndDate=ends_at,
            FlexibleTimeWindow={"Mode": "OFF"},
            State="ENABLED",
            ActionAfterCompletion="DELETE",
            Target={**self._target, "Input": json.dumps(payload), "RetryPolicy": {"MaximumRetryAttempts": 0}},
        )
        try:
            try:
                self._client.create_schedule(**details)
            except self._client.exceptions.ConflictException:
                self._client.update_schedule(**details)
        except Exception as error:  # noqa: BLE001 - botocore errors carry request details; keep the code only
            raise ProviderError(f"scheduler refused: {_code(error)}") from None

    def delete(self, name):
        try:
            self._client.delete_schedule(Name=name, GroupName=self._group)
        except self._client.exceptions.ResourceNotFoundException:
            pass
        except Exception as error:  # noqa: BLE001
            raise ProviderError(f"scheduler refused: {_code(error)}") from None


def _code(error: Exception) -> str:
    response = getattr(error, "response", None) or {}
    return response.get("Error", {}).get("Code") or type(error).__name__


def build_scheduler(group: str, target_arn: str, role_arn: str) -> EventBridgeScheduler:
    import boto3

    return EventBridgeScheduler(boto3.client("scheduler", region_name=REGION), group, target_arn, role_arn)
