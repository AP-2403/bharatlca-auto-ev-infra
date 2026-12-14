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
    with connect() as c:
        first_event = c.execute("SELECT coalesce(max(id), 0) FROM auth.event").fetchone()[0]
    made: list[str] = []
    client = TestClient(main.app)
    client.made = made
    yield client
    with connect() as c, c.cursor() as cur:          # the dev database: leave no test accounts or their events
        emails = [m.lower() for m in made]
        cur.execute("""DELETE FROM auth.event WHERE id > %s AND (
                           actor_id IN (SELECT id FROM auth.app_user WHERE lower(email) = ANY(%s))
                           OR actor_label = ANY(%s) OR actor_label = 'command line')""",
                    (first_event, emails, [auth.mask_email(m) for m in emails] + ["n***@example.org"]))
        cur.execute("DELETE FROM auth.app_user WHERE lower(email) = ANY(%s)", (emails,))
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
                                "provider": "password", "can_write": False, "can_approve": False, "prefs": {}}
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


def test_sign_up_with_taken_emails_counts_as_failed_sign_ins(cl):
    # A-AUTH-02: the sign-up form cannot be used to test a long list of emails
    from api import auth
    e = _email(cl)
    assert cl.post("/auth/register", json={"email": e, "password": "longenough1"}).status_code == 201
    try:
        codes = [cl.post("/auth/register", json={"email": e, "password": "longenough1"}).status_code
                 for _ in range(auth.FAIL_MAX + 1)]
        assert codes[: auth.FAIL_MAX] == [409] * auth.FAIL_MAX and codes[-1] == 429
    finally:
        auth.reset_limits()


def test_wrong_password_and_unknown_email_give_the_same_answer(cl):
    e = _email(cl)
    cl.post("/auth/register", json={"email": e, "password": "longenough1"})
    cl.post("/auth/logout")
    a = cl.post("/auth/login", json={"email": e, "password": "wrong-password"})
    b = cl.post("/auth/login", json={"email": "nobody-" + e, "password": "wrong-password"})
    same = lambda r: {k: v for k, v in r.json().items() if k != "request_id"}   # ids differ per request
    assert a.status_code == b.status_code == 401 and same(a) == same(b)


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
    for path in ("/review/queue?status=pending", "/review/runs", "/review/runs/x/replay", "/review/ready"):
        assert cl.get(path).status_code == 403, path            # values waiting for review: admins only


def test_without_a_session_nothing_is_written(cl):
    for path, body in [("/releases", {}), ("/provenance/signoff", {"source_id": "x", "reviewer": "y"}),
                       ("/review/1/decision", {"decision": "reject", "reviewer": "y"}),
                       ("/contribute/1/decision", {"decision": "reject", "reviewer": "y"}),
                       ("/vault/entries", {}), ("/vault/aggregates/contribute", {}), ("/review/contribute", {}),
                       ("/contribute/check", {"kind": "grid", "payload": {}}),
                       ("/contribute/json", {"kind": "grid", "payload": {}})]:
        assert cl.post(path, json=body).status_code == 401, path
    assert cl.post("/contribute", data={"kind": "process"}, files={"file": ("x.csv", b"a")}).status_code == 401
    assert cl.get("/contribute/1/payload").status_code == 401         # templates not yet approved stay with admins


# ---------------------------------------------------------------- reading needs a session (A-AUTH-07)
NO_SESSION = "Sign in to see the data. A guest sign-in is enough to read."
READS = [("get", "/db/tables", None), ("get", "/db/tables/process/rows", None), ("get", "/db/info", None),
         ("post", "/db/query", {"sql": "SELECT 1"}), ("get", "/db/search?q=steel", None),
         ("get", "/vehicles", None), ("get", "/vehicles/CS-A-BEV", None), ("get", "/materials", None), ("get", "/sources", None),
         ("get", "/states", None), ("get", "/provenance/processes", None), ("get", "/provenance/exchange/1", None),
         ("get", "/provenance/signoff", None), ("get", "/quality/summary", None), ("get", "/export/openlca", None),
         ("get", "/templates/process", None), ("get", "/files/methodology.md", None),
         ("get", "/contribute/options", None), ("get", "/contribute", None), ("get", "/releases", None),
         ("get", "/vault/aggregates", None), ("get", "/review/queue", None), ("post", "/assess", {})]


@pytest.mark.parametrize("method, path, body", READS)
def test_without_a_session_nothing_is_read(cl, method, path, body):
    r = getattr(cl, method)(path, **({"json": body} if body is not None else {}))
    assert r.status_code == 401, path
    assert r.json()["detail"] == (NO_SESSION)


@pytest.mark.parametrize("module", ["offline", "hosted"])
def test_without_a_session_the_mounted_api_reads_nothing(cl, module):
    """Under /api (the offline image and the hosted site) the same routes are closed and the same few are open."""
    import importlib

    from fastapi.testclient import TestClient
    c = TestClient(importlib.import_module(f"api.{module}").app)   # not entered: the hosted start-up hook stays off
    for path in ("/api/db/tables", "/api/sources", "/api/provenance/processes", "/api/files/methodology.md"):
        r = c.get(path)
        assert r.status_code == 401 and r.json()["detail"] == (NO_SESSION), path
    assert c.post("/api/db/query", json={"sql": "SELECT 1"}).status_code == 401
    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/api/auth/me").json() == {"user": None}
    assert c.post("/api/auth/guest").status_code == 200
    assert c.get("/api/db/tables").status_code == 200       # the guest cookie came back with the guest sign-in


def test_the_public_list_answers_without_a_session(cl):
    assert cl.get("/health").json() == {"status": "ok"}
    assert cl.get("/meta/release").status_code == 200
    assert set(cl.get("/showcase").json()) == {"tables", "sources", "preview", "trace"}
    assert set(cl.get("/site/banner").json()) == {"on", "text", "tone"}
    assert set(cl.get("/auth/config").json()) == {"google_client_id", "guest", "sign_up", "password_min", "read_only"}
    assert cl.get("/auth/me").json() == {"user": None}
    assert cl.post("/auth/guest").status_code == 200


def test_a_guest_session_reads_and_still_cannot_write(cl):
    cl.post("/auth/guest")
    for method, path, _body in READS:
        if method == "get" and path != "/export/openlca":   # the zip is slow to build; the rest answer quickly
            # the N3 queue: admins only; the supplier vault's averages: editors and admins (A-N8-05)
            expected = (403,) if path.startswith(("/review/", "/vault/")) else (200, 404)
            assert cl.get(path).status_code in expected, path          # 404: an id this database lacks
    assert cl.get("/db/tables").status_code == 200
    assert cl.post("/db/query", json={"sql": "SELECT 1 AS one"}).status_code == 200
    for path, body in [("/releases", {}), ("/provenance/signoff", {"source_id": "x"}), ("/vault/entries", {}),
                       ("/contribute/json", {"kind": "grid", "payload": {}})]:
        assert cl.post(path, json=body).status_code == 403, path


def test_an_expired_session_reads_nothing(cl):
    from db.connect import connect
    cl.post("/auth/guest")
    assert cl.get("/db/tables").status_code == 200
    token = cl.cookies.get("bharatlca_session")
    from api import auth
    with connect() as c, c.cursor() as cur:
        cur.execute("UPDATE auth.app_session SET expires_at = now() - interval '1 second' WHERE token_hash = %s",
                    (auth._digest(token),))
    r = cl.get("/db/tables")
    assert r.status_code == 401 and r.json()["detail"] == (NO_SESSION)


def test_a_bearer_token_is_a_session_too(cl):
    token = cl.post("/auth/guest").cookies.get("bharatlca_session")
    cl.cookies.clear()
    assert cl.get("/sources").status_code == 401
    assert cl.get("/sources", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_every_route_needs_a_session_unless_it_is_on_the_public_list():
    """A new route is closed unless someone adds it to the list on purpose (A-AUTH-07)."""
    from fastapi.routing import APIRoute

    from api import auth, main

    def calls(d):
        yield d.call
        for sub in d.dependencies:
            yield from calls(sub)

    try:                                                    # FastAPI >= 0.16x keeps included routers whole
        from fastapi.routing import iter_route_contexts
        routes = list(iter_route_contexts(main.app.routes))
    except ImportError:
        routes = main.app.routes
    public, closed = set(), 0
    for route in routes:
        original = getattr(route, "original_route", route)
        if not isinstance(original, APIRoute):              # FastAPI's own documentation pages
            assert route.path in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}, route.path
            continue
        guarded = auth.require_session in set(calls(route.dependant))
        for method in route.methods:
            # the check sees the route's own template (scope["route"]); it must decide as for the full path
            assert auth.is_public(method, original.path) == auth.is_public(method, route.path), route.path
            if auth.is_public(method, route.path):
                public.add((method, route.path))
            else:
                assert guarded, f"{method} {route.path} answers without a session"
                closed += 1
        assert guarded, route.path                          # also on public routes: the check knows them by name
    assert public == {("GET", "/health"), ("GET", "/health/ready"), ("GET", "/meta/release"), ("GET", "/showcase"),
                      ("GET", "/site/banner"),
                      ("GET", "/auth/config"),
                      ("GET", "/auth/me"), ("POST", "/auth/register"), ("POST", "/auth/login"),
                      ("POST", "/auth/google"), ("POST", "/auth/guest"), ("POST", "/auth/logout")}
    assert closed > 40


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
    assert auth.main(["set-role", "--email", e, "--role", "editor"]) == 0
    assert cl.get("/auth/me").json()["user"]["can_write"] is True
    assert cl.get("/auth/me").json()["user"]["can_approve"] is False
    assert auth.main(["set-role", "--email", e, "--role", "user"]) == 0
    assert cl.get("/auth/me").json()["user"]["role"] == "user"
    assert auth.main(["set-role", "--email", "nobody@example.org", "--role", "admin"]) == 1


def test_admin_command_line_prints_what_the_readme_shows(cl, monkeypatch, capsys):
    """README.md, section Sign-in and roles: the example lines and the note on a pooled address."""
    import io

    from api import auth
    e = _email(cl)
    monkeypatch.setattr("sys.stdin", io.StringIO("longenough1\n"))
    capsys.readouterr()
    assert auth.main(["create-admin", "--email", e]) == 0
    assert capsys.readouterr().out == f"Admin account created for {e}. It has Full access (admin).\n"
    assert auth.main(["set-role", "--email", e, "--role", "editor"]) == 0
    assert capsys.readouterr().out == f"{e} now has Read & write access.\n"
    assert auth.main(["set-role", "--email", e, "--role", "editor"]) == 0
    assert capsys.readouterr().out == f"{e} already has Read & write access.\n"
    monkeypatch.setenv("BHARATLCA_DB_POOLER", "on")              # as if DATABASE_URL were a pooled address
    assert auth.main(["set-role", "--email", "nobody@example.org", "--role", "admin"]) == 1
    err = capsys.readouterr().err
    assert "connection pooler" in err and "direct address" in err
    assert err.rstrip().endswith("There is no account with the email nobody@example.org.")
    monkeypatch.setenv("BHARATLCA_DB_POOLER", "off")
    auth.main(["set-role", "--email", "nobody@example.org", "--role", "admin"])
    assert "pooler" not in capsys.readouterr().err


def test_google_team_list_makes_admins(cl, monkeypatch):
    """A-AUTH-05: a Google sign-in on BHARATLCA_ADMIN_EMAILS is an admin; the sign-up form never is."""
    from api import auth
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    lead, mate, other = (f"{uuid.uuid4().hex[:8]}-{n}@example.org" for n in ("lead", "mate", "other"))
    monkeypatch.setenv("BHARATLCA_ADMIN_EMAILS", f" {lead.upper()} , {mate};not-an-email")

    def sign_in(email, name="A Person"):
        monkeypatch.setattr(auth, "verify_google", lambda _c: {
            "aud": "cid.apps.googleusercontent.com", "iss": "https://accounts.google.com", "sub": "g-" + email,
            "email": email, "email_verified": "true", "name": name, "exp": time.time() + 60})
        return cl.post("/auth/google", json={"credential": "x"})
    r = sign_in(lead, "Team Lead")
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin" and r.json()["user"]["name"] == "Team Lead"
    assert sign_in(other).json()["user"]["role"] == "user"                       # everyone else only reads
    # a password account with a listed email is not an admin until Google proves the email
    made = cl.post("/auth/register", json={"email": mate, "name": "Mate", "password": "a-long-password-1"})
    assert made.status_code == 201 and made.json()["user"]["role"] == "user"
    r = sign_in(mate)
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
    assert cl.get("/auth/me").json()["user"]["role"] == "admin"
    # off the list: the account keeps what it has; nobody new is raised
    monkeypatch.setenv("BHARATLCA_ADMIN_EMAILS", "")
    assert sign_in(lead).json()["user"]["role"] == "admin"
    assert sign_in(f"{uuid.uuid4().hex[:8]}@example.org").json()["user"]["role"] == "user"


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


def test_google_link_ends_the_password_someone_else_may_have_set(cl, monkeypatch):
    # sign-up never proves the email: whoever registered it first must not keep a way in once the owner comes
    # with Google (A-AUTH-04)
    from fastapi.testclient import TestClient

    from api import auth, main
    e = _email(cl)
    other = TestClient(main.app)
    uid = other.post("/auth/register", json={"email": e, "password": "longenough1"}).json()["user"]["id"]
    tok = other.post("/me/tokens", json={"name": "t", "days": 7})
    assert tok.status_code == 201
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    claims = {"aud": "cid", "iss": "accounts.google.com", "sub": "s-" + e, "email": e, "email_verified": True,
              "exp": time.time() + 60}
    monkeypatch.setattr(auth, "verify_google", lambda _c: claims)
    r = cl.post("/auth/google", json={"credential": "x"})
    assert r.status_code == 200 and r.json()["user"]["id"] == uid and r.json()["user"]["provider"] == "google"
    assert other.get("/auth/me").json()["user"] is None                       # the earlier session has ended
    assert TestClient(main.app).post("/auth/login", json={"email": e, "password": "longenough1"}).status_code == 401
    bearer = {"Authorization": "Bearer " + tok.json()["token"]}                # its API token no longer works
    assert TestClient(main.app).get("/auth/me", headers=bearer).json()["user"] is None
    # an account already tied to one Google identity is never switched to another
    monkeypatch.setattr(auth, "verify_google", lambda _c: {**claims, "sub": "someone-else"})
    assert cl.post("/auth/google", json={"credential": "x"}).status_code == 403


def test_a_google_only_account_costs_one_scrypt_like_an_unknown_email(cl, monkeypatch):
    from api import auth
    e = _email(cl)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(auth, "verify_google", lambda _c: {"aud": "cid", "iss": "accounts.google.com", "sub": "g-" + e,
                                                            "email": e, "email_verified": True, "exp": time.time() + 60})
    assert cl.post("/auth/google", json={"credential": "x"}).status_code == 200
    seen, real = [], auth.check_password
    monkeypatch.setattr(auth, "check_password", lambda p, stored: seen.append(stored) or real(p, stored))
    from fastapi.testclient import TestClient

    from api import main
    assert TestClient(main.app).post("/auth/login", json={"email": e, "password": "whatever-1"}).status_code == 401
    assert seen == [auth._DUMMY]


def test_cors_allows_this_machine_with_credentials_and_not_other_sites(cl):
    """The web dev server and preview ports of this machine only while BHARATLCA_DEV_CORS=on (docker-compose.yml);
    never another local port or another site. The switch itself is tested in tests/test_api_platform.py."""
    from api import main
    ok = cl.options("/auth/me", headers={"Origin": "http://localhost:4173", "Access-Control-Request-Method": "GET"})
    if main.CORS["allow_origin_regex"]:
        assert ok.headers.get("access-control-allow-origin") == "http://localhost:4173"
        assert ok.headers.get("access-control-allow-credentials") == "true"
    else:
        assert ok.headers.get("access-control-allow-origin") is None
    bad = cl.options("/auth/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert bad.headers.get("access-control-allow-origin") is None
    for other in ("http://localhost:3000", "http://127.0.0.1:8888", "http://localhost:51730"):
        r = cl.options("/auth/me", headers={"Origin": other, "Access-Control-Request-Method": "GET"})
        assert r.headers.get("access-control-allow-origin") is None, other


def test_the_read_only_login_cannot_see_accounts(cl):
    cl.post("/auth/guest")
    r = cl.post("/db/query", json={"sql": "SELECT * FROM auth.app_user", "limit": 5})
    assert r.status_code >= 400 and "permission denied" in r.json()["detail"].lower()
    assert all(t["name"] not in ("app_user", "app_session") for t in cl.get("/db/tables").json())
    for table in ("setting", "event", "api_token", "saved_query"):          # db/migrations/003_settings.sql
        r = cl.post("/db/query", json={"sql": f"SELECT * FROM auth.{table}", "limit": 5})
        assert r.status_code >= 400 and "permission denied" in r.json()["detail"].lower(), table
