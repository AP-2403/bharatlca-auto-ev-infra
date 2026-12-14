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
  A-DEP-08  The running API keeps two small pools of open connections (psycopg_pool), one for the read-write
            login and one for the read-only explorer login, each keyed by its connection string, opened when the
            app starts and closed when it stops (api/main.py lifespan). A request borrows a connection and gives
            it back, so it no longer pays a new connection (50-150 ms to a hosted database over TLS) each time.
            A pool holds 1 to BHARATLCA_DB_POOL_MAX connections (default 10; the explorer's pool half that), checks a
            connection before lending it (a hosted database closes idle ones), and waits at most 10 s for a free
            one before the request answers 503. Every borrowed read-only connection is reset (DISCARD ALL) when it
            comes back, so nothing a console query changed in its session reaches the next visitor. Code without
            a started app (scripts, the command line, tests that switch DATABASE_URL) connects directly, as before;
            behind a transaction-mode pooler the pools keep prepare_threshold=None (A-DEP-04).
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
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


def connect(autocommit: bool = True):
    """A read-write connection, used as `with connect() as c:`. Inside the running API (pools opened, A-DEP-08) an
    autocommit connection is borrowed from the pool of $DATABASE_URL and given back at the end of the block, with
    the same commit-or-rollback behaviour as a plain psycopg connection; otherwise a new connection."""
    u = url()
    pool = _pools.get(("writer", u)) if autocommit else None
    if pool is not None:
        return _borrow(pool)
    return psycopg.connect(u, autocommit=autocommit, **connect_kwargs(u))


# ---------------------------------------------------------------- connection pools (A-DEP-08)
POOL_TIMEOUT_S = 10.0
_pools: dict[tuple[str, str], object] = {}
_pools_lock = threading.Lock()


class PoolsUnavailable(RuntimeError):
    """psycopg_pool is not installed: the API connects directly."""


@contextmanager
def _borrow(pool) -> Iterator[psycopg.Connection]:
    with pool.connection(timeout=POOL_TIMEOUT_S) as c:
        yield c


def _pool_max() -> int:
    try:
        return max(2, int(os.environ.get("BHARATLCA_DB_POOL_MAX", "10")))
    except ValueError:
        return 10


def _reset_reader(conn: psycopg.Connection) -> None:
    """Forget everything a borrower changed in its session. DISCARD ALL cannot run inside a transaction, and a
    reader connection is not autocommit, so the reset runs in autocommit (else the pool throws the connection
    away and pooling does nothing). psycopg forgets its own prepared statements when it sees DISCARD ALL."""
    conn.autocommit = True
    conn.execute("DISCARD ALL")
    conn.autocommit = False
    conn.read_only = None


def _reset_writer(conn: psycopg.Connection) -> None:
    conn.autocommit = True


def orm_connection() -> psycopg.Connection:
    """SQLAlchemy owns this checkout. close_returns gives it back to the existing writer pool."""
    u = url()
    pool = _pools.get(("writer", u))
    if pool is None:
        return psycopg.connect(u, **connect_kwargs(u))
    conn = pool.getconn(timeout=POOL_TIMEOUT_S)
    conn.autocommit = False
    return conn


def _new_pool(conninfo: str, kind: str):
    try:
        from psycopg_pool import ConnectionPool
    except ImportError as e:
        raise PoolsUnavailable("psycopg_pool is not installed") from e
    if kind == "writer":
        kwargs, size, reset = {"autocommit": True, **connect_kwargs(conninfo)}, _pool_max(), _reset_writer
    else:
        kwargs = {"connect_timeout": 10, "prepare_threshold": None}     # reset with DISCARD ALL: prepare nothing
        size, reset = max(2, _pool_max() // 2), _reset_reader
    return ConnectionPool(conninfo, kwargs=kwargs, min_size=1, max_size=size, open=False, timeout=POOL_TIMEOUT_S,
                          close_returns=kind == "writer", check=ConnectionPool.check_connection,
                          reset=reset, max_idle=300, name=f"bharatlca-{kind}")


def open_pools() -> list[str]:
    """Open the writer and reader pools for the current connection strings (API start-up). Returns which opened.
    Does not wait for the database: a pool keeps trying in the background and a request waits up to 10 s."""
    opened = []
    targets = [("writer", url()), ("reader", reader_url())]
    with _pools_lock:
        for kind, u in targets:
            if not u or (kind, u) in _pools:
                continue
            pool = _new_pool(u, kind)
            pool.open(wait=False)
            _pools[(kind, u)] = pool
            opened.append(kind)
    return opened


def close_pools() -> None:
    with _pools_lock:
        pools, _ = list(_pools.values()), _pools.clear()
    for p in pools:
        try:
            p.close(timeout=5)
        except Exception:                      # closing must never stop a shutdown
            logging.getLogger("bharatlca.db").warning("a connection pool did not close cleanly", exc_info=True)


class NotConfigured(RuntimeError):
    """The read-only login has no connection string (DATABASE_READER_URL on a hosted database)."""


@contextmanager
def probe(kind: str, timeout_s: float = 2.0) -> Iterator[psycopg.Connection]:
    """A connection for a health check that gives up after about `timeout_s`: from the pool when one is open."""
    u = url() if kind == "writer" else reader_url()
    if not u:
        raise NotConfigured(kind)
    pool = _pools.get((kind, u))
    if pool is not None:
        with pool.connection(timeout=timeout_s) as c:
            yield c
        return
    kw = {**connect_kwargs(u), "connect_timeout": max(1, int(timeout_s))}
    if not is_pooled(u):                       # PgBouncer refuses start-up options
        kw["options"] = f"-c statement_timeout={int(timeout_s * 1000)}"
    with psycopg.connect(u, autocommit=True, **kw) as c:
        yield c


def pool_stats() -> dict[str, dict]:
    """{kind: {size, available, waiting}} of the open pools (health and admin pages)."""
    out = {}
    for (kind, _u), p in list(_pools.items()):
        st = p.get_stats()
        out[kind] = {"size": st.get("pool_size", 0), "available": st.get("pool_available", 0),
                     "waiting": st.get("requests_waiting", 0)}
    return out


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


def reader_session(**kw) -> psycopg.Connection:
    """A read-only connection for one request: borrowed from the reader pool when the API opened one (its close()
    gives it back, A-DEP-08), otherwise a new connection as reader_connect()."""
    u = reader_url()
    pool = _pools.get(("reader", u)) if u else None
    if pool is None:
        return reader_connect(**kw)
    conn = pool.getconn(timeout=POOL_TIMEOUT_S)
    conn._bharatlca_pool = pool               # close() below gives it back instead of closing it
    return conn


def give_back(conn: psycopg.Connection) -> None:
    """End a connection from reader_session(): back to its pool, or closed."""
    pool = getattr(conn, "_bharatlca_pool", None)
    if pool is not None:
        pool.putconn(conn)
    else:
        conn.close()


def reset_schema(conn: psycopg.Connection) -> None:
    """Drop everything and apply db/schema.sql. Development and tests only."""
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public; DROP SCHEMA IF EXISTS vault CASCADE;")
        cur.execute(SCHEMA.read_text())
    from db.migrate import apply
    apply(conn)                            # reader login, its grants, search index (db/migrations)
