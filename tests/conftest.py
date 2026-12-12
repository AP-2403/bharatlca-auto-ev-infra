"""Shared test setup.

Every route needs a session, routes that add data need an editor and routes that approve or administer need an
admin (api/auth.py, A-AUTH-07, A-AUTH-08). Tests of those routes are about what the route does, not about signing
in, so they run as an admin; tests marked real_auth (tests/test_auth.py, tests/test_roles.py, the no-session part
of tests/test_showcase.py) switch this off to test the sign-in itself.

The editor and maintenance checks follow whatever a test puts in place of require_admin (tests/test_contribute.py
signs in as different admins, or as nobody, that way), so one override drives every write route.
"""
import pytest

ADMIN = {"id": 0, "email": "tests@example.org", "name": "Tests", "role": "admin", "provider": "password",
         "can_write": True, "can_approve": True, "prefs": {}}


@pytest.fixture(autouse=True)
def _as_admin(request):
    try:
        from api import auth, main, settings
    except ImportError:          # a test environment without the API's dependencies
        yield
        return
    settings.invalidate()        # site settings are read afresh in every test (a 30 s cache otherwise)
    if request.node.get_closest_marker("real_auth"):
        yield
        settings.invalidate()
        return
    overrides = main.app.dependency_overrides

    def as_admin_override():
        return (overrides.get(auth.require_admin) or (lambda: ADMIN))()

    overrides[auth.require_admin] = lambda: ADMIN
    overrides[auth.require_session] = lambda: ADMIN
    for dep in (auth.require_editor, auth.require_writable, auth.require_account):
        overrides[dep] = as_admin_override
    yield
    for dep in (auth.require_admin, auth.require_session, auth.require_editor, auth.require_writable,
                auth.require_account):
        overrides.pop(dep, None)
    settings.invalidate()


def pytest_configure(config):
    config.addinivalue_line("markers", "real_auth: do not sign the test in as an admin")


# ---------------------------------------------------------------- accounts on the test database (roles, settings)
class AuthDB:
    """Accounts, sign-ins and API tokens on $TEST_DATABASE_URL, which the API is pointed at for the test."""

    PASSWORD = "longenough1"

    def __init__(self, url: str):
        import itertools
        self.url = url
        self._n = itertools.count(1)

    def conn(self):
        import psycopg
        return psycopg.connect(self.url, autocommit=True)

    def client(self, **kw):
        from fastapi.testclient import TestClient

        from api import main
        return TestClient(main.app, **kw)

    def account(self, role: str = "user", disabled: bool = False, name: str | None = None) -> dict:
        from api import auth
        n = next(self._n)
        email, name = f"acct{n}-{role}@example.org", name or f"{role.title()} {n}"
        with self.conn() as c:
            uid = c.execute("INSERT INTO auth.app_user (email, name, password_hash, role, disabled) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                            (email, name, auth.hash_password(self.PASSWORD), role, disabled)).fetchone()[0]
        return {"id": uid, "email": email, "name": name, "role": role}

    def sign_in(self, client, acct: dict):
        r = client.post("/auth/login", json={"email": acct["email"], "password": self.PASSWORD})
        assert r.status_code == 200, r.text
        return client

    def token(self, acct: dict, days: float = 30, revoked: bool = False) -> str:
        import hashlib
        import secrets
        tok = "blca_" + secrets.token_urlsafe(32)
        with self.conn() as c:
            c.execute("INSERT INTO auth.api_token (user_id, name, token_hash, prefix, expires_at, revoked_at) "
                      "VALUES (%s, 'test', %s, %s, now() + make_interval(secs => %s), "
                      "CASE WHEN %s THEN now() END)",
                      (acct["id"], hashlib.sha256(tok.encode()).digest(), tok[:8], days * 86400, revoked))
        return tok

    def events(self, action: str | None = None) -> list[dict]:
        with self.conn() as c:
            cur = c.execute("SELECT actor_id, actor_label, action, target, detail, ip FROM auth.event "
                            "WHERE %s::text IS NULL OR action = %s ORDER BY id", (action, action))
            names = [d.name for d in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]


@pytest.fixture(scope="session")
def _auth_schema():
    """The test database with the schema and migrations in place (made once per run when it lacks them)."""
    import os

    import psycopg
    url = os.environ.get("TEST_DATABASE_URL")          # never the dev database: the fixture empties schema auth
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    try:
        c = psycopg.connect(url, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("test database not reachable")
    from db import connect as dbc
    from db.migrate import apply
    with c:
        if c.execute("SELECT to_regclass('public.source') IS NULL").fetchone()[0]:
            dbc.reset_schema(c)
        else:
            apply(c)
    return url


@pytest.fixture
def authdb(_auth_schema, monkeypatch):
    """The API on the test database, with schema auth emptied: no accounts, sessions, tokens, settings or events."""
    from api import auth, settings
    monkeypatch.setenv("DATABASE_URL", _auth_schema)
    monkeypatch.delenv("DATABASE_READER_URL", raising=False)
    db = AuthDB(_auth_schema)
    with db.conn() as c:
        c.execute("TRUNCATE auth.app_user, auth.app_session, auth.setting, auth.event, auth.api_token, "
                  "auth.saved_query RESTART IDENTITY CASCADE")
    settings.invalidate()
    auth.reset_limits()
    yield db
    settings.invalidate()
    auth.reset_limits()
