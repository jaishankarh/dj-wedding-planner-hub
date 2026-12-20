"""What S3 checks on a browser POST upload, for the moto-backed contract tests.

moto stores any POST it is sent without checking its policy, so the AWS harness checks
the form here first, the way S3 does (AWS docs, "Browser-based uploads using POST"):
the policy's signature (SigV4, with the test secret), its expiration, every condition,
and that every submitted field is covered by a condition. Only a form that passes goes
on to moto. Refusals answer 403, like S3.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timezone

# Fields S3 doesn't require a condition for.
EXEMPT = {"policy", "x-amz-signature", "file"}


def _signing_key(secret: str, date: str, region: str, service: str) -> bytes:
    key = ("AWS4" + secret).encode()
    for part in (date, region, service, "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    return key


def refusal(fields: dict[str, str], bucket: str, size: int, now: float, secret: str) -> str | None:
    """Why S3 would refuse this POST, or None if it would accept it."""
    policy_b64 = fields.get("policy", "")
    credential = fields.get("x-amz-credential", "")
    try:
        _, date, region, service, _ = credential.split("/")
    except ValueError:
        return "bad credential"
    expected = hmac.new(_signing_key(secret, date, region, service), policy_b64.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, fields.get("x-amz-signature", "")):
        return "signature does not match"
    policy = json.loads(base64.b64decode(policy_b64))
    expires = datetime.strptime(policy["expiration"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if now >= expires.timestamp():
        return "policy expired"

    values = {k.lower(): v for k, v in fields.items()}
    values["bucket"] = bucket
    covered = set()
    for condition in policy["conditions"]:
        if isinstance(condition, dict):
            ((name, wanted),) = condition.items()
            name = name.lower()
            covered.add(name)
            if values.get(name) != wanted:
                return f"condition failed: {name}"
        elif condition[0] == "content-length-range":
            low, high = int(condition[1]), int(condition[2])
            if not low <= size <= high:
                return "content length out of range"
        elif condition[0] in ("eq", "starts-with"):
            name = condition[1].lstrip("$").lower()
            covered.add(name)
            value = values.get(name, "")
            ok = value == condition[2] if condition[0] == "eq" else value.startswith(condition[2])
            if not ok:
                return f"condition failed: {name}"
        else:
            return f"unknown condition {condition[0]}"
    extra = {k.lower() for k in fields} - EXEMPT - covered - {"bucket"}
    extra = {name for name in extra if not name.startswith("x-ignore-")}
    if extra:
        return f"fields not in the policy: {sorted(extra)}"
    return None
