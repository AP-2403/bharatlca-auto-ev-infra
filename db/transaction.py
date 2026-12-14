"""Join an externally owned psycopg transaction for mixed ORM and loader operations."""
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool


class _Borrowed:
    """DBAPI view: only the enclosing psycopg transaction may finish or close the connection."""

    def __init__(self, conn):
        self.conn = conn

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


_current = ContextVar("borrowed_connection")
_engine = create_engine("postgresql+psycopg://", creator=_current.get, poolclass=NullPool,
                        use_native_hstore=False, hide_parameters=True)


@contextmanager
def transaction_connection(conn):
    """Propagate any error to psycopg so the outer block or its nested savepoint rolls back."""
    token = _current.set(_Borrowed(conn))
    try:
        with conn.transaction(), _engine.begin() as connection:
            yield connection
    finally:
        _current.reset(token)


@contextmanager
def joined_session(conn):
    with transaction_connection(conn) as connection, Session(connection) as session, session.begin():
        yield session
