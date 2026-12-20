-- The two database roles (ADR-024, Spec 0.2 #157), run once per database by a role that
-- can create roles: the Supabase `postgres` user in staging and production
-- (docs/developer/getting-started.md), the cluster's superuser in dev and CI
-- (scripts/dev/session-start.sh, api/tests/conftest.py).
--
--   wedding_migrator  owns schema public: runs migrations, seed and reset-and-seed.
--   wedding_app       the API: reads and writes rows, never creates, alters, drops or
--                     truncates. It gets its rights only through default privileges.
--
-- Safe to run again, and alongside another run in the same cluster: roles are
-- cluster-wide, everything else here is per database. It sets no passwords; in Supabase
-- set them afterwards with ALTER ROLE (getting-started). Plain SQL only (no psql commands, no percent signs), so it pastes into
-- the Supabase SQL editor and runs through psql or a driver alike.

DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wedding_migrator') THEN
    BEGIN
      CREATE ROLE wedding_migrator LOGIN;
    EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;  -- created by a concurrent run
    END;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wedding_app') THEN
    BEGIN
      CREATE ROLE wedding_app LOGIN;
    EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL;
    END;
  END IF;
  -- The role running this must be able to SET ROLE to the migrator to hand it the schema
  -- (Supabase's postgres is not a superuser; on PostgreSQL 16 creating a role only grants its
  -- creator ADMIN, not SET). A superuser can already.
  IF NOT pg_has_role(current_user, 'wedding_migrator', 'SET') THEN
    EXECUTE 'GRANT wedding_migrator TO ' || quote_ident(current_user);
  END IF;
  -- The migrator recreates public on reset-and-seed, so it needs CREATE on the database.
  EXECUTE 'GRANT CREATE ON DATABASE ' || quote_ident(current_database()) || ' TO wedding_migrator';
END
$roles$;

ALTER SCHEMA public OWNER TO wedding_migrator;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO wedding_app;

-- Not tied to the schema, so they survive reset-and-seed dropping and recreating it: every
-- table and sequence the migrator creates is open to the app for rows, nothing more.
ALTER DEFAULT PRIVILEGES FOR ROLE wedding_migrator GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO wedding_app;
ALTER DEFAULT PRIVILEGES FOR ROLE wedding_migrator GRANT USAGE, SELECT ON SEQUENCES TO wedding_app;
