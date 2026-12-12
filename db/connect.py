"""Database connection helpers.

A hosted database is often reached through a connection pooler: Neon's pooled endpoint (host `ep-...-pooler....`)
runs PgBouncer in transaction mode, where a server connection is shared between clients transaction by transaction.

Assumptions:
  A-DEP-04  A connection goes through a transaction-mode pooler when BHARATLCA_DB_POOLER=on, or, when that variable
            is unset (auto), when a label of the host name ends in "-pooler" (Neon) or the host contains
            ".pooler." (Supabase). Through a pooler psycopg's automatic server-side prepared statements are switched
            off (prepare_threshold=None), since a statement prepared on one server connection may be looked up on
            another; psycopg then ignores prepare=True as well. The query console therefore prepares nothing: it
            sends its one statement unnamed through the extended protocol (binary=True), which PostgreSQL accepts
            for a single statement only, with or without a pooler, and rolls its transaction back afterwards.
            Schema changes and data loading use the direct (non-pooled) endpoint (scripts/neon_load.py).
"""
from __future__ import annotations

import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://bharatlca:bharatlca@localhost:5432/bharatlca"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"


def url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def is_pooled(conninfo: str) -> bool:
    """Whether `conninfo` goes through a transaction-mode pooler (A-DEP-04)."""
    flag = os.environ.get("BHARATLCA_DB_POOLER", "").strip().lower()
    if flag in ("1", "on", "true", "yes"):
        return True
    if flag in ("0", "off", "false", "no"):
        return False
    from psycopg.conninfo import conninfo_to_dict
    try:
        hosts = str(conninfo_to_dict(conninfo).get("host") or "").lower()
    except psycopg.ProgrammingError:
        return False
    return any(label.endswith("-pooler") or ".pooler." in h
               for h in hosts.split(",") for label in h.split("."))


def connect_kwargs(conninfo: str) -> dict:
    """Extra psycopg.connect arguments for this connection string: none, or no automatic prepare behind a pooler."""
    return {"prepare_threshold": None} if is_pooled(conninfo) else {}


def connect(autocommit: bool = True) -> psycopg.Connection:
    u = url()
    return psycopg.connect(u, autocommit=autocommit, **connect_kwargs(u))


# ---------------------------------------------------------------- read-only login (database explorer)
READER_ROLE = "bharatlca_reader"            # created by db/migrate.py; may only SELECT what db/migrations grants
DEV_READER_PASSWORD = "bharatlca_reader"    # local databases only (db/migrate.py refuses it on any other host)
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "db"}     # "db" is the compose service


def is_local(host: str | None) -> bool:
    return not host or host in LOCAL_HOSTS or host.startswith("/")          # "/..." is a unix socket


def reader_url(base: str | None = None) -> str | None:
    """Connection string of the read-only login, or None when it is not configured.

    $DATABASE_READER_URL wins. Without it, a local database gets the reader derived from `base` (default
    $DATABASE_URL): same host, port and database, the reader role and its development password (or
    $BHARATLCA_READER_PASSWORD). A hosted database must set DATABASE_READER_URL: there is no silent fallback to the
    read-write login.
    """
    explicit = os.environ.get("DATABASE_READER_URL")
    if explicit and base is None:
        return explicit
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    d = conninfo_to_dict(base or url())
    if not is_local(d.get("host")):
        return None
    d["user"], d["password"] = READER_ROLE, os.environ.get("BHARATLCA_READER_PASSWORD") or DEV_READER_PASSWORD
    return make_conninfo("", **d)


def reader_connect(base: str | None = None, **kw) -> psycopg.Connection:
    u = reader_url(base)
    if not u:
        raise RuntimeError("the read-only database login is not configured: set DATABASE_READER_URL")
    return psycopg.connect(u, **{**connect_kwargs(u), **kw})


def reset_schema(conn: psycopg.Connection) -> None:
    """Drop everything and apply db/schema.sql. Development and tests only."""
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; DROP SCHEMA IF EXISTS vault CASCADE;")
        cur.execute(SCHEMA.read_text())
    from db.migrate import apply
    apply(conn)                            # reader login, its grants, search index (db/migrations)
