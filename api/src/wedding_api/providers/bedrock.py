"""Bill Reading on Claude through Amazon Bedrock's India inference profile (Spec 7.2, #256; ADR-025).

One `Converse` call per bill, in Mumbai (`ap-south-1`), to the **India geographic inference
profile** (`in.anthropic.…`), which serves requests only in Mumbai and Hyderabad. The request holds
the bill's files as content blocks (PDFs as documents, photos as images), the fixed prompt and one
forced tool whose input schema is the answer's shape (`bill_reading_prompt.py`); nothing else.

**No fallback.** The client is built with retries off (one attempt), and every failure (throttling,
a service error, access denied, a timeout, no network) raises `BillReaderUnavailable` after that
one call. Nothing here ever tries another region, profile or model. A request Bedrock refuses as
invalid (a photo over its size limit, say) raises `BillUnreadable`: the same files would fail again.

A profile id that isn't an India one, or a client outside Mumbai, is refused when the reader is
built, so the registry stops the API at start-up (IAM in `infra/modules/app` allows only the India
profile too). With the import guard's allowance this module, `aws.py` and settings are the only
ones that touch `boto3`/`botocore`. Nothing here logs; `bill_reader_log.py` wraps every reader.
"""

from __future__ import annotations

import re

from . import BillReaderUnavailable, BillReading, BillUnreadable, ProviderError
from .bill_files import check_bill_files
from .bill_reading_prompt import PROMPT, TOOL_NAME, TOOL_SCHEMA, parse_answer

REGION = "ap-south-1"
NOT_SET_UP = "unset"  # the stack's placeholder BILL_READER_PROFILE_ID until model access is enabled (#258)
MAX_TOKENS = 8192
CONNECT_TIMEOUT_SECONDS = 10
READ_TIMEOUT_SECONDS = 120  # a 30-page folio takes a while; the reading job's Lambda timeout is longer

# The India geographic inference profile of an Anthropic model, as an id or as its ARN in Mumbai.
_INDIA_PROFILE = re.compile(
    r"^(?:arn:aws:bedrock:ap-south-1:\d{12}:inference-profile/)?in\.anthropic\.[a-z0-9][a-z0-9.:-]*$"
)
_IMAGE_FORMATS = {"image/jpeg": "jpeg", "image/png": "png", "image/webp": "webp"}

_UNAVAILABLE = {
    "ThrottlingException": "throttled",
    "ServiceQuotaExceededException": "throttled",
    "ServiceUnavailableException": "service",
    "InternalServerException": "service",
    "ModelNotReadyException": "model",
    "ModelTimeoutException": "model",
    "ModelErrorException": "model",
    "AccessDeniedException": "access",  # model access not enabled, or IAM: fix the setup, then re-read
    "ResourceNotFoundException": "access",
}


def check_india_profile(profile_id: str) -> None:
    if not isinstance(profile_id, str) or not _INDIA_PROFILE.fullmatch(profile_id):
        raise ProviderError(
            "Bill Reading uses only the India inference profile (in.anthropic.…), never another (ADR-025)"
        )


def _block(index: int, content_type: str, data: bytes) -> dict:
    if content_type == "application/pdf":
        return {"document": {"format": "pdf", "name": f"bill file {index}", "source": {"bytes": data}}}
    return {"image": {"format": _IMAGE_FORMATS[content_type], "source": {"bytes": data}}}


class BedrockBillReader:
    provider = "bedrock"

    def __init__(self, client, profile_id: str):
        check_india_profile(profile_id)
        if client.meta.region_name != REGION:
            raise ProviderError(f"Bill Reading calls Bedrock in {REGION} only (ADR-025)")
        self.client = client
        self.profile_id = profile_id

    def _request(self, files: list[tuple[str, bytes]]) -> dict:
        blocks = [_block(i, content_type, data) for i, (content_type, data) in enumerate(files, start=1)]
        return {
            "modelId": self.profile_id,
            "messages": [{"role": "user", "content": [*blocks, {"text": PROMPT}]}],
            "inferenceConfig": {"maxTokens": MAX_TOKENS, "temperature": 0},
            "toolConfig": {
                "tools": [
                    {
                        "toolSpec": {
                            "name": TOOL_NAME,
                            "description": "Record what the bill says.",
                            "inputSchema": {"json": TOOL_SCHEMA},
                        }
                    }
                ],
                "toolChoice": {"tool": {"name": TOOL_NAME}},
            },
        }

    def read(self, files: list[tuple[str, bytes]]) -> BillReading:
        from botocore.exceptions import BotoCoreError, ClientError

        pages = check_bill_files(files)
        try:
            response = self.client.converse(**self._request(files))
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            if code == "ValidationException":
                raise BillUnreadable("refused_as_invalid") from None
            raise BillReaderUnavailable(_UNAVAILABLE.get(code, "service")) from None
        except BotoCoreError:
            raise BillReaderUnavailable("network") from None
        if response.get("stopReason") != "tool_use":
            raise BillUnreadable("no_answer")
        content = response.get("output", {}).get("message", {}).get("content", [])
        uses = [block["toolUse"] for block in content if "toolUse" in block and block["toolUse"].get("name") == TOOL_NAME]
        if len(uses) != 1:
            raise BillUnreadable("no_answer")
        usage = response.get("usage", {})
        return parse_answer(
            uses[0].get("input"),
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
            pages=pages,
        )


class NotSetUpBillReader:
    """While BILL_READER_PROFILE_ID is the stack's placeholder: every bill waits for entry by hand."""

    provider = "bedrock"

    def read(self, files):
        check_bill_files(files)
        raise BillReaderUnavailable("not_set_up")


def build_bedrock_bill_reader(profile_id: str) -> BedrockBillReader:
    import boto3
    from botocore.config import Config

    check_india_profile(profile_id)
    config = Config(
        region_name=REGION,
        retries={"total_max_attempts": 1, "mode": "standard"},  # no retry: one call, then by hand
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        read_timeout=READ_TIMEOUT_SECONDS,
    )
    return BedrockBillReader(boto3.client("bedrock-runtime", region_name=REGION, config=config), profile_id)
