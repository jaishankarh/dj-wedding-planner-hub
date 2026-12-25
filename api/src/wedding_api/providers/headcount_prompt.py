"""The Headcount suggestion's fixed prompt and the reading of its answer (Spec 6c.1, #310). Pure.

The model is asked for JSON in plain text, not a forced tool: the model is configuration, and the
newest ones refuse a forced tool choice and sampling settings, so neither is sent.
"""

from __future__ import annotations

import json
import re

from . import HeadcountSuggestion, HeadcountUnavailable

EXPLANATION_MAX = 600

PROMPT = """You estimate how many people will attend one ceremony of an Indian wedding, for a caterer's order.
The user message is JSON holding only counts. `buckets` groups the invited Guests by Side of the family, whether
they live in the ceremony's city (`local`) and how their Household answered for other ceremonies (`elsewhere`).
In each, `attending` have said yes, `not_attending` have said no and `unanswered` have not said; `diet`,
`food_need` and `age_group` count all of the bucket's invited. `days_to_ceremony` and `days_to_rsvp_deadline`
count from today (negative: passed; null: no date yet).
Estimate the total number attending: everyone already attending plus those of the unanswered likely to come.
Reply with JSON only, no other text: {"expected": <whole number>, "explanation": "<at most two short sentences in
plain English saying what drove the number>"}"""


def parse_answer(text: str, aggregates: dict) -> HeadcountSuggestion | HeadcountUnavailable:
    """The number must lie between those attending and everyone who could still come."""
    bad = HeadcountUnavailable("bad_answer")
    found = re.search(r"\{.*\}", text, re.DOTALL)
    if found is None:
        return bad
    try:
        answer = json.loads(found.group(0))
    except json.JSONDecodeError:
        return bad
    if not isinstance(answer, dict):
        return bad
    number, explanation = answer.get("expected"), answer.get("explanation")
    attending = sum(b["attending"] for b in aggregates["buckets"])
    most = attending + sum(b["unanswered"] for b in aggregates["buckets"])
    if not isinstance(number, int) or isinstance(number, bool) or not attending <= number <= most:
        return bad
    if not isinstance(explanation, str) or not explanation.strip():
        return bad
    return HeadcountSuggestion(number, explanation.strip()[:EXPLANATION_MAX])
