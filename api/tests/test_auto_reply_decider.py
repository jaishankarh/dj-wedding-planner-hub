"""The Auto-Reply decider (Spec 5.3, #290): a pure table of what goes back to a Reply."""

from datetime import UTC, datetime, timedelta

import pytest

from wedding_api.auto_reply import decide

NOW = datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
ORDINARY = dict(
    match="matched", sender="ravi@seed.invalid", headers={}, spam="pass", dmarc="pass",
    account="wedding_domain", last_sent_at=None, now=NOW, own_domain="wedding.invalid",
    sent_today=0, unmatched_today=0,
)


def answer(**changes):
    return decide(**{**ORDINARY, **changes})


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({}, "link_and_help"),
        ({"match": "unmatched_none"}, "help_only"),
        ({"match": "unmatched_several"}, "help_only"),
        # no verdict to go on is not a failure
        ({"spam": "gray", "dmarc": "gray"}, "link_and_help"),
        ({"headers": {"auto-submitted": "no"}}, "link_and_help"),
        ({"headers": {"precedence": "first-class"}}, "link_and_help"),
        ({"last_sent_at": NOW - timedelta(hours=24)}, "link_and_help"),
        ({"last_sent_at": NOW - timedelta(hours=23, minutes=59)}, "none"),
        ({"last_sent_at": NOW}, "none"),
        ({"account": "gmail"}, "none"),
        ({"spam": "fail"}, "none"),
        ({"dmarc": "fail"}, "none"),
        ({"dmarc": "fail", "match": "unmatched_none"}, "none"),
        ({"headers": {"auto-submitted": "auto-replied"}}, "none"),
        ({"headers": {"auto-submitted": "Auto-Generated; owner-email=x@y.invalid"}}, "none"),
        ({"headers": {"precedence": "Bulk"}}, "none"),
        ({"headers": {"precedence": "list"}}, "none"),
        ({"headers": {"precedence": "junk"}}, "none"),
        ({"headers": {"list-id": "<news.example.invalid>"}}, "none"),
        ({"headers": {"return-path": "<>"}}, "none"),
        ({"sender": ""}, "none"),
        ({"sender": "mailer-daemon@seed.invalid"}, "none"),
        ({"sender": "postmaster@seed.invalid"}, "none"),
        ({"sender": "no-reply@seed.invalid"}, "none"),
        ({"sender": "noreply@seed.invalid"}, "none"),
        # our own addresses: two of our mailboxes would answer each other for ever
        ({"sender": "rsvp@wedding.invalid"}, "none"),
        ({"sender": "invites@wedding.invalid"}, "none"),
        # the wedding's daily limit: 100 in all, of them 30 to senders who matched no Household
        ({"sent_today": 99}, "link_and_help"),
        ({"sent_today": 100}, "none"),
        ({"match": "unmatched_none", "sent_today": 99, "unmatched_today": 29}, "help_only"),
        ({"match": "unmatched_none", "sent_today": 100}, "none"),
        ({"match": "unmatched_none", "sent_today": 30, "unmatched_today": 30}, "none"),
        ({"match": "unmatched_several", "sent_today": 30, "unmatched_today": 30}, "none"),
        ({"sent_today": 30, "unmatched_today": 30}, "link_and_help"),
    ],
)
def test_the_decider(changes, expected):
    assert answer(**changes) == expected
