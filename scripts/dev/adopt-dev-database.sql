-- Dev only (scripts/dev/session-start.sh): hands a dev database made before the database
-- roles (#157), whose tables the superuser owns, to wedding_migrator, and opens its rows to
-- wedding_app, as api/sql/database-roles.sql would have from the start. Nothing is dropped,
-- so a session still connected as postgres keeps working. A no-op on a database made since.
DO $adopt$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.oid::regclass AS name, c.relkind FROM pg_class c
    WHERE c.relnamespace = 'public'::regnamespace AND c.relowner <> 'wedding_migrator'::regrole
      AND (c.relkind IN ('r', 'p', 'v', 'm', 'f')
           OR (c.relkind = 'S' AND NOT EXISTS (  -- a column's sequence follows its table
             SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype IN ('a', 'i'))))
  LOOP
    EXECUTE 'ALTER ' || CASE item.relkind WHEN 'S' THEN 'SEQUENCE' WHEN 'v' THEN 'VIEW'
      WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'f' THEN 'FOREIGN TABLE' ELSE 'TABLE' END
      || ' ' || item.name || ' OWNER TO wedding_migrator';
  END LOOP;
  FOR item IN
    SELECT p.oid::regprocedure AS name FROM pg_proc p
    WHERE p.pronamespace = 'public'::regnamespace AND p.proowner <> 'wedding_migrator'::regrole
  LOOP
    EXECUTE 'ALTER ROUTINE ' || item.name || ' OWNER TO wedding_migrator';
  END LOOP;
  FOR item IN
    SELECT t.oid::regtype AS name FROM pg_type t
    WHERE t.typnamespace = 'public'::regnamespace AND t.typowner <> 'wedding_migrator'::regrole
      AND t.typtype IN ('e', 'd', 'r')
  LOOP
    EXECUTE 'ALTER TYPE ' || item.name || ' OWNER TO wedding_migrator';
  END LOOP;
END
$adopt$;

GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO wedding_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO wedding_app;
