"""Migration rules (ADR-020): forward-only, each revision labelled expand or contract,
and the chain upgrades cleanly from an empty database."""

import textwrap

import pytest
import sqlalchemy as sa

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


def test_the_planning_status_revision_backfills_existing_households_as_accepted_by_their_creator(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0016")
    admin = "00000000-0000-0000-0000-000000000001"
    query(empty_db, f"INSERT INTO users (id, name, email, role) VALUES ('{admin}', 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, f"INSERT INTO households (id, name, default_side, created_by) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride', '{admin}')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT planning_status, proposer_id::text, accepted_by::text, accepted_at IS NOT NULL FROM households") == [
        ("accepted", admin, admin, True)
    ]
    # The previous API version inserts without the new columns: still an accepted Household.
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES (gen_random_uuid(), 'H2', 'groom')")
    assert query(empty_db, "SELECT count(*) FROM households WHERE planning_status = 'accepted'") == [(2,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0017")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, "INSERT INTO households (id, name, default_side, planning_status) VALUES (gen_random_uuid(), 'H', 'bride', 'maybe')")
    engine.dispose()


def test_the_proposals_revision_backfills_a_direct_proposal_and_history_and_is_forward_only(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0017")
    admin = "00000000-0000-0000-0000-000000000001"
    query(empty_db, f"INSERT INTO users (id, name, email, role) VALUES ('{admin}', 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, f"INSERT INTO households (id, name, default_side, created_by) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride', '{admin}')")
    query(empty_db, f"UPDATE households SET proposer_id = '{admin}', accepted_by = '{admin}', accepted_at = now()")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT proposer_id::text, how, withdrawn_at IS NULL FROM proposals") == [(admin, "direct", True)]
    assert query(empty_db, "SELECT event FROM planning_history ORDER BY seq") == [("proposed",), ("accepted",)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0018")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, "INSERT INTO planning_history (id, household_id, event) SELECT gen_random_uuid(), id, 'vanished' FROM households")
    with pytest.raises(sa.exc.IntegrityError):  # one proposal per proposer per Household
        query(empty_db, f"INSERT INTO proposals (id, household_id, proposer_id) SELECT gen_random_uuid(), id, '{admin}' FROM households")
    engine.dispose()


def test_0019_adds_the_contact_correction_record_as_an_expand_with_no_downgrade(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM contact_corrections") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0019")
    assert revision.down_revision == "0018" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):  # a correction needs a real Household
        query(
            empty_db,
            "INSERT INTO contact_corrections (id, household_id, contact_id, kind, action, actor_id)"
            " VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), 'phone', 'fixed', gen_random_uuid())",
        )


def test_0023_adds_circle_entries_as_an_expand_with_no_downgrade(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM circle_entries") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0023")
    assert revision.down_revision == "0022" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):  # an entry needs a real Inviter and Household
        query(
            empty_db,
            "INSERT INTO circle_entries (id, inviter_id, household_id, kind, added_by)"
            " VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), 'added', gen_random_uuid())",
        )
    allowed = query(empty_db, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'planning_history_event_check'")[0][0]
    assert all(event in allowed for event in ("circle_added", "circle_removed", "own_household_marked", "proposer_changed", "accepted"))



def test_0024_adds_household_invitations_as_an_expand_with_no_downgrade(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM household_invitations") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0024")
    assert revision.down_revision == "0023" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):  # an Invitation needs a real Household and Ceremony
        query(
            empty_db,
            "INSERT INTO household_invitations (id, household_id, ceremony_id) VALUES (gen_random_uuid(), gen_random_uuid(), gen_random_uuid())",
        )


def test_the_health_notes_revision_is_an_expand_that_upgrades_a_database_with_guests_on_it(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0019")
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride')")
    query(empty_db, "INSERT INTO guests (id, household_id, name, side) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1', 'G', 'bride')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM guests") == [(1,)]
    for table in ("consents", "health_notes", "health_note_views"):
        assert query(empty_db, f"SELECT count(*) FROM {table}") == [(0,)], table
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0020")
    assert revision.down_revision == "0019"
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_ceremony_name_sources_revision_registers_existing_ceremonies_for_translation(empty_db, app_env):
    """#170: Ceremonies made before names were translated on save get a translation source (so the
    next catalogue sync translates them); a removed one doesn't, and running again adds nothing."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    revision = next(s for s in script_directory().walk_revisions() if s.path.endswith("_ceremony_name_sources.py"))
    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), revision.down_revision)
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")
    insert = (
        "INSERT INTO ceremonies (id, name, kind, city, created_by{removed}) VALUES"
        " ('{id}', '{name}', 'marriage', 'Bengaluru', '00000000-0000-0000-0000-000000000001'{removed_value})"
    )
    query(empty_db, insert.format(id="00000000-0000-0000-0000-0000000000c1", name="Haldi", removed="", removed_value=""))
    query(empty_db, insert.format(id="00000000-0000-0000-0000-0000000000c2", name="Gone", removed=", removed_at, removed_by", removed_value=", now(), '00000000-0000-0000-0000-000000000001'"))

    assert ops.main(["migrate"]) == 0

    assert revision.module.phase == "expand" and not hasattr(revision.module, "downgrade")
    assert query(empty_db, "SELECT key, english, origin, owner_id::text FROM translation_sources WHERE origin = 'ceremony'") == [
        ("ceremony.00000000-0000-0000-0000-0000000000c1.name", "Haldi", "ceremony", "00000000-0000-0000-0000-0000000000c1"),
    ]
    engine.dispose()


def test_the_help_number_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0021")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'super_admin')")
    query(
        empty_db,
        "INSERT INTO settings_history (setting, old_value, new_value, changed_by)"
        " VALUES ('size_cap', 8, 10, '00000000-0000-0000-0000-000000000001')",
    )

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT setting, old_value, new_value, old_text FROM settings_history") == [("size_cap", 8, 10, None)]
    assert query(empty_db, "SELECT name, phone FROM help_number") == [(None, None)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0022")
    assert revision.down_revision == "0021"
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    # The database refuses a name without a phone, and a phone that isn't E.164, whatever writes.
    import sqlalchemy as sa

    for bad in ("name = 'A'", "name = 'A', phone = '98450 12345'"):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, f"UPDATE help_number SET {bad} WHERE id = 1")
    app = role_url(empty_db, "wedding_app")
    query(app, "UPDATE help_number SET name = 'A', phone = '+919845012345' WHERE id = 1")
    engine.dispose()


def test_the_external_links_revision_is_a_forward_only_expand_that_upgrades_a_database_with_ceremonies(empty_db, app_env):
    """External Links (Spec 3.2, #180) upgrade from the revision before them with a Ceremony already there."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    revision = next(s for s in script_directory().walk_revisions() if s.path.endswith("_external_links.py"))
    app_env(app_env="dev", database_url=empty_db)
    engine = create_engine(empty_db)
    command.upgrade(alembic_config(engine, "dev"), revision.down_revision)
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'A', 'a@seed.invalid', 'admin')")
    query(
        empty_db,
        "INSERT INTO ceremonies (id, name, kind, city, created_by) SELECT gen_random_uuid(), 'C', 'marriage', 'Bengaluru', id FROM users",
    )

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM ceremonies") == [(1,)]
    assert query(empty_db, "SELECT count(*) FROM ceremony_external_links") == [(0,)]
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_ceremony_assets_revision_is_an_expand_that_upgrades_a_database_with_a_ceremony_on_it(empty_db, app_env):
    """Ceremony Assets (Spec 3.2, #178) upgrade from the revision before them, keep existing rows and start empty."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    revision = next(s for s in script_directory().walk_revisions() if s.path.endswith("_ceremony_assets.py"))
    app_env(app_env="dev", database_url=empty_db)
    engine = create_engine(empty_db)
    command.upgrade(alembic_config(engine, "dev"), revision.down_revision)
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, "INSERT INTO ceremonies (id, name, kind, city, created_by) SELECT gen_random_uuid(), 'C', 'marriage', 'Bengaluru', id FROM users")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM ceremonies") == [(1,)]
    assert query(empty_db, "SELECT count(*) FROM ceremony_assets") == [(0,)]
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_ceremony_asset_keeping_revision_is_an_expand_that_keeps_existing_assets_and_enforces_one_shared_per_language(empty_db, app_env):
    """Keeping Ceremony Assets right (Spec 3.2, #179) upgrade from the revision before, keep an existing asset and add the unique index."""
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    revision = next(s for s in script_directory().walk_revisions() if s.path.endswith("_ceremony_asset_keeping.py"))
    app_env(app_env="dev", database_url=empty_db)
    engine = create_engine(empty_db)
    command.upgrade(alembic_config(engine, "dev"), revision.down_revision)
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES (gen_random_uuid(), 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, "INSERT INTO ceremonies (id, name, kind, city, created_by) SELECT gen_random_uuid(), 'C', 'marriage', 'Bengaluru', id FROM users")
    query(
        empty_db,
        "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name, uploaded_by)"
        " SELECT gen_random_uuid(), c.id, 'card', 'L', 'ready', 'ceremony-assets/a/b.png', 'image/png', 5, 'b.png', u.id FROM ceremonies c, users u",
    )

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT language, position, shared_by_default, retired_at, deleted_at FROM ceremony_assets") == [(None, 0, False, None, None)]
    insert = (
        "INSERT INTO ceremony_assets (id, ceremony_id, kind, label, status, storage_key, content_type, size_bytes, original_file_name,"
        " uploaded_by, language, shared_by_default) SELECT gen_random_uuid(), c.id, 'card', 'L', 'ready', %s, 'image/png', 5, 'b.png', u.id, %s, true"
        " FROM ceremonies c, users u"
    )
    for key, language in (("k1", "NULL"), ("k2", "'kn'"), ("k3", "'en'")):
        query(empty_db, insert % (f"'{key}'", language))
    for key, language in (("k4", "NULL"), ("k5", "'kn'")):
        with pytest.raises(Exception, match="ceremony_assets_one_shared_per_language"):
            query(empty_db, insert % (f"'{key}'", language))
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_0029_adds_invitation_previews_as_an_expand_with_no_downgrade(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM invitation_previews") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0029")
    assert revision.down_revision == "0028" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")


def test_the_places_revision_is_an_expand_that_upgrades_from_the_previous_revision_and_the_database_keeps_its_rules(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0034")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM places") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0035")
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
    command.upgrade(alembic_config(engine, "dev"), "0035")
    query(empty_db, "INSERT INTO users (id, name, email, role) VALUES ('00000000-0000-0000-0000-000000000001', 'A', 'a@seed.invalid', 'admin')")
    query(empty_db, "INSERT INTO ceremonies (id, name, kind, city, created_by) VALUES ('00000000-0000-0000-0000-0000000000c1', 'C', 'marriage', 'Bengaluru', '00000000-0000-0000-0000-000000000001')")

    assert ops.main(["migrate"]) == 0

    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0036")
    assert revision.module.phase == "expand" and revision.down_revision == "0035"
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
    command.upgrade(alembic_config(engine, "dev"), "0036")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM vendors") == [(0,)]
    assert query(empty_db, "SELECT count(*) FROM vehicle_types") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0037")
    assert revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


def test_the_hotels_revision_is_an_expand_that_upgrades_from_the_vendors_revision_and_the_database_keeps_its_rules(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0037")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM hotels, room_types, room_block_nights") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0038")
    assert revision.module.phase == "expand"
    assert revision.module.down_revision == "0037"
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


def test_the_attendance_revision_is_an_expand_that_upgrades_a_database_with_history_on_it(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0042")
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride')")
    query(empty_db, "INSERT INTO household_history (id, household_id, how, action) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1', 'app', 'household_created')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM attendance") == [(0,)]
    assert query(empty_db, "SELECT link_id FROM household_history") == [(None,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0043")
    assert revision.down_revision == "0042" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):  # an answer needs a real Guest and Ceremony
        query(
            empty_db,
            "INSERT INTO attendance (guest_id, ceremony_id, answer, actor_kind, link_id, how, on_behalf, at)"
            " VALUES (gen_random_uuid(), gen_random_uuid(), 'attending', 'household_link', gen_random_uuid(), 'app', false, now())",
        )
    engine.dispose()


def test_the_privacy_notice_revision_is_an_expand_that_keeps_the_consents_already_given(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0048")
    household, guest, user = (f"00000000-0000-0000-0000-0000000000{n}" for n in ("a1", "a2", "a3"))
    query(empty_db, f"INSERT INTO households (id, name, default_side) VALUES ('{household}', 'H', 'bride')")
    query(empty_db, f"INSERT INTO guests (id, household_id, name, side) VALUES ('{guest}', '{household}', 'G', 'bride')")
    query(empty_db, f"INSERT INTO users (id, name, email, role, active) VALUES ('{user}', 'U', 'u@seed.invalid', 'admin', true)")
    given = (
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via, wording_key, wording_version)"
        f" VALUES (gen_random_uuid(), 'health_note', '{guest}', '{guest}', 'self', '{user}', 'staff_on_behalf', 'health_note', 1)"
    )
    query(empty_db, given)

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT language FROM consents") == [(None,)]
    query(empty_db, given)  # the previous Release still writes its Health Note Consents
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0049")
    assert revision.down_revision == "0048" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")

    notice = (
        "INSERT INTO consents (id, kind, subject_household_id, given_via, wording_key, wording_version, language)"
        f" VALUES (gen_random_uuid(), 'privacy_notice', '{household}', 'household_link', 'privacy_notice', 2, {{language}})"
    )
    query(empty_db, notice.format(language="'kn'"))
    for bad in (
        notice.format(language="'kn'"),  # one live Privacy Notice Consent per subject and version
        notice.format(language="NULL"),
        given.replace("'self'", "NULL"),  # a Health Note names who agreed
    ):
        with pytest.raises(sa.exc.IntegrityError):
            query(empty_db, bad)
    engine.dispose()


def test_0050_adds_the_families_names_empty_beside_the_planning_rules(empty_db, app_env):
    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT families_names FROM planning_settings") == [(None,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0050")
    assert revision.down_revision == "0049" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")


def test_the_link_consents_revision_is_an_expand_that_keeps_staff_entered_notes_and_takes_link_ones(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0049")
    household, guest, user, consent = (f"00000000-0000-0000-0000-0000000000{n}" for n in ("a1", "a2", "a3", "a4"))
    query(empty_db, f"INSERT INTO households (id, name, default_side) VALUES ('{household}', 'H', 'bride')")
    query(empty_db, f"INSERT INTO guests (id, household_id, name, side) VALUES ('{guest}', '{household}', 'G', 'bride')")
    query(empty_db, f"INSERT INTO users (id, name, email, role, active) VALUES ('{user}', 'U', 'u@seed.invalid', 'admin', true)")
    query(
        empty_db,
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, relayed_by, given_via, wording_key, wording_version)"
        f" VALUES ('{consent}', 'health_note', '{guest}', '{guest}', 'self', '{user}', 'staff_on_behalf', 'health_note', 1)",
    )
    note = "INSERT INTO health_notes (guest_id, sealed, consent_id, entered_by) VALUES ('{g}', '\\x00', '{c}', {by})"
    query(empty_db, note.format(g=guest, c=consent, by=f"'{user}'"))

    assert ops.main(["migrate"]) == 0

    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0052")
    assert revision.down_revision == "0051" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    query(empty_db, "DELETE FROM health_notes")
    query(empty_db, note.format(g=guest, c=consent, by="NULL"))  # a note added on a link names no User
    query(empty_db, "UPDATE consents SET withdrawn_at = now(), withdrawn_how = 'withdrawn', withdrawn_via = 'guest_link'")
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, "UPDATE consents SET withdrawn_via = 'pigeon'")
    engine.dispose()


def test_the_guardian_consent_revision_is_an_expand_allowing_one_live_consent_per_child_and_wording(empty_db, app_env):
    import sqlalchemy as sa

    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0053")
    assert revision.down_revision == "0052" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    household, child, adult = (f"00000000-0000-0000-0000-0000000000{n}" for n in ("b1", "b2", "b3"))
    query(empty_db, f"INSERT INTO households (id, name, default_side) VALUES ('{household}', 'H', 'bride')")
    for guest in (child, adult):
        query(empty_db, f"INSERT INTO guests (id, household_id, name, side) VALUES ('{guest}', '{household}', 'G', 'bride')")
    assert query(empty_db, f"SELECT minor_age_erased FROM guests WHERE id = '{child}'") == [(False,)]
    consent = (
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, given_via, wording_key, wording_version)"
        f" VALUES (gen_random_uuid(), 'guardian', '{child}', '{adult}', 'guardian', 'household_link', 'guardian', 1)"
    )
    query(empty_db, consent)
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, consent)


def test_the_withdrawing_guest_revision_is_an_expand_leaving_earlier_consents_unnamed(empty_db, app_env):
    import sqlalchemy as sa

    app_env(app_env="dev", **roles_env(empty_db))
    assert ops.main(["migrate"]) == 0

    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0054")
    assert revision.down_revision == "0053" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    household, guest = (f"00000000-0000-0000-0000-0000000000{n}" for n in ("c1", "c2"))
    query(empty_db, f"INSERT INTO households (id, name, default_side) VALUES ('{household}', 'H', 'bride')")
    query(empty_db, f"INSERT INTO guests (id, household_id, name, side) VALUES ('{guest}', '{household}', 'G', 'bride')")
    query(
        empty_db,
        "INSERT INTO consents (id, kind, subject_guest_id, given_by_guest_id, given_as, given_via, wording_key, wording_version)"
        f" VALUES (gen_random_uuid(), 'guardian', '{guest}', '{guest}', 'guardian', 'guest_link', 'guardian', 1)",
    )
    assert query(empty_db, "SELECT withdrawn_by_guest_id FROM consents") == [(None,)]
    query(empty_db, f"UPDATE consents SET withdrawn_by_guest_id = '{guest}'")
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, "UPDATE consents SET withdrawn_by_guest_id = gen_random_uuid()")


def test_the_enter_rsvps_defaults_revision_is_an_expand_that_sets_only_an_empty_default_and_takes_message(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0054")
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride')")
    history = "INSERT INTO household_history (id, household_id, how, action) VALUES (gen_random_uuid(), '00000000-0000-0000-0000-0000000000a1', '{how}', 'x')"
    query(empty_db, history.format(how="phone"))
    with pytest.raises(sa.exc.IntegrityError):
        query(empty_db, history.format(how="message"))

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT default_roles FROM enter_rsvps_rules") == [(["admin", "inviter"],)]
    query(empty_db, history.format(how="message"))
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0055")
    assert revision.down_revision == "0054" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()


@pytest.mark.parametrize(
    "writes, kept",
    [
        ([{"default_roles": []}], []),
        ([{"default_roles": ["coordinator"]}], ["coordinator"]),
        ([{"default_roles": ["admin"]}, {"default_roles": []}], []),  # changed, then put back
        # One timestamp and one "by" cover both rules, so a change to who may ask leaves the default too.
        ([{"requester_roles": ["admin"]}], []),
    ],
    ids=["emptied", "changed", "reverted", "only who may ask changed"],
)
def test_the_enter_rsvps_defaults_revision_leaves_rules_the_super_admin_ever_saved(empty_db, app_env, writes, kept):
    from types import SimpleNamespace

    from alembic import command

    from wedding_api.db import alembic_config, create_engine
    from wedding_api.rsvp_access import Rules, write_rules

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0054")
    boss = "00000000-0000-0000-0000-000000000001"
    query(empty_db, f"INSERT INTO users (id, name, email, role) VALUES ('{boss}', 'S', 's@seed.invalid', 'super_admin')")
    with engine.begin() as conn:
        for change in writes:
            write_rules(conn, Rules(**change), SimpleNamespace(id=boss))

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT default_roles FROM enter_rsvps_rules") == [(kept,)]
    engine.dispose()


def test_the_transfer_needs_revision_is_an_expand_that_upgrades_from_the_previous_revision(empty_db, app_env):
    import sqlalchemy as sa
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0057")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT count(*) FROM transfer_needs") == [(0,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0058")
    assert revision.down_revision == "0057" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    with pytest.raises(sa.exc.IntegrityError):  # a needed ride has a place, a city and a time
        query(
            empty_db,
            "INSERT INTO transfer_needs (guest_id, ceremony_id, kind, need, actor_kind, link_id, how, on_behalf, at)"
            " VALUES (gen_random_uuid(), gen_random_uuid(), 'arrival', 'needed', 'household_link', gen_random_uuid(), 'app', false, now())",
        )
    engine.dispose()


def test_the_household_cards_revision_is_an_expand_that_leaves_households_unticked(empty_db, app_env):
    from alembic import command

    from wedding_api.db import alembic_config, create_engine

    app_env(app_env="dev", **roles_env(empty_db))
    engine = create_engine(role_url(empty_db, "wedding_migrator"))
    command.upgrade(alembic_config(engine, "dev"), "0060")
    query(empty_db, "INSERT INTO households (id, name, default_side) VALUES ('00000000-0000-0000-0000-0000000000a1', 'H', 'bride')")

    assert ops.main(["migrate"]) == 0

    assert query(empty_db, "SELECT send_each_ceremony_asset FROM households") == [(False,)]
    revision = next(s for s in script_directory().walk_revisions() if s.revision == "0061")
    assert revision.down_revision == "0060" and revision.module.phase == "expand"
    assert not hasattr(revision.module, "downgrade")
    engine.dispose()
