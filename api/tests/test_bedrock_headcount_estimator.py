"""The Bedrock headcount estimator against a stubbed client (Spec 6c.1, #310; ADR-018). Nothing reaches AWS."""

import json

import boto3
import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.stub import Stubber

from wedding_api import logs
from wedding_api.providers import HeadcountSuggestion, HeadcountUnavailable, ProviderError
from wedding_api.providers.bedrock_headcount import (
    BedrockHeadcountEstimator,
    build_bedrock_headcount_estimator,
)
from wedding_api.providers.headcount_log import LoggedHeadcountEstimator
from wedding_api.providers.registry import build_headcount_estimator
from wedding_api.settings import load_settings

MODEL = "anthropic.claude-test-v1:0"
INDIA = f"in.{MODEL}"
GLOBAL = f"global.{MODEL}"
AGGREGATES = {
    "days_to_ceremony": 30,
    "days_to_rsvp_deadline": 9,
    "buckets": [{"bucket": "ab12cd34", "side": "bride", "local": True, "attending": 6, "unanswered": 4}],
}
ANSWER = {"expected": 9, "explanation": "Most local Households that haven't answered tend to come."}


@pytest.fixture(autouse=True)
def fake_keys(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")


class Stub:
    def __init__(self):
        self.client = boto3.client("bedrock-runtime", region_name="ap-south-1")
        self.stubber = Stubber(self.client)
        self.stubber.activate()
        self.sent: list[dict] = []
        self.client.meta.events.register(
            "before-parameter-build.bedrock-runtime.Converse", lambda params, **_: self.sent.append(params)
        )

    def answers(self, text=None, stop="end_turn"):
        text = json.dumps(ANSWER) if text is None else text
        content = [{"reasoningContent": {"reasoningText": {"text": "thinking", "signature": "x"}}}, {"text": text}]
        self.stubber.add_response(
            "converse",
            {
                "output": {"message": {"role": "assistant", "content": content}},
                "stopReason": stop,
                "usage": {"inputTokens": 10, "outputTokens": 10, "totalTokens": 20},
                "metrics": {"latencyMs": 5},
            },
        )

    def fails(self, code):
        self.stubber.add_client_error("converse", service_error_code=code)

    def models(self):
        return [r["modelId"] for r in self.sent]


@pytest.fixture
def stub():
    return Stub()


def estimator(stub, fallback=GLOBAL):
    return BedrockHeadcountEstimator(stub.client, INDIA, fallback)


def test_the_request_goes_to_the_india_profile_and_holds_only_the_prompt_and_the_aggregates(stub):
    stub.answers()

    found = estimator(stub).suggest(AGGREGATES)

    assert found == HeadcountSuggestion(9, ANSWER["explanation"])
    (request,) = stub.sent
    assert set(request) == {"modelId", "system", "messages", "inferenceConfig"}
    assert request["modelId"] == INDIA and set(request["inferenceConfig"]) == {"maxTokens"}
    ((role, content),) = [(m["role"], m["content"]) for m in request["messages"]]
    assert role == "user" and json.loads(content[0]["text"]) == AGGREGATES and len(content) == 1


def test_the_same_aggregates_are_asked_about_once(stub):
    stub.answers()
    one = estimator(stub)

    first = one.suggest(AGGREGATES)
    renamed = {**AGGREGATES, "buckets": [{**AGGREGATES["buckets"][0], "bucket": "ffffffff"}]}  # ids are per request
    again = one.suggest(renamed)

    assert (first.cached, again.cached, again.number, len(stub.sent)) == (False, True, 9, 1)


def test_nothing_goes_outside_india_unless_the_fallback_is_switched_on(stub):
    stub.fails("ThrottlingException")

    assert estimator(stub).suggest(AGGREGATES) == HeadcountUnavailable("throttled")
    assert stub.models() == [INDIA]


def test_switched_on_the_fallback_is_tried_after_india_fails(stub):
    stub.fails("ServiceUnavailableException")
    stub.answers()

    found = estimator(stub).suggest(AGGREGATES, allow_fallback=True)

    assert (found.number, found.outside_india, found.fell_back_from) == (9, True, "service")
    assert stub.models() == [INDIA, GLOBAL]


@pytest.mark.parametrize("code", ["ThrottlingException", "InternalServerException", "ModelTimeoutException"])
def test_the_fallback_is_for_an_unavailable_india_profile(stub, code):
    stub.fails(code)
    stub.answers()

    assert estimator(stub).suggest(AGGREGATES, allow_fallback=True).outside_india
    assert stub.models() == [INDIA, GLOBAL]


@pytest.mark.parametrize("code", ["ValidationException", "AccessDeniedException", "ModelErrorException"])
def test_a_refusal_by_india_never_goes_outside_india(stub, code):
    stub.fails(code)

    assert isinstance(estimator(stub).suggest(AGGREGATES, allow_fallback=True), HeadcountUnavailable)
    assert stub.models() == [INDIA]


@pytest.mark.parametrize("text, stop", [("About nine.", "end_turn"), (json.dumps(ANSWER), "max_tokens")])
def test_a_bad_answer_from_india_never_goes_outside_india(stub, text, stop):
    stub.answers(text, stop)

    assert estimator(stub).suggest(AGGREGATES, allow_fallback=True) == HeadcountUnavailable("bad_answer")
    assert stub.models() == [INDIA]


def test_switched_on_but_no_fallback_profile_is_configured(stub):
    stub.fails("ThrottlingException")

    assert estimator(stub, fallback=None).suggest(AGGREGATES, allow_fallback=True) == HeadcountUnavailable("throttled")
    assert stub.models() == [INDIA]


def test_a_fallback_answer_is_not_reused_once_the_switch_is_off(stub):
    stub.fails("ThrottlingException")
    stub.answers()
    stub.fails("ThrottlingException")
    one = estimator(stub)

    one.suggest(AGGREGATES, allow_fallback=True)

    assert one.suggest(AGGREGATES) == HeadcountUnavailable("throttled")


def test_a_failure_is_not_cached(stub):
    stub.fails("InternalServerException")
    stub.answers()
    one = estimator(stub)

    assert one.suggest(AGGREGATES) == HeadcountUnavailable("service")
    assert one.suggest(AGGREGATES).number == 9


def test_a_timeout_is_unavailable(stub, monkeypatch):
    def slow(**_):
        raise ReadTimeoutError(endpoint_url="https://bedrock.invalid")

    monkeypatch.setattr(stub.client, "converse", slow)

    assert estimator(stub).suggest(AGGREGATES) == HeadcountUnavailable("timeout")


@pytest.mark.parametrize(
    "text, stop",
    [
        ("About nine.", "end_turn"),
        (json.dumps({"expected": "9", "explanation": "x"}), "end_turn"),
        (json.dumps({"expected": 9, "explanation": "  "}), "end_turn"),
        (json.dumps({"expected": 5, "explanation": "fewer than already attend"}), "end_turn"),
        (json.dumps({"expected": 11, "explanation": "more than could come"}), "end_turn"),
        (json.dumps(ANSWER), "max_tokens"),
    ],
)
def test_an_answer_that_is_not_a_sensible_number_and_reason_is_unavailable(stub, text, stop):
    stub.answers(text, stop)

    assert estimator(stub).suggest(AGGREGATES) == HeadcountUnavailable("bad_answer")


def test_an_answer_wrapped_in_a_code_fence_is_read(stub):
    stub.answers(f"```json\n{json.dumps(ANSWER)}\n```")

    assert estimator(stub).suggest(AGGREGATES).number == 9


def test_the_client_is_in_mumbai_with_one_attempt_and_ten_seconds():
    built = build_bedrock_headcount_estimator(INDIA, GLOBAL)

    config = built.client.meta.config
    assert built.client.meta.region_name == "ap-south-1"
    assert (config.read_timeout, config.retries["total_max_attempts"]) == (10, 1)


@pytest.mark.parametrize("profile, fallback", [(GLOBAL, None), (f"apac.{MODEL}", None), (INDIA, INDIA), (INDIA, f"apac.{MODEL}")])
def test_a_profile_in_the_wrong_place_is_refused(stub, profile, fallback):
    with pytest.raises(ProviderError):
        BedrockHeadcountEstimator(stub.client, profile, fallback)


def settings(**parameters):
    return load_settings(
        {"APP_ENV": "staging", **parameters}, ssm_client=_EmptySsm()
    )


class _EmptySsm:
    def get_paginator(self, _):
        return self

    def paginate(self, **_):
        return [{"Parameters": []}]


@pytest.mark.parametrize(
    "parameters, reason",
    [
        ({}, "not_set_up"),
        ({"HEADCOUNT_MODEL_ID": "unset", "HEADCOUNT_PROFILE_ID": "unset"}, "not_set_up"),
        ({"HEADCOUNT_MODEL_ID": MODEL}, "not_set_up"),
        ({"HEADCOUNT_MODEL_ID": "anthropic.other", "HEADCOUNT_PROFILE_ID": INDIA}, "misconfigured"),
        ({"HEADCOUNT_MODEL_ID": MODEL, "HEADCOUNT_PROFILE_ID": GLOBAL}, "misconfigured"),
    ],
)
def test_until_a_model_is_set_up_properly_nothing_is_called(parameters, reason):
    built = build_headcount_estimator(settings(**parameters))

    assert built.suggest(AGGREGATES, allow_fallback=True) == HeadcountUnavailable(reason)


def test_the_configured_profiles_reach_the_adapter():
    built = build_headcount_estimator(
        settings(HEADCOUNT_MODEL_ID=MODEL, HEADCOUNT_PROFILE_ID=INDIA, HEADCOUNT_FALLBACK_PROFILE_ID="unset")
    )

    assert (built.inner.profile_id, built.inner.fallback_profile_id) == (INDIA, None)


def test_the_log_line_says_how_it_went_and_never_what_was_said(stub):
    stub.answers()
    one = LoggedHeadcountEstimator(estimator(stub))
    lines = []

    with logs.watch(lines.append):
        one.suggest(AGGREGATES)
        one.suggest(AGGREGATES)

    said = [line for line in lines if line["event"] == "headcount estimate"]
    assert [(s["provider"], s["outcome"], s["cache_hit"], s["outside_india"]) for s in said] == [
        ("bedrock", "ok", False, False), ("bedrock", "ok", True, False),
    ]
    assert all("duration_ms" in s for s in said)
    text = json.dumps(lines)
    assert "Households" not in text and "buckets" not in text and "ab12cd34" not in text
