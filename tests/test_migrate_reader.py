"""The read-only login's password (db/migrate.py): sent as a SCRAM verifier where the server takes one, and as the
plain password, hashed by the server, where it does not (Neon: "Neon only supports being given plaintext
passwords"). The Neon case is played by a cursor that swaps the verifier statement for the same refusal raised by
the server, so the savepoint and the retry run against a real PostgreSQL.

The reader role is shared by every database of the server, so these tests set the password it already has."""
import os

import pytest

psycopg = pytest.importorskip("psycopg")
from psycopg import sql

from db import connect as dbc
from db import migrate

REFUSAL = "DO $$BEGIN RAISE EXCEPTION 'Neon only supports being given plaintext passwords'; END$$"


@pytest.fixture()
def url():
    u = os.environ.get("TEST_DATABASE_URL")
    if not u:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        psycopg.connect(u, connect_timeout=5).close()
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    return u


def _password() -> str:
    return os.environ.get("BHARATLCA_READER_PASSWORD") or dbc.DEV_READER_PASSWORD     # what reader_url() uses


def _plaintext_only(sent: list):
    class Cursor(psycopg.Cursor):
        def execute(self, query, params=None, **kw):
            text = query.as_string(self) if isinstance(query, sql.Composable) else str(query)
            if "PASSWORD 'SCRAM-SHA-256$" in text:
                sent.append("verifier")
                query = REFUSAL
            elif " PASSWORD " in text:
                sent.append("plaintext")
            return super().execute(query, params, **kw)
    return Cursor


def _stored(conn) -> str:
    return conn.execute("SELECT rolpassword FROM pg_authid WHERE rolname = %s", (dbc.READER_ROLE,)).fetchone()[0]


def _reader_signs_in(url: str, pw: str) -> str:
    with psycopg.connect(dbc.reader_url(url), password=pw, connect_timeout=10) as r:
        return r.execute("SELECT current_user").fetchone()[0]


def test_stock_postgres_gets_the_verifier(url):
    with psycopg.connect(url, autocommit=True) as c, c.cursor() as cur:
        migrate.ensure_reader(c, _password())
        assert migrate.set_reader_password(c, cur, _password()) == "verifier"
        assert _stored(c).startswith("SCRAM-SHA-256$")
    assert _reader_signs_in(url, _password()) == dbc.READER_ROLE


@pytest.mark.parametrize("autocommit", [True, False])
def test_a_server_that_refuses_verifiers_gets_the_plain_password(url, autocommit, capsys):
    """Neon (docs/deploy.md step 2): the migration must finish, inside a caller's transaction as well."""
    sent: list = []
    with psycopg.connect(url, autocommit=autocommit) as c:
        c.cursor_factory = _plaintext_only(sent)
        with c.transaction():
            names = migrate.apply(c, _password())                    # the whole migration, as neon_load runs it
        assert names and sent == ["verifier", "plaintext"]
        c.cursor_factory = psycopg.Cursor
        assert _stored(c).startswith("SCRAM-SHA-256$")              # hashed by the server, not stored as sent
        conf = c.execute("SELECT rolconnlimit, rolconfig FROM pg_roles WHERE rolname = %s",
                         (dbc.READER_ROLE,)).fetchone()
        assert conf[0] == migrate.READER_CONNECTION_LIMIT and "default_transaction_read_only=on" in conf[1]
    assert _reader_signs_in(url, _password()) == dbc.READER_ROLE
    with pytest.raises(psycopg.OperationalError):
        _reader_signs_in(url, _password() + "-wrong")
    out = capsys.readouterr()
    assert _password() not in out.out + out.err                     # never printed


def test_other_refusals_are_not_retried(url):
    """Lacking the right to change the role is not about the password's form: it is raised, not retried."""
    sent: list = []

    class NoRights(psycopg.Cursor):
        def execute(self, query, params=None, **kw):
            text = query.as_string(self) if isinstance(query, sql.Composable) else str(query)
            if " PASSWORD " in text:
                sent.append(text.split(" PASSWORD ")[1][:15])
                query = "DO $$BEGIN RAISE EXCEPTION USING ERRCODE = 'insufficient_privilege'; END$$"
            return super().execute(query, params, **kw)

    with psycopg.connect(url, autocommit=True) as c, NoRights(c) as cur, \
            pytest.raises(psycopg.errors.InsufficientPrivilege):
        migrate.set_reader_password(c, cur, _password())
    assert sent == ["'SCRAM-SHA-256$"]                              # the plain password was never sent


def test_a_role_changed_at_the_same_time_elsewhere_is_tried_again(url):
    """Roles belong to the whole server: a parallel migration of another database can make PostgreSQL refuse an
    ALTER ROLE with "tuple concurrently updated". That refusal is retried; any other is raised at once."""
    tries: list = []

    class Busy(psycopg.Cursor):
        def execute(self, query, params=None, **kw):
            text = query.as_string(self) if isinstance(query, sql.Composable) else str(query)
            if text.startswith("ALTER ROLE"):
                tries.append(text)
                if len(tries) < 3:
                    query = "DO $$BEGIN RAISE EXCEPTION 'tuple concurrently updated' USING ERRCODE = 'XX000'; END$$"
            return super().execute(query, params, **kw)

    with psycopg.connect(url, autocommit=True) as c, Busy(c) as cur:
        me = c.execute("SELECT current_user").fetchone()[0]
        stmt = sql.SQL("ALTER ROLE {} SET lock_timeout = '5s'").format(sql.Identifier(me))
        migrate._role_change(c, cur, stmt)
        assert len(tries) == 3
        tries.clear()
        with pytest.raises(psycopg.errors.InternalError_):
            migrate._role_change(c, cur, stmt, tries=2)
