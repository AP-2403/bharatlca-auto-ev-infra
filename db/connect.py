"""Database connection helpers."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg

DEFAULT_URL = "postgresql://bharatlca:bharatlca@localhost:5432/bharatlca"
SCHEMA = Path(__file__).resolve().parent / "schema.sql"


def url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def connect(autocommit: bool = True) -> psycopg.Connection:
    return psycopg.connect(url(), autocommit=autocommit)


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
    return psycopg.connect(u, **kw)


def reset_schema(conn: psycopg.Connection) -> None:
    """Drop everything and apply db/schema.sql. Development and tests only."""
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; DROP SCHEMA IF EXISTS vault CASCADE;")
        cur.execute(SCHEMA.read_text())
    from db.migrate import apply
    apply(conn)                            # reader login, its grants, search index (db/migrations)
