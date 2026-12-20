"""Builds each Bill Reader implementation for the Bill Reader contract suite (Spec 7.2, #256).

The fake is reached the way the app reaches it (the registry, inside a dev app). The Bedrock adapter
runs on a real boto3 `bedrock-runtime` client in Mumbai whose calls never leave the process:
`ModelStandIn` answers `Converse` the way the model would for the seed bills (the same answers the
fake holds), records every request and can be told the service is down. Nothing reaches AWS.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Callable

import boto3
from botocore.awsrequest import AWSResponse

from wedding_api.app import create_app
from wedding_api.providers.bedrock import BedrockBillReader
from wedding_api.providers.fake import SEED_ANSWERS
from wedding_api.seed_bills import SEED_BILLS
from wedding_api.settings import load_settings

REGION = "ap-south-1"
INDIA_PROFILE = "in.anthropic.claude-test-v1:0"


@dataclass
class BillReaderHarness:
    reader: object
    calls: Callable[[], int]  # model calls made so far
    go_down: Callable[[], None]  # from now on the service is throttled / unreachable


def seed_files(*names: str) -> list[tuple[str, bytes]]:
    return [SEED_BILLS[name] for name in names]


class ModelStandIn:
    """Stands in for Bedrock's `Converse` on a real boto3 client, through its event hooks.

    `requests` holds each call's API parameters as the client built them (after validation
    against the service model). The answer is a forced `record_bill` tool use whose input is the
    seed answer for the first file's SHA-256 (or `answer`, when given)."""

    def __init__(self, client, answer: dict | None = None, error: str | None = None, usage=(1200, 300)):
        self.requests: list[dict] = []
        self.answer, self.error, self.usage = answer, error, usage
        client.meta.events.register("before-parameter-build.bedrock-runtime.Converse", self._record)
        client.meta.events.register("before-call.bedrock-runtime.Converse", self._respond)

    def _record(self, params, **_):
        self.requests.append(params)

    def _respond(self, **_):
        if self.error:
            status = 429 if self.error == "ThrottlingException" else 503
            parsed = {"Error": {"Code": self.error, "Message": "stand-in"}, "ResponseMetadata": {"HTTPStatusCode": status}}
            return AWSResponse(None, status, {}, None), parsed
        answer = self.answer
        if answer is None:
            first = self.requests[-1]["messages"][0]["content"][0]
            block = first.get("image") or first.get("document")
            answer = SEED_ANSWERS[hashlib.sha256(block["source"]["bytes"]).hexdigest()]
        parsed = {
            "output": {
                "message": {
                    "role": "assistant",
                    "content": [{"toolUse": {"toolUseId": "tooluse_1", "name": "record_bill", "input": answer}}],
                }
            },
            "stopReason": "tool_use",
            "usage": {"inputTokens": self.usage[0], "outputTokens": self.usage[1], "totalTokens": sum(self.usage)},
            "metrics": {"latencyMs": 1234},
            "ResponseMetadata": {"HTTPStatusCode": 200},
        }
        return AWSResponse(None, 200, {}, None), parsed


def bedrock_client(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    return boto3.client("bedrock-runtime", region_name=REGION)


def build(choice: str, tmp_path, monkeypatch) -> BillReaderHarness:
    if choice == "fake":
        settings = load_settings({"APP_ENV": "dev", "FAKE_PROVIDER_DIR": str(tmp_path)})
        reader = create_app(settings).state.providers.bill_reader  # the fake, inside the logging wrapper
        fake = reader.inner
        return BillReaderHarness(reader, lambda: len(fake.calls()), fake.make_unavailable)
    if choice == "bedrock":
        client = bedrock_client(monkeypatch)
        stand_in = ModelStandIn(client)

        def go_down():
            stand_in.error = "ThrottlingException"

        return BillReaderHarness(BedrockBillReader(client, INDIA_PROFILE), lambda: len(stand_in.requests), go_down)
    raise ValueError(choice)
