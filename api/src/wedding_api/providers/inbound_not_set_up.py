"""The inbound provider outside dev until SES receiving lands (Spec 5.3, #289).

Nothing is received yet in staging or production, so there is nothing to fetch: every call says so.
The SES adapter (S3 object written by the receipt rule, SES verdicts) replaces this in #289.
"""

from __future__ import annotations

from . import ProviderError, ReceivedEmail


class NotSetUpInbound:
    provider = "aws"

    def fetch(self, provider_message_id: str) -> ReceivedEmail:
        raise ProviderError("receiving email is not set up yet (Spec 5.3, #289)")
