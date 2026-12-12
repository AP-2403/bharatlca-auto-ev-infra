"""Apply db/migrations/*.sql and create the read-only login used by the database explorer (api/dbexplorer.py).

    python -m db.migrate                 # on $DATABASE_URL; safe to repeat

Every migration file is idempotent, so there is no version table: the whole folder is applied in name order on each
run. `db.connect.reset_schema` calls `apply` after db/schema.sql, so a reset database and the test database always
have them.

The reader login `bharatlca_reader` is created here, not in a .sql file, because its password must not be in the
repository for a hosted database: it comes from $BHARATLCA_READER_PASSWORD. On a local database (host localhost or
the compose service `db`) a fixed development password is used when the variable is unset; on any other host the
variable is required. The password is set as a SCRAM verifier where the server accepts one (stock PostgreSQL), and
as plain text, hashed by the server, where it does not (Neon accepts plain passwords only, and needs about 60 bits
of entropy: a `secrets.token_urlsafe(24)` password has 192).
"""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg import sql

from db.connect import DEV_READER_PASSWORD, READER_ROLE, is_local

MIGRATIONS = Path(__file__).resolve().parent / "migrations"
# Per-login limits of the reader (A-DB-03). statement_timeout is the hard stop of the query console.
READER_SETTINGS = {
    "statement_timeout": "5s",
    "lock_timeout": "2s",
    "idle_in_transaction_session_timeout": "15s",
    "default_transaction_read_only": "on",
    "search_path": "public",
    "work_mem": "16MB",
    "temp_file_limit": "128MB",           # superuser-only setting: skipped where the admin login may not set it
}


READER_CONNECTION_LIMIT = 30              # how many explorer requests can hold a database session at once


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
            with conn.transaction():                       # a savepoint inside the caller's transaction
                cur.execute(stmt.format(sql.Identifier(READER_ROLE), limit, sql.Literal(secret)))
            return "verifier"
        except psycopg.errors.InsufficientPrivilege:
            raise                                          # not about the password's form: plaintext would not help
        except psycopg.DatabaseError:                      # Neon's error code is not documented: any other refusal
            pass
    cur.execute(stmt.format(sql.Identifier(READER_ROLE), limit, sql.Literal(pw)))
    return "plaintext"


def ensure_reader(conn: psycopg.Connection, password: str | None = None) -> None:
    role = sql.Identifier(READER_ROLE)
    pw = password or reader_password(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER_ROLE,))
        if not cur.fetchone():
            try:
                with conn.transaction():
                    cur.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
            except psycopg.errors.DuplicateObject:         # created by a parallel run
                pass
        set_reader_password(conn, cur, pw)
        for k, v in READER_SETTINGS.items():
            try:
                with conn.transaction():
                    cur.execute(sql.SQL("ALTER ROLE {} SET {} = {}").format(role, sql.Identifier(k), sql.Literal(v)))
            except psycopg.errors.InsufficientPrivilege:
                if k != "temp_file_limit":
                    raise
        cur.execute("""SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                              OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid)
                       FROM pg_roles r WHERE rolname = %s""", (READER_ROLE,))
        if cur.fetchone()[0]:
            raise MigrationError(f"{READER_ROLE} has an administrative attribute or is a member of another role; "
                                 "the explorer needs a plain login")


def apply(conn: psycopg.Connection, password: str | None = None) -> list[str]:
    """Create the reader login, then run every migration file. Returns the file names applied.
    Works on an autocommit connection (each file is one transaction) and inside the caller's transaction."""
    ensure_reader(conn, password)
    done = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(f.read_text())
        done.append(f.name)
    return done


def main() -> int:
    from db.connect import connect
    with connect() as conn:
        print("applied: " + ", ".join(apply(conn)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
