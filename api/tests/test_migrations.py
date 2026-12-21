"""Migration rules (ADR-020): forward-only, each revision labelled expand or contract,
and the chain upgrades cleanly from an empty database."""

import textwrap

import pytest

from wedding_api import ops
from wedding_api.db import MIGRATIONS_DIR, script_directory
from wedding_api.migration_rules import check_revisions

from conftest import HEAD, query, role_url, roles_env


def test_every_revision_in_the_repo_follows_the_rules():
    assert check_revisions(MIGRATIONS_DIR) == []


def _scripts(tmp_path, *bodies):
    (tmp_path / "versions").mkdir()
    (tmp_path / "script.py.mako").write_text((MIGRATIONS_DIR / "script.py.mako").read_text())
    (tmp_path / "env.py").write_text("")
    for i, body in enumerate(bodies, start=1):
        down = repr(f"{i - 1:04d}") if i > 1 else "None"
        header = f'revision = "{i:04d}"\ndown_revision = {down}\n'
        (tmp_path / "versions" / f"{i:04d}_x.py").write_text(header + textwrap.dedent(body))
    return tmp_path


def test_a_revision_that_defines_a_downgrade_is_reported(tmp_path):
    scripts = _scripts(
        tmp_path,
        """
        phase = "expand"
        def upgrade(app_env): pass
        def downgrade(): pass
        """,
    )
    assert check_revisions(scripts) == ["0001: defines downgrade(); migrations are forward-only"]


def test_a_revision_without_an_expand_or_contract_phase_is_reported(tmp_path):
    scripts = _scripts(
        tmp_path,
        """
        phase = "expand"
        def upgrade(app_env): pass
        """,
        """
        def upgrade(app_env): pass
        """,
        """
        phase = "migrate"
        def upgrade(app_env): pass
        """,
    )
    assert check_revisions(scripts) == [
        "0002: phase must be 'expand' or 'contract'",
        "0003: phase must be 'expand' or 'contract'",
    ]


def test_upgrade_from_empty_reaches_head_and_writes_the_environment_marker(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    assert query(empty_db, "SELECT environment FROM environment_marker") == [("dev",)]


def test_the_staff_sign_in_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0001")
    assert query(empty_db, "SELECT version_num FROM alembic_version") == [("0001",)]

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    assert query(empty_db, "SELECT count(*) FROM users") == [(0,)]
    assert query(empty_db, "SELECT environment FROM environment_marker") == [("dev",)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0002")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_people_and_permissions_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0002")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'A', 'a@seed.invalid', 'admin')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    assert query(empty_db, "SELECT count(*) FROM users WHERE reports_to IS NULL") == [(1,)]  # existing rows keep working
    assert query(empty_db, "SELECT count(*) FROM grants") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0003")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_database_allows_one_super_admin_and_one_account_per_email_whatever_its_case(empty_db, app_env):
    import sqlalchemy as sa

    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    def add(name, email, role):
        query(
            empty_db,
            f"INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), '{name}', '{email}', '{role}')",
        )

    add("A", "a@seed.invalid", "super_admin")
    add("B", "b@seed.invalid", "admin")
    add("C", "c@seed.invalid", "admin")  # many of any other Role
    for name, email, role in (
        ("D", "d@seed.invalid", "super_admin"),  # a second Super Admin
        ("E", "B@SEED.invalid", "inviter"),  # the same email in other capitals
        ("F", "f@seed.invalid", "guest"),  # not a staff Role
    ):
        with pytest.raises(sa.exc.IntegrityError):
            add(name, email, role)


def test_the_grant_history_revision_is_an_expand_that_keeps_existing_grants_working(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0003")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")
    query(
        empty_db,
        "INSERT INTO grants (id, user_id, permission, grantor_id) VALUES"
        " (gen_random_uuid(), '00000000-0000-0000-0000-000000000001', 'view_costs', '00000000-0000-0000-0000-000000000001')",
    )

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT revoke_note IS NULL AND request_id IS NULL FROM grants") == [(True,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0004")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_spec_1_2_revisions_are_expands_that_keep_existing_data_working(empty_db, app_env):
    """Settings, overrides, bands and Quotas (Spec 1.2) upgrade a database with people and grants on it."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0005")
    admin = "00000000-0000-0000-0000-000000000001"
    query(empty_db, f"INSERT INTO users (id, name, email, role) VALUES ('{admin}', 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, f"INSERT INTO grants (id, user_id, permission, scope, grantor_id) VALUES (gen_random_uuid(), '{admin}', 'view_id_proofs', '\"all\"', '{admin}')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT household_size_cap, child_from, teen_from, adult_from FROM planning_settings") == [(8, 5, 13, 18)]
    assert query(empty_db, "SELECT count(*) FROM default_quotas WHERE quota = 20") == [(3,)]
    assert query(empty_db, "SELECT count(*) FROM overrides") == [(0,)]  # a grant written before has no override
    assert query(empty_db, "SELECT count(*) FROM grants WHERE revoked_at IS NULL") == [(1,)]
    for name in ("planning_settings", "overrides", "age_group_bands", "invitation_quotas"):
        revision = next(s for s in script_directory().walk_revisions() if s.module.__name__.endswith(name) or name in s.path)
        assert revision.module.phase == "expand"
        assert not hasattr(revision.module, "downgrade")
    engine.dispose()


SPEC_3_1_REVISIONS = ("ceremonies", "ceremony_kind_history", "schedule_changes")


def test_the_spec_3_1_revisions_are_expands_that_upgrade_a_database_with_people_on_it(empty_db, app_env):
    """Ceremonies (Spec 3.1) upgrade from the revision before them with staff already there."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    first = next(s for s in script_directory().walk_revisions() if s.path.endswith(f"_{SPEC_3_1_REVISIONS[0]}.py"))
    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), first.down_revision)
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'A', 'a@seed.invalid', 'admin')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM ceremony_kinds") == [(2,)]
    assert query(empty_db, "SELECT count(*) FROM users") == [(1,)]
    for name in SPEC_3_1_REVISIONS:
        revision = next(s for s in script_directory().walk_revisions() if s.path.endswith(f"_{name}.py"))
        assert revision.module.phase == "expand"
        assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_magic_links_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0013")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM users") == [(1,)]  # existing rows keep working
    assert query(empty_db, "SELECT count(*) FROM magic_links") == [(0,)]
    household = "00000000-0000-0000-0000-0000000000aa"
    insert = (
        "INSERT INTO magic_links (id, kind, household_id, guest_id, token_hash) VALUES"
        " (gen_random_uuid(), '{kind}', '" + household + "', {guest}, '{hash}')"
    )
    query(empty_db, insert.format(kind="household", guest="NULL", hash="h1"))
    for kind, guest, digest in (
        ("household", "NULL", "h2"),  # a second live Household Link
        ("household", "gen_random_uuid()", "h3"),  # a Household Link naming a Guest
        ("guest", "NULL", "h4"),  # a Guest Link without its Guest
        ("household", "NULL", "h1"),  # a hash already used
        ("staff", "NULL", "h5"),  # not a link kind
    ):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, insert.format(kind=kind, guest=guest, hash=digest))
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0014")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_client_error_hits_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0014")
    query(empty_db, "INSERT INTO code_request_hits (scope, key_hash, hit_at) VALUES ('client', 'h', now())")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT version_num FROM alembic_version") == [(HEAD,)]
    assert query(empty_db, "SELECT count(*) FROM code_request_hits") == [(1,)]  # existing rows keep working
    assert query(empty_db, "SELECT count(*) FROM client_error_hits") == [(0,)]
    # The API's role can count hits: insert, read and delete rows.
    app = role_url(empty_db, "wedding_app")
    query(app, "INSERT INTO client_error_hits (key_hash, hit_at) VALUES ('h', now())")
    query(app, "DELETE FROM client_error_hits WHERE hit_at < now() - interval '1 minute'")
    assert query(app, "SELECT count(*) FROM client_error_hits") == [(1,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0015")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_households_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0015")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM users") == [(1,)]
    for table in ("households", "contacts", "household_contacts", "guests", "household_history"):
        assert query(empty_db, f"SELECT count(*) FROM {table}") == [(0,)], table
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0016")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")

    # The database itself refuses what the rules forbid, whatever writes.
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride')")
    guest = "INSERT INTO guests (id, household_id, name, side{cols}) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1', 'G', 'bride'{vals})"
    query(empty_db, guest.format(cols=", diet, food_needs", vals=", NULL, '{vegan,satvik}'"))
    phone = "INSERT INTO contacts (id, kind, value) VALUES (gen_random_uuid(), 'phone', '+919000000001')"
    query(empty_db, phone)
    query(empty_db, "INSERT INTO contacts (id, kind, address_lines, city, country) VALUES (gen_random_uuid(), 'postal', 'L', 'Dubai', 'AE')")
    query(empty_db, "INSERT INTO households (id, name, default_side, home_lat, home_lng) VALUES (gen_random_uuid(), 'H', 'bride', -33.856784, 151.213108)")
    for bad in (
        guest.format(cols=", birth_date, stated_age", vals=", '2000-01-01', 26"),  # both an age and a birth date
        guest.format(cols=", staff_note", vals=", '" + "x" * 201 + "'"),
        guest.format(cols=", diet", vals=", 'vegetarian-ish'"),
        guest.format(cols=", food_needs", vals=", '{chocolate}'"),
        "INSERT INTO households (id, name, default_side) VALUES (gen_random_uuid(), 'H', 'aunty')",
        phone,  # one Contact per phone number
        "INSERT INTO contacts (id, kind, address_lines, city, postal_code, country) VALUES (gen_random_uuid(), 'postal', 'L', 'C', '5600', 'IN')",
        "INSERT INTO contacts (id, kind, address_lines, city, country) VALUES (gen_random_uuid(), 'postal', 'L', 'C', 'IN')",  # India needs a PIN
        "INSERT INTO contacts (id, kind, address_lines, city, postal_code) VALUES (gen_random_uuid(), 'postal', 'L', 'C', '560001')",  # no country
        "INSERT INTO contacts (id, kind, address_lines, city, postal_code, country) VALUES (gen_random_uuid(), 'postal', 'L', 'C', 'SW1A 1AA', 'GBR')",
        "INSERT INTO contacts (id, kind, address_lines, city, postal_code, country) VALUES (gen_random_uuid(), 'postal', 'L', 'C', 'ABCDEFGHIJKLM', 'GB')",
        "INSERT INTO households (id, name, default_side, home_lat) VALUES (gen_random_uuid(), 'H', 'bride', 12.97)",  # a pin needs both
        "INSERT INTO households (id, name, default_side, home_lat, home_lng) VALUES (gen_random_uuid(), 'H', 'bride', 91, 77.59)",
    ):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, bad)
    engine.dispose()


def test_the_places_revision_is_an_expand_that_upgrades_from_the_previous_revision_and_the_database_keeps_its_rules(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0016")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM places") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0017")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    insert = "INSERT INTO places (id, name, city{cols}) VALUES (gen_random_uuid(), 'P', 'Chennai'{vals})"
    query(empty_db, insert.format(cols=", unpinned_reason", vals=", 'never_pinned'"))
    query(empty_db, insert.format(cols=", lat, lng, pin_source, google_place_id", vals=", 12.9, 80.1, 'google', 'g1'"))
    for bad in (
        insert.format(cols="", vals=""),  # no pin needs a reason
        insert.format(cols=", lat, lng, pin_source, google_place_id", vals=", 12.9, 80.1, 'google', 'g1'"),  # one Place per Google place ID
        insert.format(cols=", lat, lng, unpinned_reason", vals=", 12.9, 80.1, 'never_pinned'"),  # pinned: no reason, and a source
        insert.format(cols=", lat, pin_source", vals=", 12.9, 'hand'"),  # both or neither
        insert.format(cols=", kind, unpinned_reason", vals=", 'spaceport', 'never_pinned'"),
        insert.format(cols=", scope, unpinned_reason", vals=", 'household', 'never_pinned'"),  # a household Place names its Household
        insert.format(cols=", lat, lng, pin_source", vals=", 91, 80.1, 'hand'"),
    ):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, bad)
    engine.dispose()


def test_the_ceremony_venue_place_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0017")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, "INSERT INTO ceremonies (id, name, kind, city, created_by) VALUES ('00000000-0000-0000-0000-0000000000c1', 'C', 'marriage', 'Bengaluru', '00000000-0000-0000-0000-000000000001')")

    assert ops.main(["migrate"]) == 0

    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0018")
    assert revision.module.phase == "expand" and revision.down_revision == "0017"
    assert not hasattr(revision.module, "downgrade")
    assert query(empty_db, "SELECT venue_place_id FROM ceremonies") == [(None,)]  # existing rows keep working
    place = "INSERT INTO places (id, name, city, unpinned_reason) VALUES ('00000000-0000-0000-0000-0000000000d1', 'P', 'C', 'never_pinned')"
    query(empty_db, place)
    query(empty_db, "UPDATE ceremonies SET venue_place_id = '00000000-0000-0000-0000-0000000000d1'")
    with pytest.raises(sa.exc.IntegrityError):  # a venue Place must exist
        query(empty_db, "UPDATE ceremonies SET venue_place_id = gen_random_uuid()")
    engine.dispose()


def test_the_vendors_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0018")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM vendors") == [(0,)]
    assert query(empty_db, "SELECT count(*) FROM vehicle_types") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0019")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_hotels_revision_is_an_expand_that_upgrades_from_the_vendors_revision_and_the_database_keeps_its_rules(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0019")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM hotels, room_types, room_block_nights") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0020")
    assert revision.module.phase == "expand"
    assert revision.module.down_revision == "0019"
    assert not hasattr(revision.module, "downgrade")
    query(empty_db, "INSERT INTO places (id, name, city, unpinned_reason) VALUES ('00000000-0000-0000-0000-0000000000a1', 'P', 'Puducherry', 'never_pinned')")
    query(empty_db, "INSERT INTO hotels (id, place_id) VALUES ('00000000-0000-0000-0000-0000000000b1', '00000000-0000-0000-0000-0000000000a1')")
    room = "INSERT INTO room_types (id, hotel_id, name, sleeps, max_occupancy{cols}) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000b1', 'R{n}', {sleeps}, {max}{vals})"
    query(empty_db, room.format(n=1, sleeps=2, max=3, cols=", features", vals=", '{ac,western_toilet}'"))
    for bad in (
        "INSERT INTO hotels (id, place_id) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1')",  # one Hotel per Place
        room.format(n=2, sleeps=3, max=2, cols="", vals=""),  # Max Occupancy below sleeps
        room.format(n=3, sleeps=0, max=1, cols="", vals=""),
        room.format(n=4, sleeps=2, max=2, cols=", features", vals=", '{jacuzzi}'"),
        room.format(n=5, sleeps=2, max=2, cols=", usual_price_per_night", vals=", -5"),
        room.format(n=1, sleeps=2, max=2, cols="", vals="").replace("'R1'", "'r1'"),  # a name once per Hotel, whatever its case
    ):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, bad)
    room_id = query(empty_db, "SELECT id FROM room_types LIMIT 1")[0][0]
    block = f"INSERT INTO room_block_nights (room_type_id, night, rooms_held, release_date) VALUES ('{room_id}', '2027-02-12', {{held}}, '{{release}}')"
    query(empty_db, block.format(held=5, release="2027-01-20"))
    for bad in (block.format(held=5, release="2027-01-20"), block.format(held=-1, release="2027-01-20"), block.format(held=5, release="2027-02-13")):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, bad)
    engine.dispose()
