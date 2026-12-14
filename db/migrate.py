"""Apply db/migrations/*.sql and create the read-only login used by the database explorer (api/dbexplorer.py).

    python -m db.migrate                 # on $DATABASE_URL; safe to repeat

Files run in name order, each in its own transaction (or the caller's), under an advisory lock so two runs at once
do not interleave. Each file that ran is recorded with its sha256 in public.schema_migrations; on the next run a
recorded file with the same hash is skipped, so a deploy no longer re-takes table locks for nothing. Every file is
still written to be idempotent, so a file whose text changed since it was recorded is simply run again (and its new
hash recorded): editing a file is how a rule in it is changed, and it never leaves a database half-migrated. The
bookkeeping table lives in schema public, so `db.connect.reset_schema` (which drops public, then calls `apply` after
db/schema.sql) starts it afresh along with the data. The read-only login has no right to it.

A file whose first line is `-- migrate: no-transaction` runs outside a transaction (needed for CREATE INDEX
CONCURRENTLY on a big table); `apply` refuses it when called inside the caller's transaction.

After the files, `ANALYZE` refreshes the planner's statistics (and the row estimates of the admin Database page).
Small tables never reach autovacuum's threshold, so without it they stay "never analysed".

Timeouts per login (A-DB-09), set with ALTER ROLE because role settings also hold behind a transaction-mode pooler
(startup options do not): the reader keeps READER_SETTINGS; the login that runs the migrations, which is the API's
read-write login on the local and hosted databases, gets APP_SETTINGS, so a stuck request cannot hold locks on the
sign-in tables for ever. A script that needs longer sets its own limit for its session (`SET statement_timeout`).

The reader login `bharatlca_reader` is created here, not in a .sql file, because its password must not be in the
repository for a hosted database: it comes from $BHARATLCA_READER_PASSWORD. On a local database (host localhost or
the compose service `db`) a fixed development password is used when the variable is unset; on any other host the
variable is required. The password is set as a SCRAM verifier where the server accepts one (stock PostgreSQL), and
as plain text, hashed by the server, where it does not (Neon accepts plain passwords only, and needs about 60 bits
of entropy: a `secrets.token_urlsafe(24)` password has 192).
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

import psycopg
from psycopg import sql

from db.connect import DEV_READER_PASSWORD, READER_ROLE, is_local

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# Per-login limits of the reader (A-DB-03, A-DB-09). statement_timeout bounds every explorer request; the query
# console sets its own limit per query (api/dbexplorer.py, site setting console.timeout_s).
READER_SETTINGS = {
    "statement_timeout": "5s",
    "lock_timeout": "2s",
    "idle_in_transaction_session_timeout": "15s",
    "default_transaction_read_only": "on",
    "search_path": "public, extensions",   # pg_trgm lives in schema extensions (001_explorer.sql)
    "work_mem": "16MB",
    "temp_file_limit": "128MB",           # superuser-only setting: skipped where the admin login may not set it
}


READER_CONNECTION_LIMIT = 30              # how many explorer requests can hold a database session at once
# Per-login limits of the read-write login that runs the migrations (A-DB-09).
APP_SETTINGS = {
    "statement_timeout": "30s",
    "lock_timeout": "5s",
    "idle_in_transaction_session_timeout": "60s",
}
NO_TRANSACTION = "-- migrate: no-transaction"
_LOCK_KEY = 4_270_311                     # pg_advisory_xact_lock key of a migration run
BOOKKEEPING = """CREATE TABLE IF NOT EXISTS public.schema_migrations (
    filename   text PRIMARY KEY,
    sha256     text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    applied_at timestamptz NOT NULL DEFAULT now())"""


class MigrationError(RuntimeError):
    pass


def reader_password(conn: psycopg.Connection) -> str:
    pw = os.environ.get("BHARATLCA_READER_PASSWORD")
    if pw:
        return pw
    if is_local(conn.info.host):
        return DEV_READER_PASSWORD
    raise MigrationError(f"set BHARATLCA_READER_PASSWORD: {conn.info.host} is not a local database, so the "
                         "development password of the read-only login is refused")


def _role_change(conn: psycopg.Connection, cur: psycopg.Cursor, stmt: sql.Composable, tries: int = 5) -> None:
    """Run one CREATE/ALTER ROLE in a savepoint. Roles belong to the whole server, so two databases migrated at once
    (parallel test databases) can change the same role together; PostgreSQL then refuses one with "tuple
    concurrently updated", and that one is simply tried again."""
    for attempt in range(tries):
        try:
            with conn.transaction():
                cur.execute(stmt)
            return
        except psycopg.errors.InternalError_ as e:
            if "concurrently updated" not in str(e) or attempt == tries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def set_reader_password(conn: psycopg.Connection, cur: psycopg.Cursor, pw: str) -> str:
    """Give the reader login its password; -> "verifier" or "plaintext", whichever the server took.

    The SCRAM verifier is sent first, so the password itself is in no server log or activity view. A server that
    takes plain passwords only refuses it (Neon: "Neon only supports being given plaintext passwords"); then the
    password is sent as it is, over the same (TLS) connection, and the server hashes it. Neither is ever printed."""
    stmt = sql.SQL("ALTER ROLE {} LOGIN CONNECTION LIMIT {} PASSWORD {}")
    limit = sql.Literal(READER_CONNECTION_LIMIT)
    try:
        secret = conn.pgconn.encrypt_password(pw.encode(), READER_ROLE.encode(), b"scram-sha-256").decode()
    except (psycopg.Error, NotImplementedError):
        secret = None
    if secret:
        try:
            _role_change(conn, cur, stmt.format(sql.Identifier(READER_ROLE), limit, sql.Literal(secret)))
            return "verifier"
        except psycopg.errors.InsufficientPrivilege:
            raise                                          # not about the password's form: plaintext would not help
        except psycopg.DatabaseError:                      # Neon's error code is not documented: any other refusal
            pass
    _role_change(conn, cur, stmt.format(sql.Identifier(READER_ROLE), limit, sql.Literal(pw)))
    return "plaintext"


def _setting_value(name: str, value: str) -> sql.Composable:
    """search_path is a list of names: one quoted string would be read as a single schema called "public, extensions"."""
    if name == "search_path":
        return sql.SQL(", ").join(sql.Identifier(x.strip()) for x in value.split(","))
    return sql.Literal(value)


def ensure_reader(conn: psycopg.Connection, password: str | None = None) -> None:
    role = sql.Identifier(READER_ROLE)
    pw = password or reader_password(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER_ROLE,))
        if not cur.fetchone():
            try:
                _role_change(conn, cur, sql.SQL("CREATE ROLE {} LOGIN").format(role))
            except psycopg.errors.DuplicateObject:         # created by a parallel run
                pass
        set_reader_password(conn, cur, pw)
        for k, v in READER_SETTINGS.items():
            try:
                _role_change(conn, cur, sql.SQL("ALTER ROLE {} SET {} = {}").format(
                    role, sql.Identifier(k), _setting_value(k, v)))
            except psycopg.errors.InsufficientPrivilege:
                if k != "temp_file_limit":
                    raise
        cur.execute("""SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                              OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid)
                       FROM pg_roles r WHERE rolname = %s""", (READER_ROLE,))
        if cur.fetchone()[0]:
            raise MigrationError(f"{READER_ROLE} has an administrative attribute or is a member of another role; "
                                 "the explorer needs a plain login")


def ensure_app_settings(conn: psycopg.Connection) -> list[str]:
    """Give the current (read-write) login its timeouts (APP_SETTINGS); -> the settings it could not take.
    Never the reader, and never fatal: a managed database may refuse a setting, which then is reported."""
    skipped = []
    with conn.cursor() as cur:
        cur.execute("SELECT current_user")
        me = cur.fetchone()[0]
        if me == READER_ROLE:
            raise MigrationError("run the migrations as the database owner, not as the read-only login")
        for k, v in APP_SETTINGS.items():
            try:
                _role_change(conn, cur, sql.SQL("ALTER ROLE {} SET {} = {}").format(
                    sql.Identifier(me), sql.Identifier(k), sql.Literal(v)))
            except psycopg.errors.InsufficientPrivilege:
                skipped.append(k)
    return skipped


def _record(cur: psycopg.Cursor, name: str, digest: str) -> None:
    cur.execute("""INSERT INTO public.schema_migrations (filename, sha256) VALUES (%s, %s)
                   ON CONFLICT (filename) DO UPDATE SET sha256 = EXCLUDED.sha256, applied_at = now()""",
                (name, digest))


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply_files(conn: psycopg.Connection, password: str | None = None) -> list[tuple[str, str]]:
    """Create the reader login, then run the migration files that are new or changed since they were recorded.
    Returns (file name, "applied" | "changed" | "current") for every file, in order.
    Works on an autocommit connection (each file is one transaction) and inside the caller's transaction."""
    ensure_reader(conn, password)
    ensure_app_settings(conn)
    in_caller_txn = not conn.autocommit or conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE
    out = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        text, digest = f.read_text(), file_hash(f)
        if text.startswith(NO_TRANSACTION) and in_caller_txn:
            raise MigrationError(f"{f.name} must run outside a transaction: call apply on an autocommit connection")
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
            cur.execute(BOOKKEEPING)
            cur.execute("REVOKE ALL ON public.schema_migrations FROM PUBLIC")
            cur.execute("SELECT sha256 FROM public.schema_migrations WHERE filename = %s", (f.name,))
            row = cur.fetchone()
            if row and row[0] == digest:
                out.append((f.name, "current"))
                continue
            if not text.startswith(NO_TRANSACTION):
                cur.execute(text)
                _record(cur, f.name, digest)            # same transaction: a file and its record land together
        if text.startswith(NO_TRANSACTION):
            with conn.cursor() as cur:
                cur.execute(text)
            with conn.transaction(), conn.cursor() as cur:
                _record(cur, f.name, digest)
        out.append((f.name, "changed" if row else "applied"))
    with conn.cursor() as cur:
        cur.execute("ANALYZE")                 # statistics for the planner and the admin page's row estimates
    return out


def apply(conn: psycopg.Connection, password: str | None = None) -> list[str]:
    """Bring the database up to date (apply_files); -> the names of every migration file, all now in place."""
    done = apply_files(conn, password)
    upgrade_revisions(conn)
    return [name for name, _ in done]


def upgrade_revisions(conn: psycopg.Connection) -> None:
    """Run forward revisions after the five legacy scripts on the caller's transaction."""
    from alembic import command
    from alembic.config import Config

    from db.transaction import transaction_connection

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("alembic")).replace("%", "%%"))
    with transaction_connection(conn) as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")


def main() -> int:
    from db.connect import connect
    with connect() as conn:
        done = apply_files(conn)
        upgrade_revisions(conn)
        for name, state in done:
            print(f"{name}: {state}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
