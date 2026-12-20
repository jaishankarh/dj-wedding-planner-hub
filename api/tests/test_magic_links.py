"""The one Magic Link check (Spec 0.2, #155): the module's interface (issue, resolve, revoke,
reissue) against a real, migrated PostgreSQL. The HTTP side is in test_link_route.py and the
cross-Household catalogue in test_cross_household.py."""

import re
import uuid

import pytest

from conftest import query, role_url
from staff_harness import Clock, clock, dev_db  # noqa: F401 (fixtures)
from wedding_api.db import create_engine
from wedding_api.magic_links import GUEST, HOUSEHOLD, LinkScope, MagicLinks
from wedding_api.seed_data import build_cast, staff_id

CAST = build_cast()
HOME, OTHER = CAST.households[0], CAST.households[1]
KEY = "k" * 40


@pytest.fixture
def links(dev_db, clock):
    engine = create_engine(role_url(dev_db, "wedding_app"))  # as the API runs
    yield MagicLinks(engine, KEY, clock)
    engine.dispose()


def test_a_token_is_22_base64url_characters_carrying_128_random_bits(links):
    tokens = {links.issue(household=OTHER.id) if i == 0 else links.reissue(household=OTHER.id) for i in range(50)}

    assert len(tokens) == 50
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{22}", t) for t in tokens)
    # 22 characters hold 132 bits; the last character carries the final 2 bits of 128, so it is one of 4 values.
    assert {t[-1] for t in tokens} <= set("AQgw")


def test_a_household_link_resolves_to_its_household_and_kind(links):
    token = links.issue(household=HOME.id)

    scope = links.resolve(token)

    assert isinstance(scope, LinkScope)
    assert (scope.kind, scope.household_id, scope.guest_id) == (HOUSEHOLD, HOME.id, None)


def test_a_guest_link_resolves_to_its_guest_and_household(links):
    guest = HOME.guests[0]
    token = links.issue(household=HOME.id, guest=guest.id)

    scope = links.resolve(token)

    assert (scope.kind, scope.household_id, scope.guest_id) == (GUEST, HOME.id, guest.id)


@pytest.mark.parametrize("token", ["", "x", "A" * 22, "not a token at all!!!!", "A" * 200, None])
def test_an_unknown_or_malformed_token_resolves_to_nothing(links, token):
    links.issue(household=HOME.id)

    assert links.resolve(token) is None


def test_only_a_keyed_hash_of_the_token_is_stored(links, dev_db):
    token = links.issue(household=HOME.id, issued_by=staff_id("admin-1"))

    rows = query(dev_db, "SELECT * FROM magic_links")
    assert len(rows) == 1
    assert all(token not in str(value) for value in rows[0])
    # Not a plain hash either: another key gives another hash, so the stored value can't be recomputed without it.
    stored = query(dev_db, "SELECT token_hash FROM magic_links")[0][0]
    assert stored != MagicLinks(None, "o" * 40, Clock()).hash(token)
    assert stored == links.hash(token)


def test_issue_records_when_and_by_whom(links, dev_db, clock):
    links.issue(household=HOME.id, issued_by=staff_id("admin-1"))

    assert query(dev_db, "SELECT issued_at, issued_by, revoked_at FROM magic_links") == [(clock.now, staff_id("admin-1"), None)]


def test_a_revoked_link_stops_resolving(links, dev_db, clock):
    token = links.issue(household=HOME.id)
    scope = links.resolve(token)

    links.revoke(scope.link_id, revoked_by=staff_id("admin-1"))

    assert links.resolve(token) is None
    assert query(dev_db, "SELECT revoked_at, revoked_by FROM magic_links") == [(clock.now, staff_id("admin-1"))]


def test_reissue_revokes_the_previous_link_and_the_new_one_works_at_once(links):
    old = links.issue(household=HOME.id)

    new = links.reissue(household=HOME.id, issued_by=staff_id("admin-1"))

    assert new != old
    assert links.resolve(old) is None
    assert links.resolve(new).household_id == HOME.id


def test_reissue_without_a_live_link_just_issues_one(links):
    token = links.reissue(household=HOME.id)

    assert links.resolve(token).household_id == HOME.id


def test_one_live_link_per_household_and_per_guest(links):
    links.issue(household=HOME.id)
    links.issue(household=HOME.id, guest=HOME.guests[0].id)  # a Guest Link is not the Household Link

    with pytest.raises(LookupError):
        links.issue(household=HOME.id)
    with pytest.raises(LookupError):
        links.issue(household=HOME.id, guest=HOME.guests[0].id)


def test_the_database_itself_refuses_a_second_live_link(links, dev_db):
    links.issue(household=HOME.id)

    with pytest.raises(Exception, match="magic_links_one_live_household"):
        query(
            dev_db,
            "INSERT INTO magic_links (id, kind, household_id, token_hash, issued_at)"
            f" VALUES ('{uuid.uuid4()}', 'household', '{HOME.id}', 'other-hash', now())",
        )


def test_reissuing_a_guest_link_leaves_the_household_link_and_other_guests_alone(links):
    household = links.issue(household=HOME.id)
    other_household = links.issue(household=OTHER.id)
    first = links.issue(household=OTHER.id, guest=OTHER.guests[0].id)

    links.reissue(household=OTHER.id, guest=OTHER.guests[0].id)

    assert links.resolve(first) is None
    assert links.resolve(household).household_id == HOME.id
    assert links.resolve(other_household).kind == HOUSEHOLD
