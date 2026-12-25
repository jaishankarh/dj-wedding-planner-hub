"""The Headcount estimator on Claude through Amazon Bedrock (Spec 6c.1, #310; ADR-018).

One `Converse` call in Mumbai to the **India geographic inference profile** (`in.anthropic.…`), which
serves only in Mumbai and Hyderabad, with the fixed prompt and the allow-listed aggregates and nothing
else. Only when the caller allows it (the Super Admin's setting, off by default) and a fallback profile
is configured, an India call that found the profile unavailable (timeout, connection, service or
throttling error; never a bad answer or a refused request) is followed by one call to the **global**
profile (`global.anthropic.…`, outside India). One attempt each, 10 seconds, no botocore retries.

A suggestion is cached in this process by the aggregates' fingerprint, so reopening a page doesn't call
again; failures aren't cached, and an answer from outside India is reused only while the fallback is
still allowed. Every failure is `HeadcountUnavailable`; nothing here logs (`headcount_log.py` does).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import OrderedDict
from dataclasses import replace

from . import HeadcountSuggestion, HeadcountUnavailable, ProviderError
from .headcount_prompt import PROMPT, parse_answer

REGION = "ap-south-1"
NOT_SET_UP = "unset"  # the stack's placeholder until model access is enabled (#312)
MAX_TOKENS = 4096  # room for a model that thinks first
TIMEOUT_SECONDS = 10
CONNECT_TIMEOUT_SECONDS = 3
CACHE_SIZE = 128

_INDIA = re.compile(r"^in\.anthropic\.[a-z0-9][a-z0-9.:-]*$")
_GLOBAL = re.compile(r"^global\.anthropic\.[a-z0-9][a-z0-9.:-]*$")
_UNAVAILABLE = {
    "ThrottlingException": "throttled",
    "ServiceQuotaExceededException": "throttled",
    "ModelNotReadyException": "model",
    "ModelTimeoutException": "timeout",
    "ModelErrorException": "model",
    "ValidationException": "model",  # this model doesn't take the request: fix the configuration
    "AccessDeniedException": "access",  # model access not enabled, or IAM
    "ResourceNotFoundException": "access",
}
# Why India's profile may count as unavailable, so that the fallback may be tried. A refusal of the
# request (configuration, access, model error) or a bad answer never takes the counts outside India.
_FALL_BACK = frozenset({"throttled", "timeout", "network", "service"})


def check_profiles(profile_id: str, fallback_profile_id: str | None = None) -> None:
    if not _INDIA.fullmatch(profile_id or ""):
        raise ProviderError("Headcount suggestions use the India inference profile (in.anthropic.…) first (ADR-018)")
    if fallback_profile_id is not None and not _GLOBAL.fullmatch(fallback_profile_id):
        raise ProviderError("the Headcount fallback is a global inference profile (global.anthropic.…)")


def _key(aggregates: dict) -> str:
    """The same for the same counts: bucket ids, made per request, are left out."""
    buckets = sorted(
        json.dumps({k: v for k, v in b.items() if k != "bucket"}, sort_keys=True) for b in aggregates["buckets"]
    )
    return hashlib.sha256(json.dumps({**aggregates, "buckets": buckets}, sort_keys=True).encode()).hexdigest()


class BedrockHeadcountEstimator:
    provider = "bedrock"

    def __init__(self, client, profile_id: str, fallback_profile_id: str | None = None):
        check_profiles(profile_id, fallback_profile_id)
        if client.meta.region_name != REGION:
            raise ProviderError(f"Headcount suggestions call Bedrock in {REGION} only (ADR-018)")
        self.client = client
        self.profile_id, self.fallback_profile_id = profile_id, fallback_profile_id
        self._cache: OrderedDict[str, HeadcountSuggestion] = OrderedDict()

    def suggest(self, aggregates: dict, allow_fallback: bool = False):
        key = _key(aggregates)
        known = self._cache.get(key)
        if known is not None and (allow_fallback or not known.outside_india):
            self._cache.move_to_end(key)
            return replace(known, cached=True, fell_back_from=None)
        found = self._ask(self.profile_id, aggregates)
        unavailable = isinstance(found, HeadcountUnavailable) and found.reason in _FALL_BACK
        if unavailable and allow_fallback and self.fallback_profile_id:
            why = found.reason
            found = self._ask(self.fallback_profile_id, aggregates)
            if isinstance(found, HeadcountSuggestion):
                found = replace(found, outside_india=True, fell_back_from=why)
        if isinstance(found, HeadcountSuggestion):
            self._cache[key] = found
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return found

    def _ask(self, profile_id: str, aggregates: dict):
        from botocore.exceptions import BotoCoreError, ClientError, ConnectTimeoutError, ReadTimeoutError

        try:
            response = self.client.converse(
                modelId=profile_id,
                system=[{"text": PROMPT}],
                messages=[{"role": "user", "content": [{"text": json.dumps(aggregates, sort_keys=True)}]}],
                inferenceConfig={"maxTokens": MAX_TOKENS},
            )
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "")
            return HeadcountUnavailable(_UNAVAILABLE.get(code, "service"))
        except (ReadTimeoutError, ConnectTimeoutError):
            return HeadcountUnavailable("timeout")
        except BotoCoreError:
            return HeadcountUnavailable("network")
        if response.get("stopReason") != "end_turn":
            return HeadcountUnavailable("bad_answer")
        content = response.get("output", {}).get("message", {}).get("content", [])
        return parse_answer("".join(block.get("text", "") for block in content), aggregates)


class UnavailableHeadcountEstimator:
    """No model to call: the parameters are still the stack's placeholder, or don't fit together."""

    provider = "bedrock"

    def __init__(self, reason: str):
        self.reason = reason

    def suggest(self, aggregates: dict, allow_fallback: bool = False):
        return HeadcountUnavailable(self.reason)


def build_bedrock_headcount_estimator(profile_id: str, fallback_profile_id: str | None = None):
    import boto3
    from botocore.config import Config

    config = Config(
        region_name=REGION,
        retries={"total_max_attempts": 1, "mode": "standard"},
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
        read_timeout=TIMEOUT_SECONDS,
    )
    client = boto3.client("bedrock-runtime", region_name=REGION, config=config)
    return BedrockHeadcountEstimator(client, profile_id, fallback_profile_id)
