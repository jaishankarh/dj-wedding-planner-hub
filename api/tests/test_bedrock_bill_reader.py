"""The Bedrock Bill Reader (Spec 7.2, #256; ADR-025): India profile only, no fallback, only the files
and the fixed prompt sent, the forced tool's answer parsed strictly, every failure mapped to the
provider's own errors after exactly one call."""

import base64
import hashlib

import pytest
from botocore.exceptions import EndpointConnectionError, ReadTimeoutError
from botocore.stub import Stubber

from bill_reader_harness import INDIA_PROFILE, ModelStandIn, bedrock_client, seed_files
from wedding_api import logs
from wedding_api.providers import BillReaderUnavailable, BillUnreadable, ProviderError
from wedding_api.providers.bedrock import BedrockBillReader, build_bedrock_bill_reader, check_india_profile
from wedding_api.providers.bill_reading_prompt import PROMPT, TOOL_NAME, TOOL_SCHEMA
from wedding_api.providers.bill_reader_log import LoggedBillReader
from wedding_api.providers.fake import SEED_ANSWERS
from wedding_api.seed_bills import FOLIO_LINES, SEED_BILLS, sha256
from wedding_api.seed_data import KNOWN_SEED_GUEST

FOLIO = SEED_BILLS["hotel-folio.pdf"][1]
CAB = SEED_BILLS["cab-bill.png"][1]
FOLIO_ANSWER = SEED_ANSWERS[sha256(FOLIO)]


@pytest.fixture
def client(monkeypatch, app_env):
    return bedrock_client(monkeypatch)


def tool_answer(answer, stop="tool_use", content=None):
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": content
                if content is not None
                else [{"toolUse": {"toolUseId": "tooluse_1", "name": TOOL_NAME, "input": answer}}],
            }
        },
        "stopReason": stop,
        "usage": {"inputTokens": 1500, "outputTokens": 400, "totalTokens": 1900},
        "metrics": {"latencyMs": 900},
    }


def expected_request(blocks):
    return {
        "modelId": INDIA_PROFILE,
        "messages": [{"role": "user", "content": [*blocks, {"text": PROMPT}]}],
        "inferenceConfig": {"maxTokens": 8192, "temperature": 0},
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


def count_calls(client):
    calls = []
    client.meta.events.register("before-parameter-build.bedrock-runtime.Converse", lambda **_: calls.append(1))
    return calls


def test_the_request_holds_only_the_files_and_the_fixed_prompt(client):
    files = [("application/pdf", FOLIO), ("image/png", CAB), ("image/jpeg", b"\xff\xd8\xff\xe0jpeg"), ("image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8 ")]
    blocks = [
        {"document": {"format": "pdf", "name": "bill file 1", "source": {"bytes": FOLIO}}},
        {"image": {"format": "png", "source": {"bytes": CAB}}},
        {"image": {"format": "jpeg", "source": {"bytes": files[2][1]}}},
        {"image": {"format": "webp", "source": {"bytes": files[3][1]}}},
    ]
    with Stubber(client) as stub:
        stub.add_response("converse", tool_answer(FOLIO_ANSWER), expected_request(blocks))
        reading = BedrockBillReader(client, INDIA_PROFILE).read(files)
        stub.assert_no_pending_responses()

    assert reading.vendor_name == "Hotel Invented Residency"
    assert (reading.input_tokens, reading.output_tokens) == (1500, 400)


def test_the_call_goes_to_mumbai_with_the_india_profile_and_no_retries(monkeypatch, app_env):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")  # ignored: Bill Reading is always Mumbai

    reader = build_bedrock_bill_reader(INDIA_PROFILE)

    client = reader.client
    assert client.meta.region_name == "ap-south-1"
    assert client.meta.endpoint_url == "https://bedrock-runtime.ap-south-1.amazonaws.com"
    assert client.meta.config.retries["total_max_attempts"] == 1
    assert reader.profile_id == INDIA_PROFILE


@pytest.mark.parametrize(
    "profile",
    [
        "apac.anthropic.claude-test-v1:0",
        "global.anthropic.claude-test-v1:0",
        "us.anthropic.claude-test-v1:0",
        "eu.anthropic.claude-test-v1:0",
        "anthropic.claude-test-v1:0",  # a bare model id: no India profile
        "in.openai.gpt-test",
        "arn:aws:bedrock:ap-south-1:111122223333:inference-profile/apac.anthropic.claude-test-v1:0",
        "in.anthropic.",
        "",
        " in.anthropic.claude-test-v1:0",
    ],
)
def test_any_profile_but_the_india_one_is_refused(client, profile):
    with pytest.raises(ProviderError, match="India"):
        check_india_profile(profile)
    with pytest.raises(ProviderError, match="India"):
        BedrockBillReader(client, profile)


def test_the_india_profile_is_accepted_also_as_an_arn(client):
    check_india_profile(INDIA_PROFILE)
    check_india_profile(f"arn:aws:bedrock:ap-south-1:111122223333:inference-profile/{INDIA_PROFILE}")


def test_a_client_outside_mumbai_is_refused(monkeypatch, app_env):
    import boto3

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    for region in ("ap-south-2", "us-east-1", "ap-southeast-1"):
        with pytest.raises(ProviderError, match="ap-south-1"):
            BedrockBillReader(boto3.client("bedrock-runtime", region_name=region), INDIA_PROFILE)


@pytest.mark.parametrize(
    "code",
    [
        "ThrottlingException", "ServiceUnavailableException", "InternalServerException", "ModelTimeoutException",
        "ModelNotReadyException", "ModelErrorException", "AccessDeniedException", "ResourceNotFoundException",
        "ServiceQuotaExceededException",
    ],
)
def test_service_errors_raise_unavailable_after_exactly_one_call(client, code):
    calls = count_calls(client)
    with Stubber(client) as stub:
        stub.add_client_error("converse", service_error_code=code, http_status_code=429 if "Throttl" in code else 500)
        with pytest.raises(BillReaderUnavailable) as raised:
            BedrockBillReader(client, INDIA_PROFILE).read(seed_files("hotel-folio.pdf"))
        stub.assert_no_pending_responses()

    assert len(calls) == 1
    assert raised.value.kind in {"throttled", "service", "access", "model"}


def test_a_request_bedrock_refuses_as_invalid_is_unreadable_not_retried(client):
    calls = count_calls(client)
    with Stubber(client) as stub:
        stub.add_client_error("converse", service_error_code="ValidationException", http_status_code=400)
        with pytest.raises(BillUnreadable):
            BedrockBillReader(client, INDIA_PROFILE).read(seed_files("hotel-folio.pdf"))

    assert len(calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        EndpointConnectionError(endpoint_url="https://bedrock-runtime.ap-south-1.amazonaws.com"),
        ReadTimeoutError(endpoint_url="https://bedrock-runtime.ap-south-1.amazonaws.com"),
    ],
)
def test_network_failures_raise_unavailable(client, failure):
    calls = []

    def fail(**_):
        calls.append(1)
        raise failure

    client.meta.events.register("before-call.bedrock-runtime.Converse", fail)

    with pytest.raises(BillReaderUnavailable) as raised:
        BedrockBillReader(client, INDIA_PROFILE).read(seed_files("hotel-folio.pdf"))

    assert len(calls) == 1
    assert raised.value.kind == "network"


def broken(**changes):
    answer = {**FOLIO_ANSWER, **changes}
    return {k: v for k, v in answer.items() if v is not ...}


@pytest.mark.parametrize(
    "response",
    [
        pytest.param(tool_answer(None, content=[{"text": "Here is the bill..."}], stop="end_turn"), id="no tool use"),
        pytest.param(tool_answer(FOLIO_ANSWER, stop="max_tokens"), id="cut off"),
        pytest.param(tool_answer(broken(readable=False)), id="model says unreadable"),
        pytest.param(tool_answer(broken(readable=...)), id="readable missing"),
        pytest.param(tool_answer(broken(line_items="lots")), id="line items not a list"),
        pytest.param(tool_answer(broken(invoice_date="14/02/2027")), id="date not ISO"),
        pytest.param(tool_answer(broken(total=-5)), id="negative total"),
        pytest.param(tool_answer(broken(total="21,280")), id="total as text"),
        pytest.param(tool_answer(broken(total=True)), id="total as boolean"),
        pytest.param(tool_answer(broken(total=21280.005)), id="fraction of a paisa"),
        pytest.param(tool_answer(broken(suggested_category="jewellery")), id="unknown category"),
        pytest.param(tool_answer(broken(confidence={"total": "maybe"})), id="unknown confidence"),
        pytest.param(tool_answer(broken(vendor_name=["x"])), id="vendor not text"),
        pytest.param(tool_answer(broken(vendor_name="x" * 501)), id="text too long"),
    ],
)
def test_malformed_answers_raise_unreadable(client, response):
    with Stubber(client) as stub:
        stub.add_response("converse", response)
        with pytest.raises(BillUnreadable):
            BedrockBillReader(client, INDIA_PROFILE).read(seed_files("hotel-folio.pdf"))


def test_a_field_the_model_left_out_of_its_confidence_is_unsure(client):
    answer = {**FOLIO_ANSWER, "confidence": {"vendor_name": "sure"}}
    with Stubber(client) as stub:
        stub.add_response("converse", tool_answer(answer))
        reading = BedrockBillReader(client, INDIA_PROFILE).read(seed_files("hotel-folio.pdf"))

    assert "vendor_name" not in reading.unsure_fields()
    assert {"total", "gstin", "line_items", "invoice_number"} <= reading.unsure_fields()


def test_the_prompt_and_schema_name_no_wedding_data():
    text = PROMPT + repr(TOOL_SCHEMA)
    assert KNOWN_SEED_GUEST["name"] not in text
    for word in ("Household", "Guest list", "Health", "Aadhaar"):
        assert word not in text


def test_reading_logs_only_ids_counts_and_outcomes(client):
    reader = LoggedBillReader(BedrockBillReader(client, INDIA_PROFILE))
    with Stubber(client) as stub, logs.capture() as lines:
        stub.add_response("converse", tool_answer(FOLIO_ANSWER))
        stub.add_client_error("converse", service_error_code="ThrottlingException", http_status_code=429)
        reader.read(seed_files("hotel-folio.pdf"))
        with pytest.raises(BillReaderUnavailable):
            reader.read(seed_files("hotel-folio.pdf"))

    events = [line for line in lines if line["event"] == "bill reading"]
    assert [e["outcome"] for e in events] == ["read", "unavailable"]
    assert events[0]["provider"] == "bedrock"
    assert (events[0]["files"], events[0]["pages"], events[0]["input_tokens"], events[0]["output_tokens"]) == (1, 1, 1500, 400)
    assert events[1]["error_kind"] == "throttled" and events[1]["level"] == "warning"
    assert all(isinstance(e["duration_ms"], (int, float)) for e in events)
    everything = repr(lines)
    for secret in (KNOWN_SEED_GUEST["name"], "Hotel Invented Residency", "HIR-0042", "29AAACI1234F1Z5", "21280", "2128000", PROMPT[:40]):
        assert secret not in everything
    for line in FOLIO_LINES:
        assert line not in everything
    assert hashlib.sha256(FOLIO).hexdigest() not in everything
    assert base64.b64encode(FOLIO[:30]).decode() not in everything


def test_the_stand_in_is_a_faithful_model_of_the_request(client):
    """The contract suite's stand-in sees the same request as the Stubber test above."""
    stand_in = ModelStandIn(client)

    BedrockBillReader(client, INDIA_PROFILE).read(seed_files("cab-bill.png"))

    (request,) = stand_in.requests
    assert request["modelId"] == INDIA_PROFILE
    assert request["messages"][0]["content"][-1] == {"text": PROMPT}
    assert set(request) == {"modelId", "messages", "inferenceConfig", "toolConfig"}
