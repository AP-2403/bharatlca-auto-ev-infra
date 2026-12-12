-- Server functions the shared read-only login must not run (A-DB-01). Idempotent, like every file here.
--
-- Every visitor of the database explorer uses the one login `bharatlca_reader`, and PostgreSQL lets a login read and
-- signal its own sessions. 001_explorer.sql closed pg_stat_activity; the functions below reach the same sessions
-- another way: the pg_stat_get_backend_* family shows the SQL other visitors are running and the API server's address,
-- pg_cancel_backend / pg_terminate_backend stop their connections, and a session-level advisory lock can outlive the
-- request on a transaction-mode pooler and block a migration (db/migrate.py waits on pg_advisory_xact_lock, which
-- stays open). The table owner and superusers are not affected.
--
-- A managed database (Neon) may refuse a REVOKE on a pg_catalog function; then the notice says so, and the view
-- auth.reader_open_functions (shown on GET /admin/database and GET /health/ready) lists what the reader can still run.

DO $$
DECLARE f text;
BEGIN
    FOREACH f IN ARRAY ARRAY[
        'pg_terminate_backend(integer, bigint)', 'pg_cancel_backend(integer)',
        'pg_stat_get_backend_idset()', 'pg_stat_get_backend_pid(integer)', 'pg_stat_get_backend_activity(integer)',
        'pg_stat_get_backend_client_addr(integer)', 'pg_stat_get_backend_client_port(integer)',
        'pg_stat_get_backend_userid(integer)', 'pg_stat_get_backend_dbid(integer)',
        'pg_stat_get_backend_start(integer)', 'pg_stat_get_backend_activity_start(integer)',
        'pg_stat_get_backend_xact_start(integer)', 'pg_stat_get_backend_wait_event(integer)',
        'pg_stat_get_backend_wait_event_type(integer)', 'pg_stat_get_backend_subxact(integer)',
        'pg_blocking_pids(integer)', 'pg_safe_snapshot_blocking_pids(integer)',
        'pg_isolation_test_session_is_blocked(integer, integer[])',
        'pg_advisory_lock(bigint)', 'pg_advisory_lock(integer, integer)',
        'pg_advisory_lock_shared(bigint)', 'pg_advisory_lock_shared(integer, integer)',
        'pg_try_advisory_lock(bigint)', 'pg_try_advisory_lock(integer, integer)',
        'pg_try_advisory_lock_shared(bigint)', 'pg_try_advisory_lock_shared(integer, integer)']
    LOOP
        BEGIN
            IF to_regprocedure('pg_catalog.' || f) IS NOT NULL THEN       -- pg_stat_get_backend_subxact is 16+
                EXECUTE format('REVOKE EXECUTE ON FUNCTION pg_catalog.%s FROM PUBLIC', f);
                EXECUTE format('REVOKE EXECUTE ON FUNCTION pg_catalog.%s FROM bharatlca_reader', f);
            END IF;
        EXCEPTION WHEN insufficient_privilege OR undefined_function THEN
            RAISE NOTICE 'function % left as is (%)', f, SQLERRM;          -- managed PostgreSQL (Neon)
        END;
    END LOOP;
END $$;

-- What the reader can still run of the list above (empty = closed). Read by the API's read-write login only: the
-- reader has no USAGE on schema auth.
CREATE OR REPLACE VIEW auth.reader_open_functions AS
    SELECT f AS signature
    FROM unnest(ARRAY[
        'pg_terminate_backend(integer,bigint)', 'pg_cancel_backend(integer)',
        'pg_stat_get_backend_idset()', 'pg_stat_get_backend_pid(integer)', 'pg_stat_get_backend_activity(integer)',
        'pg_stat_get_backend_client_addr(integer)', 'pg_stat_get_backend_client_port(integer)',
        'pg_stat_get_backend_userid(integer)', 'pg_stat_get_backend_dbid(integer)',
        'pg_stat_get_backend_start(integer)', 'pg_stat_get_backend_activity_start(integer)',
        'pg_stat_get_backend_xact_start(integer)', 'pg_stat_get_backend_wait_event(integer)',
        'pg_stat_get_backend_wait_event_type(integer)', 'pg_blocking_pids(integer)',
        'pg_advisory_lock(bigint)', 'pg_advisory_lock(integer,integer)',
        'pg_advisory_lock_shared(bigint)', 'pg_advisory_lock_shared(integer,integer)',
        'pg_try_advisory_lock(bigint)', 'pg_try_advisory_lock(integer,integer)',
        'pg_try_advisory_lock_shared(bigint)', 'pg_try_advisory_lock_shared(integer,integer)',
        'pg_stat_get_activity(integer)']) AS f
    WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bharatlca_reader')
      AND has_function_privilege('bharatlca_reader', f, 'EXECUTE')
    UNION ALL                       -- roles that would hand the reader every session's details or signal rights
    SELECT 'member of ' || r.rolname
    FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid JOIN pg_roles u ON u.oid = m.member
    WHERE u.rolname = 'bharatlca_reader' AND r.rolname IN ('pg_signal_backend', 'pg_read_all_stats', 'pg_monitor');
REVOKE ALL ON auth.reader_open_functions FROM PUBLIC;
