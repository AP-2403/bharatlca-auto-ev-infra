-- Database explorer (api/dbexplorer.py): what the read-only login `bharatlca_reader` may see, and the search index.
-- Idempotent: db/migrate.py applies every file in this folder on each run (after db/schema.sql on a reset, and on
-- an existing database with `python -m db.migrate`). The role itself and its password are set in db/migrate.py.
--
-- Rules (A-DB-01, A-DB-02 in api/dbexplorer.py):
--   * the reader may SELECT the tables of schema public and nothing else; it gets no access to schema vault
--     (N8 supplier entries), no sequences, no temporary tables, no CREATE;
--   * a submission is public only once a reviewer approved it; the audit-log rows of a submission follow it.

CREATE EXTENSION IF NOT EXISTS pg_trgm;                -- fuzzy search (word_similarity) and ILIKE indexes

CREATE INDEX IF NOT EXISTS process_name_trgm ON process USING gin (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS flow_name_trgm    ON flow    USING gin (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS source_title_trgm ON source  USING gin (title gin_trgm_ops);

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO bharatlca_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM bharatlca_reader;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM bharatlca_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO bharatlca_reader;

DO $$
BEGIN
    EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
    IF EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'vault') THEN
        REVOKE ALL ON SCHEMA vault FROM PUBLIC, bharatlca_reader;
        REVOKE ALL ON ALL TABLES IN SCHEMA vault FROM PUBLIC, bharatlca_reader;
    END IF;
END $$;

-- Large objects are the one thing any login may create by default; the reader may not (A-DB-01).
DO $$
DECLARE f text;
BEGIN
    FOREACH f IN ARRAY ARRAY['lo_creat(integer)', 'lo_create(oid)', 'lo_from_bytea(oid, bytea)',
                             'lo_open(oid, integer)', 'lowrite(integer, bytea)', 'lo_put(oid, bigint, bytea)',
                             'lo_unlink(oid)', 'lo_truncate(integer, integer)', 'lo_truncate64(integer, bigint)']
    LOOP
        BEGIN
            EXECUTE format('REVOKE EXECUTE ON FUNCTION pg_catalog.%s FROM PUBLIC', f);
        EXCEPTION WHEN insufficient_privilege OR undefined_function THEN
            RAISE NOTICE 'large-object function % left as is (%)', f, SQLERRM;   -- managed PostgreSQL (Neon)
        END;
    END LOOP;
END $$;

-- Row-level rules. `all_rows` lets every login that has the table privilege work as before (the table owner is
-- never restricted anyway; this covers a hosted database where the API's login is not the owner). The
-- RESTRICTIVE policy is ANDed on top of it for the reader only.
ALTER TABLE submission ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS all_rows ON submission;
DROP POLICY IF EXISTS reader_reviewed ON submission;
CREATE POLICY all_rows ON submission USING (true) WITH CHECK (true);
CREATE POLICY reader_reviewed ON submission AS RESTRICTIVE FOR SELECT TO bharatlca_reader
    USING (status IN ('approved', 'released'));

ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS all_rows ON audit_log;
DROP POLICY IF EXISTS reader_reviewed ON audit_log;
CREATE POLICY all_rows ON audit_log USING (true) WITH CHECK (true);
CREATE POLICY reader_reviewed ON audit_log AS RESTRICTIVE FOR SELECT TO bharatlca_reader
    USING (object_type <> 'submission'
           OR object_id !~ '^[0-9]+$'                -- ETL template loads: object_id lists the process ids
           OR EXISTS (SELECT 1 FROM submission s WHERE s.id::text = audit_log.object_id));   -- visible ones only

-- All visitors share the reader login, and a login may read the running queries of its own sessions in
-- pg_stat_activity: one visitor could read another's SQL and the API server's address. Closed where the
-- admin login is allowed to (not on managed PostgreSQL, where the notice says so).
DO $$
DECLARE s text;
BEGIN
    FOREACH s IN ARRAY ARRAY['REVOKE ALL ON pg_catalog.pg_stat_activity FROM PUBLIC',
                             'REVOKE EXECUTE ON FUNCTION pg_catalog.pg_stat_get_activity(integer) FROM PUBLIC']
    LOOP
        BEGIN
            EXECUTE s;
        EXCEPTION WHEN insufficient_privilege OR undefined_function OR undefined_table THEN
            RAISE NOTICE 'not applied: % (%)', s, SQLERRM;
        END;
    END LOOP;
END $$;
