"""The de-identified aggregates an AI model may see (Spec 6c.1, #310; ADR-018). Pure functions."""

import json
import uuid

from wedding_api import headcount_ai
from wedding_api.headcounts import InvitedGuest

CITY = "Bengaluru"


def guest(side="bride", answer=None, *, diet="veg", needs=(), age="adult", home="Bengaluru", elsewhere=()):
    return InvitedGuest(
        uuid.uuid4(), uuid.uuid4(), side, diet, tuple(needs), age, answer, side, home, frozenset(elsewhere),
        uuid.uuid4(), frozenset({uuid.uuid4()}),
    )


GUESTS = [
    guest(answer="attending", diet="jain", needs=["no_sugar"]),
    guest(answer=None, age="child"),
    guest(answer="not_attending", diet="non_veg"),
    guest("groom", None, home="Mysuru", elsewhere={"attending", "not_attending"}),
]


def build(guests=GUESTS, kind="seats", include_infants=False, **over):
    values = {"city": CITY, "days_to_ceremony": 40, "days_to_rsvp_deadline": 19, **over}
    return headcount_ai.aggregates(guests, kind, include_infants, **values)


def bucket(found, side, local, elsewhere):
    (one,) = [b for b in found["buckets"] if (b["side"], b["local"], b["elsewhere"]) == (side, local, elsewhere)]
    return one


def test_buckets_count_by_side_local_and_answers_elsewhere():
    found = build()

    assert (found["days_to_ceremony"], found["days_to_rsvp_deadline"], len(found["buckets"])) == (40, 19, 2)
    bride = bucket(found, "bride", True, "none")
    bride.pop("bucket")
    assert bride == {
        "side": "bride", "local": True, "elsewhere": "none",
        "invited": 3, "attending": 1, "not_attending": 1, "unanswered": 1,
        "diet": {"veg": 1, "non_veg": 1, "jain": 1},
        "food_need": {"no_sugar": 1, "low_salt": 0, "satvik": 0, "vegan": 0},
        "age_group": {"infant": 0, "child": 1, "teen": 0, "adult": 2},
    }
    assert bucket(found, "groom", False, "mixed")["unanswered"] == 1


def test_bucket_ids_are_made_afresh_for_each_request_and_name_nobody():
    first, second = build(), build()

    ids = [b["bucket"] for b in first["buckets"]]
    assert len(set(ids)) == len(ids) and set(ids).isdisjoint(b["bucket"] for b in second["buckets"])
    sent = json.dumps(first)
    for g in GUESTS:
        for identifier in (g.guest_id, g.household_id, g.proposer_id, *g.circles):
            assert str(identifier) not in sent and identifier.hex not in sent
    assert "Mysuru" not in sent and "Bengaluru" not in sent


def test_infants_are_left_out_wherever_the_item_leaves_them_out():
    infant = guest(age="infant")
    for kind, include, invited in (("meals", False, 3), ("meals", True, 3), ("seats", False, 3), ("seats", True, 4)):
        found = build([*GUESTS, infant], kind, include)
        assert bucket(found, "bride", True, "none")["invited"] == invited, (kind, include)


def paths(value, prefix=""):
    if isinstance(value, dict):
        for key, child in value.items():
            name = f"{prefix}{key}"
            yield name
            yield from paths(child, f"{name}.")
    elif isinstance(value, list):
        for child in value:
            yield from paths(child, prefix)


def test_every_field_the_builder_emits_is_on_the_allow_list():
    assert set(paths(build())) == headcount_ai.HEADCOUNT_AI_FIELDS


def test_the_builder_emits_nothing_the_allow_list_would_drop():
    """A field added to the builder but not to HEADCOUNT_AI_FIELDS fails here."""
    built = headcount_ai.unfiltered(GUESTS, city=CITY, days_to_ceremony=40, days_to_rsvp_deadline=19)

    assert headcount_ai.allow_listed(built) == built


def test_a_field_not_on_the_allow_list_is_dropped():
    built = build()
    sneaked = {**built, "city": CITY, "buckets": [{**built["buckets"][0], "household_id": "x", "diet": {"veg": 1, "keto": 2}}]}

    (only,) = headcount_ai.allow_listed(sneaked)["buckets"]
    assert "city" not in headcount_ai.allow_listed(sneaked)
    assert "household_id" not in only and only["diet"] == {"veg": 1}
