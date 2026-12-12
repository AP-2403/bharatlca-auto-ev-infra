"""Sign-in and who may write (api/auth.py). Runs against the local database, like the other API tests."""
import time
import uuid

import psycopg
import pytest

pytestmark = pytest.mark.real_auth


@pytest.fixture
def cl():
    from fastapi.testclient import TestClient

    from api import auth, main
    from db.connect import connect
    from db.migrate import apply
    try:
        with connect() as c:
            apply(c)
    except psycopg.OperationalError as e:
        pytest.skip(f"no database: {e}")
    auth.reset_limits()
    made: list[str] = []
    client = TestClient(main.app)
    client.made = made
    yield client
    with connect() as c, c.cursor() as cur:
        cur.execute("DELETE FROM auth.app_user WHERE lower(email) = ANY(%s)", ([m.lower() for m in made],))
    auth.reset_limits()


def _email(cl) -> str:
    e = f"t-{uuid.uuid4().hex[:10]}@example.org"
    cl.made.append(e)
    return e


def test_register_sign_in_me_and_sign_out(cl):
    e = _email(cl)
    r = cl.post("/auth/register", json={"email": e, "password": "longenough1", "name": "Asha"})
    assert r.status_code == 201
    assert r.json()["user"] == {"id": r.json()["user"]["id"], "email": e, "name": "Asha", "role": "user",
                                "provider": "password", "can_write": False}
    cookie = r.cookies.get("bharatlca_session")
    assert cookie and "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()
    assert cl.get("/auth/me").json()["user"]["email"] == e
    assert cl.post("/auth/logout").status_code == 204
    assert cl.get("/auth/me").json()["user"] is None
    r = cl.post("/auth/login", json={"email": e.upper(), "password": "longenough1"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "user"


def test_the_password_is_stored_as_a_hash_and_the_session_as_a_digest(cl):
    from db.connect import connect
    e = _email(cl)
    r = cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    token = r.cookies.get("bharatlca_session")
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT password_hash FROM auth.app_user WHERE email = %s", (e,))
        h = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM auth.app_session WHERE token_hash = %s", (token.encode(),))
        assert cur.fetchone()[0] == 0                       # the cookie value itself is not stored
    assert h.startswith("scrypt$") and "longenough1" not in h


@pytest.mark.parametrize("body, status", [
    ({"email": "not-an-email", "password": "longenough1"}, 422),
    ({"email": "a@example.org", "password": "short"}, 422),
    ({"email": "a@example.org"}, 422),
    ({"password": "longenough1"}, 422),
])
def test_register_refuses_bad_input(cl, body, status):
    assert cl.post("/auth/register", json=body).status_code == status


def test_one_account_per_email(cl):
    e = _email(cl)
    assert cl.post("/auth/register", json={"email": e, "password": "longenough1"}).status_code == 201
    assert cl.post("/auth/register", json={"email": e.upper(), "password": "longenough2"}).status_code == 409


def test_wrong_password_and_unknown_email_give_the_same_answer(cl):
    e = _email(cl)
    cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    cl.post("/auth/logout")
    a = cl.post("/auth/login", json={"email": e, "password": "wrong-password"})
    b = cl.post("/auth/login", json={"email": "nobody-" + e, "password": "wrong-password"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_repeated_failures_are_blocked(cl):
    e = _email(cl)
    cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    for _ in range(10):
        cl.post("/auth/login", json={"email": e, "password": "wrong-password"})
    r = cl.post("/auth/login", json={"email": e, "password": "longenough1"})
    assert r.status_code == 429


def test_failures_from_one_address_never_lock_the_owner_out(cl):
    """A visitor who knows an admin's email can only block their own address (A-AUTH-02)."""
    from fastapi.testclient import TestClient

    from api import main
    e = _email(cl)
    cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    attacker = TestClient(main.app, client=("203.0.113.7", 40000))
    for _ in range(12):
        attacker.post("/auth/login", json={"email": e, "password": "wrong-password"})
    assert attacker.post("/auth/login", json={"email": e, "password": "longenough1"}).status_code == 429
    owner = TestClient(main.app, client=("198.51.100.20", 40000))
    assert owner.post("/auth/login", json={"email": e, "password": "longenough1"}).status_code == 200


def test_guest_reads_but_cannot_write(cl):
    r = cl.post("/auth/guest")
    assert r.json()["user"]["role"] == "guest"
    assert cl.get("/db/tables").status_code == 200
    assert cl.post("/releases", json={}).status_code == 403
    assert cl.post("/provenance/signoff", json={"source_id": "x", "reviewer": "y"}).status_code == 403


def test_without_a_session_reading_works_and_writing_does_not(cl):
    assert cl.get("/db/tables").status_code == 200
    for path, body in [("/releases", {}), ("/provenance/signoff", {"source_id": "x", "reviewer": "y"}),
                       ("/review/1/decision", {"decision": "reject", "reviewer": "y"}),
                       ("/contribute/1/decision", {"decision": "reject", "reviewer": "y"}),
                       ("/vault/entries", {}), ("/vault/aggregates/contribute", {}), ("/review/contribute", {}),
                       ("/contribute/check", {"kind": "grid", "payload": {}}),
                       ("/contribute/json", {"kind": "grid", "payload": {}})]:
        assert cl.post(path, json=body).status_code == 401, path
    assert cl.post("/contribute", data={"kind": "process"}, files={"file": ("x.csv", b"a")}).status_code == 401
    assert cl.get("/contribute/1/payload").status_code == 401         # templates not yet approved stay with admins
    assert cl.get("/contribute/options").status_code == 200


def test_a_user_cannot_check_or_submit_a_template(cl):
    cl.post("/auth/register", json={"email": _email(cl), "password": "longenough1"})
    for path in ("/contribute/check", "/contribute/json"):
        assert cl.post(path, json={"kind": "grid", "payload": {}}).status_code == 403, path
    assert cl.get("/contribute/1/payload").status_code == 403


def test_a_user_cannot_write_and_an_admin_can(cl):
    from db.connect import connect
    e = _email(cl)
    cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    assert cl.post("/provenance/signoff", json={"source_id": "no-such-source", "reviewer": "y"}).status_code == 403
    with connect() as c, c.cursor() as cur:                 # promoted: applies to the open session at once
        cur.execute("UPDATE auth.app_user SET role = 'admin' WHERE email = %s", (e,))
    assert cl.get("/auth/me").json()["user"]["can_write"] is True
    assert cl.post("/provenance/signoff", json={"source_id": "no-such-source", "reviewer": "y"}).status_code == 404


def test_the_sign_up_form_never_makes_an_admin(cl):
    e = _email(cl)
    r = cl.post("/auth/register", json={"email": e, "password": "longenough1", "role": "admin"})
    assert r.json()["user"]["role"] == "user"


def test_a_forged_or_expired_session_is_nobody(cl):
    from db.connect import connect
    cl.cookies.set("bharatlca_session", "forged")
    assert cl.get("/auth/me").json()["user"] is None
    cl.cookies.clear()
    cl.post("/auth/guest")
    with connect() as c, c.cursor() as cur:
        cur.execute("UPDATE auth.app_session SET expires_at = now() - interval '1 second' WHERE user_id IS NULL "
                    "AND created_at > now() - interval '1 minute'")
    assert cl.get("/auth/me").json()["user"] is None


def test_admin_command_line(cl, monkeypatch, capsys):
    import io

    from api import auth
    e = _email(cl)
    monkeypatch.setattr("sys.stdin", io.StringIO("longenough1\n"))
    assert auth.main(["create-admin", "--email", e, "--name", "Root"]) == 0
    r = cl.post("/auth/login", json={"email": e, "password": "longenough1"})
    assert r.json()["user"]["role"] == "admin"
    assert auth.main(["set-role", "--email", e, "--role", "user"]) == 0
    assert cl.get("/auth/me").json()["user"]["role"] == "user"
    assert auth.main(["set-role", "--email", "nobody@example.org", "--role", "admin"]) == 1


def test_google_sign_in(cl, monkeypatch):
    from api import auth
    assert cl.post("/auth/google", json={"credential": "x"}).status_code == 503     # not set up
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    assert cl.get("/auth/config").json()["google_client_id"] == "cid.apps.googleusercontent.com"
    e = _email(cl)
    good = {"aud": "cid.apps.googleusercontent.com", "iss": "https://accounts.google.com", "sub": "g-" + e,
            "email": e, "email_verified": "true", "name": "Gita", "exp": str(int(time.time()) + 600)}
    for bad in ({"aud": "someone-else"}, {"iss": "evil.example"}, {"email_verified": "false"}, {"exp": "1"}):
        monkeypatch.setattr(auth, "verify_google", lambda _c, b=bad: {**good, **b})
        assert cl.post("/auth/google", json={"credential": "x"}).status_code == 401, bad
    monkeypatch.setattr(auth, "verify_google", lambda _c: good)
    r = cl.post("/auth/google", json={"credential": "x"})
    assert r.status_code == 200 and r.json()["user"]["provider"] == "google" and r.json()["user"]["role"] == "user"
    first = r.json()["user"]["id"]
    assert cl.post("/auth/google", json={"credential": "x"}).json()["user"]["id"] == first      # same account again


def test_google_signs_into_the_existing_account_with_that_email(cl, monkeypatch):
    from api import auth
    e = _email(cl)
    uid = cl.post("/auth/register", json={"email": e, "password": "longenough1"}).json()["user"]["id"]
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(auth, "verify_google", lambda _c: {"aud": "cid", "iss": "accounts.google.com", "sub": "s-" + e,
                                                            "email": e, "email_verified": True, "exp": time.time() + 60})
    assert cl.post("/auth/google", json={"credential": "x"}).json()["user"]["id"] == uid


def test_cors_allows_this_machine_with_credentials_and_not_other_sites(cl):
    ok = cl.options("/auth/me", headers={"Origin": "http://localhost:4173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:4173"
    assert ok.headers.get("access-control-allow-credentials") == "true"
    bad = cl.options("/auth/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert bad.headers.get("access-control-allow-origin") is None


def test_the_read_only_login_cannot_see_accounts(cl):
    r = cl.post("/db/query", json={"sql": "SELECT * FROM auth.app_user", "limit": 5})
    assert r.status_code >= 400 and "permission denied" in r.json()["detail"]
    assert all(t["name"] not in ("app_user", "app_session") for t in cl.get("/db/tables").json())
