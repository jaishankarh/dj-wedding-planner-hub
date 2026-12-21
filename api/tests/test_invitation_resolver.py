"""The Invitation resolver (Spec 3.3, #169): the one answer to "who is invited to what", which
Specs 4.3, 4.4, 4.5, 5.4 and 6c call in-process. Table-driven: each case sets up state through the
HTTP API where an endpoint exists, and the single-Guest, per-Household and per-Ceremony forms must
agree on it. Three set-ups have no endpoint yet and are written directly, each marked: a Guest the
Household adds itself (Spec 4.3), a Ceremony that Spec 3.1 no longer lists (its removal is Spec
3.1's confirm step) and a Proposed Household's Invitation (impossible through the API)."""

import uuid

import pytest
import sqlalchemy as sa

from conftest import _sa_url
from staff_harness import client, clock, dev_db, make_client, sign_in_as  # noqa: F401 (fixtures)
from wedding_api import invitations as resolver
from wedding_api.seed_ceremonies import ceremony_id
from wedding_api.seed_data import build_cast, staff_id

CAST = build_cast("standard")
KNOWN = CAST.households[0]
HALDI = ceremony_id("haldi")


@pytest.fixture
def admin(client):
    sign_in_as(client, "admin-1")
    return client


@pytest.fixture
def engine(dev_db):
    e = sa.create_engine(_sa_url(dev_db))
    yield e
    e.dispose()


def answers(engine, guest_id: uuid.UUID, household_id: uuid.UUID, ceremony: uuid.UUID) -> tuple[tuple[bool, bool, bool], bool]:
    """((single-Guest, per-Household, per-Ceremony Guests) for the Guest, per-Ceremony Households for its Household)."""
    with engine.connect() as conn:
        single = any(c["ceremony_id"] == ceremony for c in resolver.invited_ceremonies(conn, guest_id))
        per_household = resolver.household_invitations(conn, household_id)
        in_household = any(
            g["id"] == guest_id and g["invited"] for c in per_household if c["ceremony_id"] == ceremony for g in c["guests"]
        )
        sql, params = resolver.invited_guests(ceremony)
        guests = {r.guest_id for r in conn.execute(sa.text(sql), params)}
        sql, params = resolver.invited_households(ceremony)
        households = {r.household_id for r in conn.execute(sa.text(sql), params)}
    return (single, in_household, guest_id in guests), household_id in households


def invite(admin, household_id, ceremony=HALDI):
    r = admin.post(f"/api/households/{household_id}/invitations", json={"ceremony_id": str(ceremony)})
    assert r.status_code == 201, r.text


def new_household(admin, name="Case family"):
    r = admin.post("/api/households", json={"name": name, "default_side": "bride", "guests": [{"name": "Case One"}]})
    assert r.status_code == 201, r.text
    made = r.json()
    return uuid.UUID(made["id"]), uuid.UUID(made["guests"][0]["id"])


# Each case: (set up, returning (guest, household, ceremony)), and whether that Guest is invited.


def household_invited(admin, engine):
    hid, gid = new_household(admin)
    invite(admin, hid)
    return gid, hid, HALDI


def not_invited(admin, engine):
    hid, gid = new_household(admin)
    return gid, hid, HALDI


def guest_added_later_by_staff(admin, engine):
    hid, _ = new_household(admin)
    invite(admin, hid)
    r = admin.post(f"/api/households/{hid}/guests", json={"name": "Later One"})
    gid = next(g["id"] for g in r.json()["guests"] if g["name"] == "Later One")
    return uuid.UUID(gid), hid, HALDI


def guest_added_by_the_household(admin, engine):
    hid, _ = new_household(admin)
    invite(admin, hid)
    gid = uuid.uuid4()
    with engine.begin() as conn:  # no endpoint yet: Spec 4.3 adds Guests through the Household Link
        conn.execute(
            sa.text("INSERT INTO guests (id, household_id, name, side, origin) VALUES (:id, :h, 'Self Added', 'bride', 'household')"),
            {"id": gid, "h": hid},
        )
    return gid, hid, HALDI


def removed_guest(admin, engine):
    hid, _ = new_household(admin)
    r = admin.post(f"/api/households/{hid}/guests", json={"name": "Gone One"})
    gid = next(g["id"] for g in r.json()["guests"] if g["name"] == "Gone One")
    invite(admin, hid)
    assert admin.post(f"/api/households/{hid}/guests/{gid}/remove", json={}).status_code == 200
    return uuid.UUID(gid), hid, HALDI


def removed_household(admin, engine):
    hid, gid = new_household(admin)
    invite(admin, hid)
    assert admin.post(f"/api/households/{hid}/remove", json={}).status_code == 200
    return gid, hid, HALDI


def proposed_household(admin, engine):
    hid, gid = new_household(admin)
    invite(admin, hid)
    with engine.begin() as conn:  # impossible through the API: a Household back to Proposed after its Invitation
        conn.execute(sa.text("UPDATE households SET planning_status = 'proposed' WHERE id = :h"), {"h": hid})
    return gid, hid, HALDI


def ceremony_no_longer_listed(admin, engine):
    hid, gid = new_household(admin)
    invite(admin, hid)
    with engine.begin() as conn:  # Spec 3.1 removes Ceremonies through a confirmed change; its row stays, marked
        conn.execute(
            sa.text("UPDATE ceremonies SET removed_at = now(), removed_by = :by WHERE id = :c"),
            {"c": HALDI, "by": staff_id("super-admin")},
        )
    return gid, hid, HALDI


def invitation_ended(admin, engine):
    hid, gid = new_household(admin)
    invite(admin, hid)
    assert admin.post(f"/api/households/{hid}/invitations/{HALDI}/end", json={}).status_code == 200
    return gid, hid, HALDI


def excluded_guest(admin, engine):
    hid, gid = new_household(admin)
    admin.post(f"/api/households/{hid}/guests", json={"name": "Stays One"})
    invite(admin, hid)
    r = admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions", json={"guest_id": str(gid)})
    assert r.status_code == 201, r.text
    return gid, hid, HALDI


def added_later_despite_others_exclusions(admin, engine):
    hid, first = new_household(admin)
    admin.post(f"/api/households/{hid}/guests", json={"name": "Stays One"})
    invite(admin, hid)
    assert admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions", json={"guest_id": str(first)}).status_code == 201
    r = admin.post(f"/api/households/{hid}/guests", json={"name": "Later One"})
    gid = next(g["id"] for g in r.json()["guests"] if g["name"] == "Later One")
    return uuid.UUID(gid), hid, HALDI


def exclusion_ended(admin, engine):
    gid, hid, ceremony = excluded_guest(admin, engine)
    assert admin.post(f"/api/households/{hid}/invitations/{HALDI}/exclusions/{gid}/end", json={}).status_code == 200
    return gid, hid, ceremony


def individually_invited(admin, engine):
    hid, gid = new_household(admin)
    admin.post(f"/api/households/{hid}/guests", json={"name": "Not Asked"})
    r = admin.post(f"/api/households/{hid}/guests/{gid}/individual-invitations", json={"ceremony_id": str(HALDI)})
    assert r.status_code == 201, r.text
    return gid, hid, HALDI


def household_added_guest_never_gets_an_individual_invitation(admin, engine):
    _, hid, _ = individually_invited(admin, engine)
    gid = uuid.uuid4()
    with engine.begin() as conn:  # no endpoint yet: Spec 4.3 adds Guests through the Household Link
        conn.execute(
            sa.text("INSERT INTO guests (id, household_id, name, side, origin) VALUES (:id, :h, 'Self Added', 'bride', 'household')"),
            {"id": gid, "h": hid},
        )
    return gid, hid, HALDI


def individual_then_household_invitation_ended(admin, engine):
    gid, hid, _ = individually_invited(admin, engine)
    invite(admin, hid)
    assert admin.post(f"/api/households/{hid}/invitations/{HALDI}/end", json={}).status_code == 200
    return gid, hid, HALDI


def individual_invitation_ended(admin, engine):
    gid, hid, _ = individually_invited(admin, engine)
    assert admin.post(f"/api/households/{hid}/guests/{gid}/individual-invitations/{HALDI}/end", json={}).status_code == 200
    return gid, hid, HALDI


# (set up, is the Guest invited, is their Household invited)
CASES = [
    (household_invited, True, True),
    (not_invited, False, False),
    (guest_added_later_by_staff, True, True),
    (guest_added_by_the_household, True, True),
    (removed_guest, False, True),  # the rest of the Household still is
    (removed_household, False, False),
    (proposed_household, False, False),
    (ceremony_no_longer_listed, False, False),
    (invitation_ended, False, False),
    (excluded_guest, False, True),
    (added_later_despite_others_exclusions, True, True),
    (exclusion_ended, True, True),
    (individually_invited, True, True),  # the Household counts as invited through its Guest
    (household_added_guest_never_gets_an_individual_invitation, False, True),
    (individual_then_household_invitation_ended, True, True),
    (individual_invitation_ended, False, False),
]


@pytest.mark.parametrize("setup, invited, household_invited", CASES, ids=[c[0].__name__ for c in CASES])
def test_every_form_of_the_resolver_agrees(admin, engine, setup, invited, household_invited):
    guest, household, ceremony = setup(admin, engine)

    assert answers(engine, guest, household, ceremony) == ((invited,) * 3, household_invited)


def test_a_guests_ceremonies_name_their_source(admin, engine):
    guest, _, _ = household_invited(admin, engine)

    with engine.connect() as conn:
        found = resolver.invited_ceremonies(conn, guest)

    assert found == [{"ceremony_id": HALDI, "source": "household"}]


def test_an_individual_invitation_names_its_source(admin, engine):
    guest, _, _ = individually_invited(admin, engine)

    with engine.connect() as conn:
        assert resolver.invited_ceremonies(conn, guest) == [{"ceremony_id": HALDI, "source": "individual"}]


def test_the_seed_invites_every_household_to_the_reception_and_some_to_the_muhurtham(engine):
    with engine.connect() as conn:
        sql, params = resolver.invited_households(ceremony_id("reception"))
        reception = {r.household_id for r in conn.execute(sa.text(sql), params)}
        sql, params = resolver.invited_households(ceremony_id("muhurtham"))
        muhurtham = {r.household_id for r in conn.execute(sa.text(sql), params)}

    assert reception == {h.id for h in CAST.households}
    assert KNOWN.id in muhurtham and 0 < len(muhurtham) < len(reception)
