"""The seed wedding: staff roster, invented cast, known identities, staging safety.

Seam 2 (the ops entrypoint, real PostgreSQL) plus the pure cast; sign-in for the
seeded people goes through the real HTTP flow (seam 1).
"""

import json

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from wedding_api import ops, rsvp
from wedding_api.invitations import invited_in_household
from wedding_api.app import create_app
from wedding_api.seed_data import (
    full_household_guests,
    KNOWN_SEED_GUEST,
    member_email_contact_ids,
    KNOWN_SEED_STAFF,
    build_cast,
    seed_email,
    staff_id,
    staff_roster,
)

from conftest import _sa_url, query, role_url, roles_env

REFUSED = 2
MAILBOX = "family.wedding@example.org"
ROSTER_KEYS = {
    "super-admin", "admin-1", "admin-2", "inviter-1", "inviter-2", "inviter-3",
    "coordinator-1", "coordinator-2", "inviter-deactivated",
}
STAFF_SQL = "SELECT id::text, name, email, role, active FROM users ORDER BY email"


def run(capsys, *argv):
    code = ops.main(list(argv))
    return code, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


@pytest.fixture
def dev_db(empty_db, app_env, tmp_path):
    app_env(app_env="dev", **roles_env(empty_db), fake_provider_dir=str(tmp_path / "fakes"))
    assert ops.main(["migrate"]) == 0
    return empty_db


def test_the_dev_roster_has_staff_in_every_role_and_one_deactivated_inviter(dev_db, capsys):
    run(capsys, "seed")

    rows = query(dev_db, "SELECT role, active, count(*) FROM users GROUP BY role, active ORDER BY role, active")
    assert rows == [
        ("admin", True, 2),
        ("coordinator", True, 2),
        ("inviter", False, 1),
        ("inviter", True, 3),
        ("super_admin", True, 1),
    ]
    ids = {r[0] for r in query(dev_db, "SELECT id::text FROM users")}
    assert ids == {str(staff_id(key)) for key in ROSTER_KEYS}


def test_seeding_twice_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    before = query(dev_db, STAFF_SQL + ", created_at")
    code, report = run(capsys, "seed")
    assert (code, report["result"]) == (0, "already-seeded")
    assert query(dev_db, STAFF_SQL + ", created_at") == before


def test_reset_and_seed_reproduces_identical_names_ids_and_emails(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, STAFF_SQL)

    assert run(capsys, "reset-and-seed")[0] == 0

    assert query(dev_db, STAFF_SQL) == first
    assert len(first) == len(ROSTER_KEYS)


def test_dev_emails_use_the_reserved_never_real_domain(dev_db, capsys):
    run(capsys, "seed")
    emails = [r[0] for r in query(dev_db, "SELECT email FROM users")]
    assert emails and all(e.endswith("@seed.invalid") for e in emails)


def test_every_seeded_person_signs_in_through_the_real_flow_but_the_deactivated_one_is_refused(dev_db, capsys):
    run(capsys, "seed")
    people = {r[0]: r for r in query(dev_db, "SELECT email, name, role, active FROM users")}
    for email, name, role, active in people.values():
        with TestClient(create_app(), base_url="https://testserver") as client:
            assert client.post("/api/auth/code", json={"email": email}).status_code == 200
            mails = [m for m in client.get("/api/dev/outbox.json").json()["messages"] if m["to"] == [email]]
            if not active:
                assert mails == []
                assert client.post("/api/auth/verify", json={"email": email, "code": "123456"}).status_code == 400
                continue
            code = next(w for w in mails[-1]["text"].split() if len(w) == 6 and w.isdigit())
            assert client.post("/api/auth/verify", json={"email": email, "code": code}).status_code == 200
            me = client.get("/api/auth/me").json()
            assert (me["name"], me["role"]) == (name, role)


def test_known_seed_staff_is_the_dev_super_admin(dev_db, capsys):
    run(capsys, "seed")
    assert KNOWN_SEED_STAFF["key"] in ROSTER_KEYS
    assert (str(staff_id(KNOWN_SEED_STAFF["key"])), KNOWN_SEED_STAFF["email"]) in [
        (r[0], r[1]) for r in query(dev_db, "SELECT id::text, email FROM users")
    ]


# --- the cast (pure) ---------------------------------------------------------


def test_the_standard_cast_has_about_fifty_households_and_is_the_same_every_time():
    cast = build_cast("standard")
    assert 45 <= len(cast.households) <= 55
    assert build_cast("standard") == cast


def test_the_large_cast_has_at_least_a_few_hundred_households():
    assert len(build_cast("large").households) >= 300


def test_the_cast_mixes_sides_cities_and_preferred_languages_with_unique_keys_and_ids():
    cast = build_cast("standard")
    guests = [g for h in cast.households for g in h.guests]
    assert {h.side for h in cast.households} == {"groom", "bride"}
    assert len({h.city for h in cast.households}) >= 3
    assert {g.preferred_language for g in guests} == {"en", "kn", "ta", "hi"}
    assert len({g.id for g in guests}) == len(guests) == len({g.key for g in guests})
    assert len({g.email for g in guests}) == len(guests)
    assert all(h.guests for h in cast.households)


def test_the_known_seed_guest_is_in_the_cast_with_fixed_invented_details():
    guests = [g for h in build_cast("standard").households for g in h.guests]
    known = [g for g in guests if g.key == KNOWN_SEED_GUEST["key"]]
    assert len(known) == 1
    for field in ("name", "email", "phone", "address"):
        assert getattr(known[0], field) == KNOWN_SEED_GUEST[field]
    assert KNOWN_SEED_GUEST["email"].endswith(".invalid")


def test_the_staff_roster_has_the_contracted_shape():
    roster = staff_roster()
    assert {p["key"] for p in roster} == ROSTER_KEYS
    assert len({p["name"] for p in roster}) == len(roster)
    assert [p["key"] for p in roster if not p["active"]] == ["inviter-deactivated"]
    assert [p["role"] for p in roster if p["key"] == "inviter-deactivated"] == ["inviter"]


def test_staging_emails_are_plus_tags_of_the_family_mailbox_with_unique_tags():
    cast = build_cast("large", mailbox=MAILBOX)
    emails = [g.email for h in cast.households for g in h.guests]
    emails += [seed_email(p["key"], MAILBOX) for p in staff_roster()]
    local, domain = MAILBOX.split("@")
    assert all(e.startswith(local + "+") and e.endswith("@" + domain) for e in emails)
    assert len(set(emails)) == len(emails)


# --- staging safety ---------------------------------------------------------


@pytest.fixture
def staging(empty_db, app_env, ssm, capsys):
    ssm.put_parameter(Name="/wedding/staging/migrator-database-url", Value=role_url(empty_db, "wedding_migrator"), Type="SecureString")
    app_env(app_env="staging")
    assert run(capsys, "migrate")[0] == 0
    return empty_db


def test_staging_refuses_to_seed_without_the_family_mailbox(staging, capsys, monkeypatch):
    monkeypatch.setenv("EMAIL_ALLOW_LIST", MAILBOX)
    code, report = run(capsys, "seed")
    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(staging, "SELECT count(*) FROM users") == [(0,)]
    assert query(staging, "SELECT seeded_at FROM environment_marker") == [(None,)]


def test_staging_refuses_to_seed_when_the_mailbox_is_not_on_the_allow_list(staging, capsys, monkeypatch):
    monkeypatch.setenv("FAMILY_MAILBOX", MAILBOX)
    monkeypatch.setenv("EMAIL_ALLOW_LIST", "someone.else@example.org")
    code, report = run(capsys, "seed")
    assert (code, report["result"]) == (REFUSED, "refused")
    assert MAILBOX not in json.dumps(report)
    assert query(staging, "SELECT count(*) FROM users") == [(0,)]


def test_staging_refuses_to_reset_without_the_family_mailbox(staging, capsys):
    query(staging, "CREATE TABLE precious (id int)")
    code, report = run(capsys, "reset-and-seed")
    assert (code, report["result"]) == (REFUSED, "refused")
    assert query(staging, "SELECT to_regclass('public.precious')::text") == [("precious",)]


def test_staging_seeds_the_roster_with_plus_tag_emails_of_the_mailbox(staging, capsys, monkeypatch):
    monkeypatch.setenv("FAMILY_MAILBOX", MAILBOX)
    monkeypatch.setenv("EMAIL_ALLOW_LIST", MAILBOX.upper())  # case-insensitive

    assert run(capsys, "seed")[0] == 0

    rows = query(staging, "SELECT email, role FROM users")
    local, domain = MAILBOX.split("@")
    assert len(rows) == len(ROSTER_KEYS) - 1  # the Super Admin comes from configuration (#91)
    assert all(e.startswith(local + "+") and e.endswith("@" + domain) for e, _ in rows)
    assert "super_admin" not in {r for _, r in rows}
    assert run(capsys, "seed")[1]["result"] == "already-seeded"


# --- the cast in the tables (Spec 2.1, #134) -----------------------------------

CAST_SQL = (
    "SELECT h.id::text, h.name, h.default_side, h.preferred_language, h.preferred_channel, h.home_city,"
    " g.id::text, g.name, g.side, g.origin FROM households h JOIN guests g ON g.household_id = h.id"
    " WHERE h.planning_status = 'accepted' ORDER BY g.id"
)


def test_seed_writes_the_cast_into_the_tables_with_its_ids_names_and_sides(dev_db, capsys):
    run(capsys, "seed")

    cast = build_cast("standard")
    households = {r[0]: r for r in query(dev_db, "SELECT id::text, name, default_side, home_city FROM households WHERE planning_status = 'accepted'")}
    guests = {r[0]: r for r in query(dev_db, "SELECT id::text, name, side, household_id::text FROM guests WHERE household_id IN (SELECT id FROM households WHERE planning_status = 'accepted')")}
    assert set(households) == {str(h.id) for h in cast.households}
    full = full_household_guests(cast)  # #141: the last Household is filled to the default Size Cap
    assert set(guests) == {str(g.id) for h in cast.households for g in h.guests} | {str(g.id) for g in full}
    assert len(full) + len(cast.households[-1].guests) == 8
    for household in cast.households:
        assert households[str(household.id)][1:] == (f"{household.family_name} family, {household.city}", household.side, household.city)
        for guest in household.guests:
            assert guests[str(guest.id)][1:] == (guest.name, guest.side, str(household.id))


def test_the_known_seed_guest_is_in_the_tables_unchanged(dev_db, capsys):
    run(capsys, "seed")

    known = next(g for h in build_cast("standard").households for g in h.guests if g.key == KNOWN_SEED_GUEST["key"])
    assert query(dev_db, f"SELECT name, side FROM guests WHERE id = '{known.id}'") == [(KNOWN_SEED_GUEST["name"], "groom")]
    assert query(
        dev_db, f"SELECT h.name, h.preferred_language, h.preferred_channel FROM households h JOIN guests g ON g.household_id = h.id WHERE g.id = '{known.id}'"
    ) == [("Testwani family, Bengaluru", "en", "email")]


def test_seeding_the_cast_twice_or_resetting_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, CAST_SQL)
    history = query(dev_db, "SELECT id::text, action, at FROM household_history ORDER BY id")

    run(capsys, "seed")
    assert query(dev_db, CAST_SQL) == first
    assert query(dev_db, "SELECT id::text, action, at FROM household_history ORDER BY id") == history

    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, CAST_SQL) == first
    assert query(dev_db, "SELECT id::text, action, at FROM household_history ORDER BY id") == history


def test_the_seeded_households_mix_channels_and_languages():
    from wedding_api.seed_data import household_details

    details = household_details(build_cast("standard"))
    assert {d.preferred_channel for d in details.values()} >= {"whatsapp", "email", "hand_delivery", "post"}
    assert {d.preferred_language for d in details.values()} == {"en", "kn", "ta", "hi"}
    assert household_details(build_cast("standard")) == details


def test_the_large_cast_seeds_too(dev_db, capsys, app_env, monkeypatch):
    monkeypatch.setenv("SEED_SIZE", "large")
    run(capsys, "seed")
    assert query(dev_db, "SELECT count(*) FROM households WHERE planning_status = 'accepted'") == [(len(build_cast("large").households),)]


# --- the cast's Contacts (Spec 2.1, #136) --------------------------------------

CONTACTS_SQL = (
    "SELECT hc.household_id::text, c.id::text, c.kind, c.value, c.apps, c.address_lines, c.city, c.postal_code,"
    " c.country,"
    " hc.owner_guest_id::text FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id"
    " WHERE hc.removed_at IS NULL AND hc.household_id IN (SELECT id FROM households WHERE planning_status = 'accepted') ORDER BY hc.household_id, c.id"
)


def test_seed_gives_the_cast_contacts_of_every_kind_and_one_phone_shared_by_two_households(dev_db, capsys):
    run(capsys, "seed")

    rows = query(dev_db, CONTACTS_SQL)
    assert {r[2] for r in rows} == {"phone", "email", "postal"}
    assert {a for r in rows for a in r[4]} == {"whatsapp", "signal", "telegram"}
    phones = [r[3] for r in rows if r[2] == "phone"]
    shared = [p for p in set(phones) if phones.count(p) > 1]
    assert len(shared) == 1 and phones.count(shared[0]) == 2
    assert all(r[3].startswith("+91") and len(r[3]) == 13 for r in rows if r[2] == "phone")
    households_with_contacts = {r[0] for r in rows}
    assert len(households_with_contacts) == len(build_cast("standard").households)


def test_the_known_seed_guests_household_has_their_phone_email_and_address(dev_db, capsys):
    run(capsys, "seed")

    cast = build_cast("standard")
    known = cast.households[0]
    guest = next(g for g in known.guests if g.key == KNOWN_SEED_GUEST["key"])
    rows = [r[2:] for r in query(dev_db, CONTACTS_SQL) if r[0] == str(known.id)]
    assert sorted(rows, key=lambda r: r[0]) == [
        ("email", KNOWN_SEED_GUEST["email"], [], None, None, None, None, str(guest.id)),
        ("phone", "+919000000001", ["whatsapp"], None, None, None, None, str(guest.id)),
        ("postal", None, [], "12 Invented Lane, Nowhere Nagar", "Bengaluru", "560000", "IN", None),
    ]


def test_some_seeded_households_cant_be_reached_on_their_preferred_channel_and_hand_delivery_never_warns(dev_db, capsys):
    run(capsys, "seed")
    unreachable = (
        "SELECT h.preferred_channel FROM households h WHERE h.planning_status = 'accepted' AND h.preferred_channel IN ('email','post','whatsapp','signal','telegram')"
        " AND NOT EXISTS (SELECT 1 FROM household_contacts hc JOIN contacts c ON c.id = hc.contact_id WHERE hc.household_id = h.id"
        " AND hc.removed_at IS NULL AND ((h.preferred_channel = 'email' AND c.kind = 'email') OR (h.preferred_channel = 'post'"
        " AND c.kind = 'postal') OR (c.kind = 'phone' AND h.preferred_channel = ANY(c.apps))))"
    )
    found = query(dev_db, unreachable)
    assert 1 <= len(found) <= 10


def test_seeding_contacts_twice_or_resetting_changes_nothing_and_the_cast_details_stay(dev_db, capsys):
    from wedding_api.seed_data import household_details

    before = household_details(build_cast("standard"))
    run(capsys, "seed")
    first = query(dev_db, CONTACTS_SQL)
    run(capsys, "seed")
    assert query(dev_db, CONTACTS_SQL) == first
    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, CONTACTS_SQL) == first
    assert household_details(build_cast("standard")) == before


# --- the cast's Guest details (Spec 2.1, #138) ---------------------------------

GUEST_DETAILS_SQL = (
    "SELECT id::text, diet, food_needs, access_needs, staff_note, details_entered_how FROM guests WHERE household_id IN (SELECT id FROM households WHERE planning_status = 'accepted') ORDER BY id"
)


def test_the_households_and_contacts_drawn_before_guest_details_never_move():
    import hashlib

    from wedding_api.seed_data import household_contacts, household_details

    def as_before(c):
        """A Contact as it was written before addresses abroad (a `pin`, no country)."""
        return (
            f"SeedContact(id={c.id!r}, kind={c.kind!r}, value={c.value!r}, apps={c.apps!r}, address_lines={c.address_lines!r},"
            f" city={c.city!r}, pin={c.postal_code!r}, owner_guest_id={c.owner_guest_id!r})"
        )

    class Before(str):
        __repr__ = str.__str__

    def fingerprint(size):
        cast = build_cast(size)
        later = member_email_contact_ids(cast)  # spec #383, drawn from nothing
        contacts = {
            key: tuple(Before(as_before(c)) for c in found if c.country in (None, "IN") and c.id not in later)
            for key, found in household_contacts(cast).items()
        }
        drawn = (sorted(household_details(cast).items()), sorted(contacts.items()))
        return hashlib.sha256(repr(drawn).encode()).hexdigest()

    # Taken before #138 added Guest details to the stream, and kept when addresses abroad and Home
    # locations were drawn after them (2026-12-20): adding later draws must not move these.
    assert fingerprint("standard") == "6c72d012c39aa785cd58b62d4c7833367233028539529d676b591e5ce2adb376"
    assert fingerprint("large") == "1ac81cc8aebd305097c1ce0c71720a05e87e439ca00f5ca10c4c76b145b54c42"


def test_seed_gives_guests_a_diet_mix_and_some_food_and_access_needs(dev_db, capsys):
    run(capsys, "seed")

    rows = query(dev_db, GUEST_DETAILS_SQL)
    diets = [r[1] for r in rows]
    assert set(diets) == {None, "veg", "non_veg", "jain"}  # "not answered" too
    assert {n for r in rows for n in r[2]} == {"no_sugar", "low_salt", "satvik", "vegan"}
    assert {n for r in rows for n in r[3]} == {"wheelchair", "no_stairs", "walking_help"}
    assert 0 < len([r for r in rows if r[2]]) < len(rows) / 2
    assert 0 < len([r for r in rows if r[3]]) < len(rows) / 4
    assert 0 < len([r for r in rows if r[4]]) and all(len(r[4]) <= 200 for r in rows if r[4])
    assert {r[5] for r in rows} == {"family_list"}


def test_seeding_guest_details_twice_or_resetting_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, GUEST_DETAILS_SQL)
    run(capsys, "seed")
    assert query(dev_db, GUEST_DETAILS_SQL) == first
    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, GUEST_DETAILS_SQL) == first


# --- addresses abroad and Home locations (builder, 2026-12-20) ----------------------------------

# Fingerprints of the Contacts and Guest details seeded before addresses abroad and Home
# locations were added: they must never move (#136, story 51).
EARLIER_DETAILS = {"standard": ("186ed8b9bd85df77", "22f503598f1c3aca"), "large": ("ac7d48d24b07d1fd", "f426787482faba57")}


@pytest.mark.parametrize("size", ["standard", "large"])
def test_the_earlier_seeded_contacts_and_guest_details_are_unchanged(size):
    import hashlib

    from wedding_api.seed_data import guest_details, household_contacts

    cast = build_cast(size)
    later = member_email_contact_ids(cast)
    rows = sorted(
        (key, c.kind, c.value, c.apps, c.address_lines, c.city, c.postal_code, str(c.owner_guest_id))
        for key, found in household_contacts(cast).items() for c in found if c.country in (None, "IN") and c.id not in later
    )
    guests = sorted((str(k), v.diet, v.food_needs, v.access_needs, v.staff_note) for k, v in guest_details(cast).items())
    fingerprint = tuple(hashlib.sha256(repr(x).encode()).hexdigest()[:16] for x in (rows, guests))
    assert fingerprint == EARLIER_DETAILS[size]


def test_seed_gives_one_household_a_postal_address_abroad_and_every_indian_one_a_pin(dev_db, capsys):
    run(capsys, "seed")

    postal = [r for r in query(dev_db, CONTACTS_SQL) if r[2] == "postal"]
    abroad = [r for r in postal if r[8] != "IN"]
    assert len(abroad) == 1 and abroad[0][0] != str(build_cast("standard").households[0].id)
    assert all(len(r[7]) == 6 for r in postal if r[8] == "IN")


def test_seed_gives_the_known_household_and_some_others_a_home_location(dev_db, capsys):
    run(capsys, "seed")

    pins = query(dev_db, "SELECT id::text, home_lat, home_lng FROM households WHERE home_lat IS NOT NULL AND planning_status = 'accepted'")
    known = str(build_cast("standard").households[0].id)
    assert known in {p[0] for p in pins}
    assert 3 <= len(pins) < len(build_cast("standard").households)
    assert all(6 <= float(lat) <= 30 and 68 <= float(lng) <= 90 for _, lat, lng in pins)  # in India
    lat, lng = next((float(p[1]), float(p[2])) for p in pins if p[0] == known)
    created = query(dev_db, f"SELECT changes FROM household_history WHERE household_id = '{known}' AND action = 'household_created'")
    assert created[0][0]["home_location"] == {"old": None, "new": {"lat": lat, "lng": lng}}


# --- birth dates and ages (Spec 2.1, #140) ----------------------------------------------------------


@pytest.mark.parametrize("size", ["standard", "large"])
def test_the_seed_draws_ages_for_minors_of_every_age_group_and_leaves_owners_and_first_guests_adult(size):
    from datetime import date

    from wedding_api.age_groups import age_group
    from wedding_api.seed_data import guest_ages, household_contacts

    edges = {"child_from": 5, "teen_from": 13, "adult_from": 18}
    cast = build_cast(size)
    ages = guest_ages(cast)
    on = date(2027, 6, 1)
    groups = {g.id: age_group(edges, ages[g.id].birth_date, ages[g.id].stated_age, on) for h in cast.households for g in h.guests}
    assert {"infant", "child", "teen", "adult"} <= set(groups.values())
    assert any(a.birth_date for a in ages.values()) and any(a.stated_age is not None for a in ages.values())
    assert not any(a.birth_date and a.stated_age is not None for a in ages.values())
    assert any(a.birth_date is None and a.stated_age is None for a in ages.values())  # some have neither
    owners = {c.owner_guest_id for found in household_contacts(cast).values() for c in found if c.owner_guest_id}
    assert all(groups[o] == "adult" for o in owners)
    assert all(groups[h.guests[0].id] == "adult" for h in cast.households)
    assert guest_ages(cast) == guest_ages(build_cast(size))  # deterministic


def test_seed_writes_the_ages_and_a_second_run_or_reset_changes_nothing(dev_db, capsys):
    sql = "SELECT id::text, birth_date, stated_age FROM guests WHERE household_id IN (SELECT id FROM households WHERE planning_status = 'accepted') ORDER BY id"
    run(capsys, "seed")
    first = query(dev_db, sql)
    assert any(r[1] for r in first) and any(r[2] is not None for r in first)
    run(capsys, "seed")
    assert query(dev_db, sql) == first
    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, sql) == first


INVITATIONS_SQL = "SELECT id::text, household_id::text, ceremony_id::text, how, created_at FROM household_invitations ORDER BY id"


def test_seeding_invitations_twice_or_resetting_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, INVITATIONS_SQL)
    assert first  # Spec 3.3 (#169): every seed Household to the Reception, some to the Muhurtham

    run(capsys, "seed")
    assert query(dev_db, INVITATIONS_SQL) == first

    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, INVITATIONS_SQL) == first


ATTENDANCE_SQL = "SELECT guest_id::text, ceremony_id::text, answer, actor_kind, how, on_behalf, at FROM attendance ORDER BY 1, 2"


def test_seed_gives_answered_partly_answered_and_unanswered_households_and_a_second_run_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, ATTENDANCE_SQL)
    per_household = dict(query(
        dev_db,
        "SELECT h.id::text, count(a.guest_id) FROM households h JOIN guests g ON g.household_id = h.id"
        " LEFT JOIN attendance a ON a.guest_id = g.id GROUP BY h.id",
    ))
    cast = build_cast()
    answered = per_household[str(cast.households[10].id)]
    assert answered == 2 * len(cast.households[10].guests)  # everyone, both Ceremonies
    assert 0 < per_household[str(cast.households[9].id)] < len(cast.households[9].guests)  # partly
    assert per_household[str(cast.households[0].id)] == 0

    run(capsys, "seed")
    assert query(dev_db, ATTENDANCE_SQL) == first

    assert run(capsys, "reset-and-seed")[0] == 0
    assert query(dev_db, ATTENDANCE_SQL) == first


def test_the_seed_has_households_that_accepted_the_notice_one_that_has_not_and_one_on_an_older_version(dev_db, capsys):
    run(capsys, "seed")
    run(capsys, "seed")  # twice adds nothing
    cast = build_cast()

    def versions(household):
        rows = query(
            dev_db,
            "SELECT wording_version FROM consents WHERE kind = 'privacy_notice' AND (subject_household_id ="
            f" '{household.id}' OR subject_guest_id = '{household.guests[0].id}')",
        )
        return [row[0] for row in rows]

    assert versions(cast.households[0]) == [2, 2]
    assert versions(cast.households[7]) == []
    assert versions(cast.households[8]) == [1, 1]


STAY_SQL = (
    "SELECT w.guest_id::text, w.arrival_date, w.departure_date, n.need, r.state, r.how FROM stay_windows w"
    " JOIN stay_needs n USING (guest_id) LEFT JOIN assistance_requests r ON r.guest_id = w.guest_id AND r.kind = 'stay' ORDER BY 1"
)


TRAVEL_SQL = (
    "SELECT t.direction, t.from_place, t.to_place, t.need, r.state FROM travel_needs t LEFT JOIN assistance_requests r"
    " ON r.guest_id = t.guest_id AND r.kind = 'leg' AND r.source LIKE '[\"' || t.direction || '\"%' ORDER BY 1"
)


def test_seed_gives_travel_answers_that_are_current_legs_of_the_guests_journey(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, TRAVEL_SQL)
    assert [tuple(r) for r in first] == [
        ("between", "Bengaluru", "Puducherry", "host_arranged", "requested"),
        ("outbound", "Kochi", "Bengaluru", "self_arranged", None),
    ]
    engine = sa.create_engine(_sa_url(dev_db))
    with engine.connect() as conn:
        household = build_cast().households[12]
        guest = household.guests[0].id
        shown = rsvp.travel_of(conn, household.id, {guest}, invited_in_household(conn, household.id), staff=True)
    engine.dispose()
    assert shown[0]["stale"] == []

    run(capsys, "seed")
    assert query(dev_db, TRAVEL_SQL) == first


def test_seed_gives_one_stay_with_a_request_and_one_without_and_a_second_run_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, STAY_SQL)
    assert sorted((r[3], r[4]) for r in first) == [("host_arranged", "requested"), ("self_arranged", None)]

    run(capsys, "seed")
    assert query(dev_db, STAY_SQL) == first


TRANSFER_SQL = (
    "SELECT t.kind, t.need, t.place, t.city, t.pickup_time, r.state FROM transfer_needs t LEFT JOIN assistance_requests r"
    " ON r.guest_id = t.guest_id AND r.kind = 'transfer' AND r.source = t.ceremony_id || ':' || t.kind ORDER BY 1"
)


def test_seed_gives_one_needed_ride_with_a_request_and_one_not_needed_and_a_second_run_changes_nothing(dev_db, capsys):
    run(capsys, "seed")
    first = query(dev_db, TRANSFER_SQL)
    assert [tuple(r) for r in first] == [
        ("arrival", "needed", "Fakepur Junction, main gate", "Puducherry", "07:30", "requested"),
        ("departure", "not_needed", None, None, None, None),
    ]

    run(capsys, "seed")
    assert query(dev_db, TRANSFER_SQL) == first
