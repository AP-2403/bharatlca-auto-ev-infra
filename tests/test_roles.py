"""Roles, switched-off accounts, API tokens, session records and sign-in events (api/auth.py, A-AUTH-08 to -11,
A-AUTH-13). Runs on $TEST_DATABASE_URL (the `authdb` fixture in tests/conftest.py empties schema auth first)."""
import time
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.real_auth

READ_ONLY = "The database is in read-only maintenance. Try again later."
DISABLED = "This account is switched off. Ask an admin."


def _as(authdb, who: str):
    """A client signed in as `who`: none, guest, user, editor, admin, or token-<role> (an API token)."""
    cl = authdb.client()
    if who == "none":
        return cl
    if who == "guest":
        assert cl.post("/auth/guest").status_code == 200
        return cl
    if who.startswith("token-"):
        tok = authdb.token(authdb.account(who.split("-")[1]))
        cl.headers["Authorization"] = f"Bearer {tok}"
        return cl
    return authdb.sign_in(cl, authdb.account(who))


WHO = ["none", "guest", "user", "editor", "admin", "token-user", "token-editor", "token-admin"]
READ = {"none": 401}
ADD = {"none": 401, "guest": 403, "user": 403, "token-user": 403}               # else passes to the route (422)
APPROVE = {"none": 401, "admin": 404}                                           # else 403


@pytest.mark.parametrize("who", WHO)
def test_permission_matrix(authdb, who):
    cl = _as(authdb, who)
    assert cl.get("/db/tables").status_code == READ.get(who, 200)
    assert cl.get("/db/info").status_code == READ.get(who, 200)
    # adding data: editor and admin (and a token of either); the route itself then refuses the bad body
    assert cl.post("/contribute/json", json={"kind": "nope", "payload": {}}).status_code == ADD.get(who, 422)
    assert cl.post("/contribute/check", json={"kind": "nope", "payload": {}}).status_code == ADD.get(who, 422)
    assert cl.post("/vault/entries", json={}).status_code == ADD.get(who, 422)
    # the vault's averages: editors and admins only (A-N8-05)
    assert cl.get("/vault/aggregates").status_code == ADD.get(who, 200)
    # approving, publishing, signing off: admins signed in to the app only, never a token
    assert cl.post("/contribute/999999/decision", json={"decision": "reject"}).status_code == APPROVE.get(who, 403)
    assert cl.post("/provenance/signoff", json={"source_id": "no-such-source"}).status_code == APPROVE.get(who, 403)
    assert cl.get("/contribute/999999/payload").status_code == APPROVE.get(who, 403)
    assert cl.post("/review/999999/decision", json={}).status_code in ((401,) if who == "none" else
                                                                        (422, 404) if who == "admin" else (403,))
    # the N3 review queue, its runs, replays and ready list hold values still waiting for review: admins only
    for path in REVIEW_READS:
        assert cl.get(path).status_code in REVIEW_READ.get(who, (403,)), (path, who)


REVIEW_READS = ["/review/queue?status=pending", "/review/runs", "/review/runs/no-such-run/replay", "/review/ready"]
REVIEW_READ = {"none": (401,), "admin": (200, 404)}          # 404: the replay of a run that does not exist


@pytest.mark.parametrize("who, role, can_write, can_approve", [
    ("guest", "guest", False, False), ("user", "user", False, False), ("editor", "editor", True, False),
    ("admin", "admin", True, True), ("token-admin", "editor", True, False), ("token-user", "user", False, False)])
def test_me_says_what_the_account_may_do(authdb, who, role, can_write, can_approve):
    u = _as(authdb, who).get("/auth/me").json()["user"]
    assert (u["role"], u["can_write"], u["can_approve"]) == (role, can_write, can_approve)
    assert u["prefs"] == {}


def test_at_least_and_cap():
    from api import auth
    assert auth.at_least("admin", "editor") and auth.at_least("editor", "editor")
    assert not auth.at_least("user", "editor") and not auth.at_least("guest", "user")
    assert not auth.at_least("root", "guest") and not auth.at_least("admin", "owner")
    assert auth.cap("admin", "editor") == "editor" and auth.cap("user", "editor") == "user"


def test_an_editor_sees_its_own_pending_submissions_only(authdb):
    asha, ravi = authdb.account("editor", name="Asha"), authdb.account("editor", name="Ravi")
    a, r = authdb.sign_in(authdb.client(), asha), authdb.sign_in(authdb.client(), ravi)
    s = a.post("/contribute/json", json={"kind": "grid", "payload": {}})
    assert s.status_code == 201, s.text
    sid = s.json()["id"]
    assert s.json()["submitter"] == f"Asha (#{asha['id']})" and s.json()["status"] not in ("approved", "released")
    assert sid in [x["id"] for x in a.get("/contribute").json()]
    assert a.get(f"/contribute/{sid}").status_code == 200
    assert sid not in [x["id"] for x in r.get("/contribute").json()]
    assert r.get(f"/contribute/{sid}").status_code == 404
    user = _as(authdb, "user")
    assert user.get(f"/contribute/{sid}").status_code == 404 and sid not in [x["id"] for x in user.get("/contribute").json()]
    admin = _as(authdb, "admin")
    assert admin.get(f"/contribute/{sid}").status_code == 200
    assert a.get("/contribute", params={"status": s.json()["status"]}).json()[0]["id"] == sid
    # an editor cannot decide, even on someone else's submission
    assert r.post(f"/contribute/{sid}/decision", json={"decision": "reject"}).status_code == 403


def test_submitted_by_matches_the_account_number():
    from ingestion import contribute as ct
    assert ct.submitted_by("Asha (#12)", 12) and ct.submitted_by(" Asha (#12) ", 12)
    assert not ct.submitted_by("Asha (#120)", 12) and not ct.submitted_by("Asha (#12)", None)
    assert not ct.submitted_by("Asha", 12) and not ct.submitted_by(None, 12)


# ---------------------------------------------------------------- switched-off accounts
def test_a_switched_off_account_cannot_sign_in_and_its_sessions_and_tokens_stop(authdb):
    acct = authdb.account("editor")
    cl = authdb.sign_in(authdb.client(), acct)
    tok = authdb.token(acct)
    tcl = authdb.client(headers={"Authorization": f"Bearer {tok}"})
    assert cl.get("/db/tables").status_code == 200 and tcl.get("/db/tables").status_code == 200
    with authdb.conn() as c:
        c.execute("UPDATE auth.app_user SET disabled = true WHERE id = %s", (acct["id"],))
    assert cl.get("/db/tables").status_code == 401 and cl.get("/auth/me").json()["user"] is None
    assert tcl.get("/db/tables").status_code == 401
    r = authdb.client().post("/auth/login", json={"email": acct["email"], "password": authdb.PASSWORD})
    assert r.status_code == 403 and r.json()["detail"] == (DISABLED)
    # the wrong password still answers as for anyone: whether an account is switched off is not given away
    r = authdb.client().post("/auth/login", json={"email": acct["email"], "password": "wrong-password"})
    assert r.status_code == 401
    ev = authdb.events("sign_in.failed")
    assert ev[0]["detail"] == {"method": "password", "reason": "switched off"} and ev[0]["actor_id"] == acct["id"]


@pytest.mark.parametrize("given, expected", [("ravi@home", "ravi.k"), ("  ", "ravi.k"), (None, "ravi.k"),
                                             ("x" * 81, "ravi.k"), ("  Ravi   K ", "Ravi K")])
def test_a_new_account_never_gets_a_name_with_an_at_sign(authdb, monkeypatch, given, expected):
    """Names are public labels (A-AUTH-14, A-C-03): sign-up and Google take the profile's rule, else the email's
    local part; so an editor's submissions never read 'admin (#12)' or show an email."""
    from api import auth, settings
    settings.set_many({"access.default_role": "editor"}, {"id": 0, "name": "Tests"})
    r = authdb.client().post("/auth/register", json={"email": "ravi.k@example.org", "password": "secret-pass-1",
                                                     **({"name": given} if given is not None else {})})
    assert r.status_code == 201, r.text
    u = r.json()["user"]
    assert u["name"] == expected and u["role"] == "editor"
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(auth, "verify_google", lambda _c: {"aud": "cid", "iss": "accounts.google.com", "sub": "s-9",
                                                            "email": "ravi.g@example.org", "email_verified": True,
                                                            "name": given, "exp": time.time() + 60})
    r = authdb.client().post("/auth/google", json={"credential": "x"})
    assert r.status_code == 200 and r.json()["user"]["name"] == expected.replace("ravi.k", "ravi.g")


def test_a_name_with_an_at_sign_is_recorded_as_account_not_admin():
    from ingestion import contribute as ct
    assert ct.account_label("ravi@home", 12) == "account (#12)" and ct.account_label(None, 12) == "account (#12)"
    assert ct.account_label(" Ravi  K ", 12) == "Ravi K (#12)"


def test_a_switched_off_account_cannot_sign_in_with_google(authdb, monkeypatch):
    from api import auth
    acct = authdb.account("user", disabled=True)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(auth, "verify_google", lambda _c: {"aud": "cid", "iss": "accounts.google.com", "sub": "s-1",
                                                            "email": acct["email"], "email_verified": True,
                                                            "exp": time.time() + 60})
    r = authdb.client().post("/auth/google", json={"credential": "x"})
    assert r.status_code == 403 and r.json()["detail"] == (DISABLED)


# ---------------------------------------------------------------- API tokens (A-AUTH-10)
def test_api_tokens_authenticate_capped_at_editor(authdb):
    admin = authdb.account("admin")
    tok = authdb.token(admin)
    cl = authdb.client(headers={"Authorization": f"Bearer {tok}"})
    assert cl.get("/db/tables").status_code == 200
    assert cl.get("/auth/me").json()["user"]["role"] == "editor"
    assert cl.post("/contribute/json", json={"kind": "nope", "payload": {}}).status_code == 422     # may add
    r = cl.post("/contribute/999999/decision", json={"decision": "reject"})
    assert r.status_code == 403 and "token" in r.json()["detail"]                                  # never approves


def test_expired_revoked_and_unknown_tokens_are_nobody(authdb):
    acct = authdb.account("editor")
    for tok in (authdb.token(acct, days=-1), authdb.token(acct, revoked=True), "blca_" + "x" * 43):
        r = authdb.client(headers={"Authorization": f"Bearer {tok}"}).get("/db/tables")
        assert r.status_code == 401, tok[:8]
    with authdb.conn() as c:
        c.execute("DELETE FROM auth.app_user WHERE id = %s", (acct["id"],))
        assert c.execute("SELECT count(*) FROM auth.api_token").fetchone()[0] == 0        # cascade


def test_token_last_used_is_recorded_at_most_once_a_minute(authdb):
    acct = authdb.account("user")
    tok = authdb.token(acct)
    cl = authdb.client(headers={"Authorization": f"Bearer {tok}"})

    def used():
        with authdb.conn() as c:
            return c.execute("SELECT last_used_at FROM auth.api_token").fetchone()[0]
    assert used() is None
    cl.get("/auth/me")
    first = used()
    assert first is not None
    cl.get("/auth/me")
    assert used() == first                                   # not again within the minute
    with authdb.conn() as c:
        c.execute("UPDATE auth.api_token SET last_used_at = now() - interval '2 minutes'")
    cl.get("/auth/me")
    assert used() > first - timedelta(minutes=3) and used() >= datetime.now(UTC) - timedelta(seconds=30)


def test_personal_and_admin_routes_refuse_tokens_and_guests(authdb):
    """The dependencies the /me and /admin routes use (auth.Account, auth.Admin)."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import auth
    app = FastAPI(dependencies=[__import__("fastapi").Depends(auth.require_session)])

    @app.get("/me/x")
    def mine(who: auth.Account):
        return {"id": who["id"]}

    @app.get("/admin/x")
    def admin(who: auth.Admin):
        return {"id": who["id"]}

    @app.post("/me/w")
    def write(who: auth.Writable):
        return {"id": who["id"]}

    admin_acct = authdb.account("admin")
    tok = authdb.token(admin_acct)
    t = TestClient(app, headers={"Authorization": f"Bearer {tok}"})
    r = t.get("/me/x")
    assert r.status_code == 403 and r.json()["detail"] == "An API token cannot do this. Sign in to the app instead."
    assert t.get("/admin/x").status_code == 403
    g = TestClient(app)
    g.cookies.set("bharatlca_session", authdb.client().post("/auth/guest").cookies["bharatlca_session"])
    r = g.get("/me/x")
    assert r.status_code == 403 and r.json()["detail"] == "Create an account to save settings."
    s = TestClient(app)
    s.cookies = authdb.sign_in(authdb.client(), admin_acct).cookies
    assert s.get("/me/x").json() == {"id": admin_acct["id"]} and s.get("/admin/x").status_code == 200
    u = TestClient(app)
    u.cookies = authdb.sign_in(authdb.client(), authdb.account("user")).cookies
    assert u.post("/me/w").status_code == 200


# ---------------------------------------------------------------- read-only maintenance (A-AUTH-13)
def test_read_only_maintenance_blocks_editors_but_not_admins(authdb):
    from api import settings
    editor, admin, user = _as(authdb, "editor"), _as(authdb, "admin"), _as(authdb, "user")
    settings.set_many({"site.read_only": True}, None)
    r = editor.post("/contribute/json", json={"kind": "nope", "payload": {}})
    assert r.status_code == 503 and r.json()["detail"] == (READ_ONLY)
    assert editor.post("/vault/entries", json={}).status_code == 503
    assert admin.post("/contribute/json", json={"kind": "nope", "payload": {}}).status_code == 422
    assert admin.post("/contribute/999999/decision", json={"decision": "reject"}).status_code == 404
    assert user.post("/contribute/json", json={"kind": "nope", "payload": {}}).status_code == 403
    assert editor.get("/db/tables").status_code == 200                       # reading goes on
    assert editor.get("/auth/config").json()["read_only"] is True
    settings.set_many({"site.read_only": False}, None)
    assert editor.post("/contribute/json", json={"kind": "nope", "payload": {}}).status_code == 422


# ---------------------------------------------------------------- sessions and events (A-AUTH-03, A-AUTH-11)
def test_a_session_records_its_device_and_last_use(authdb):
    acct = authdb.account("user")
    cl = authdb.client(headers={"User-Agent": "TestBrowser/1.0"})
    authdb.sign_in(cl, acct)
    with authdb.conn() as c:
        ua, ip, seen = c.execute("SELECT user_agent, ip, last_seen_at FROM auth.app_session").fetchone()
        assert ua == "TestBrowser/1.0" and ip == "testclient" and seen is not None
        c.execute("UPDATE auth.app_session SET last_seen_at = now() - interval '30 seconds'")
        half = c.execute("SELECT last_seen_at FROM auth.app_session").fetchone()[0]
    cl.get("/auth/me")
    with authdb.conn() as c:
        assert c.execute("SELECT last_seen_at FROM auth.app_session").fetchone()[0] == half       # within the minute
        c.execute("UPDATE auth.app_session SET last_seen_at = now() - interval '5 minutes'")
    cl.get("/auth/me")
    with authdb.conn() as c:
        assert c.execute("SELECT now() - last_seen_at < interval '10 seconds' FROM auth.app_session").fetchone()[0]


def test_sign_in_events_are_recorded_without_secrets(authdb):
    cl = authdb.client()
    r = cl.post("/auth/register", json={"email": "meera.k@example.org", "password": "secret-pass-1", "name": "Meera"})
    assert r.status_code == 201
    uid = r.json()["user"]["id"]
    cl.post("/auth/logout")
    assert cl.post("/auth/login", json={"email": "meera.k@example.org", "password": "wrong-pass-22"}).status_code == 401
    assert cl.post("/auth/login", json={"email": "nobody@elsewhere.org", "password": "wrong-pass-33"}).status_code == 401
    assert cl.post("/auth/login", json={"email": "meera.k@example.org", "password": "secret-pass-1"}).status_code == 200
    cl.post("/auth/logout")
    ev = authdb.events()
    assert [e["action"] for e in ev] == ["account.registered", "sign_out", "sign_in.failed", "sign_in.failed",
                                         "sign_in.ok", "sign_out"]
    assert ev[0]["actor_id"] == uid and ev[0]["actor_label"] == f"Meera (#{uid})"
    assert ev[0]["detail"] == {"provider": "password", "role": "user"}
    assert ev[2]["actor_label"] == "m***@example.org" and ev[2]["actor_id"] is None
    assert ev[3]["actor_label"] == "n***@elsewhere.org"
    assert all(e["ip"] == "testclient" for e in ev)
    text = repr(ev)
    for secret in ("secret-pass-1", "wrong-pass-22", "wrong-pass-33", "meera.k@", "nobody@"):
        assert secret not in text


def test_log_event_drops_secret_keys(authdb):
    from api import auth
    with authdb.conn() as c:
        auth.log_event(c, {"id": 7, "name": "  Asha  K "}, "token.created", "t",
                       {"name": "laptop", "token": "blca_x", "password": "p", "temp_password": "q"}, "1.2.3.4")
        auth.log_event(c.cursor(), "command line", "maintenance", None, None)
    ev = authdb.events()
    assert ev[0] == {"actor_id": 7, "actor_label": "Asha K (#7)", "action": "token.created", "target": "t",
                     "detail": {"name": "laptop"}, "ip": "1.2.3.4"}
    assert ev[1]["actor_label"] == "command line" and ev[1]["detail"] is None
    assert auth.mask_email("x@y.org") == "x***@y.org" and auth.mask_email("bad") == "***"


def test_set_role_command_line_knows_editor(authdb, capsys):
    from api import auth
    acct = authdb.account("user")
    assert auth.main(["set-role", "--email", acct["email"], "--role", "editor"]) == 0
    assert _as_signed(authdb, acct).get("/auth/me").json()["user"]["role"] == "editor"
    ev = authdb.events("role.changed")
    assert ev[-1]["detail"] == {"old": "user", "new": "editor"} and ev[-1]["actor_label"] == "command line"
    with pytest.raises(SystemExit):
        auth.main(["set-role", "--email", acct["email"], "--role", "owner"])


def test_set_role_says_what_the_account_may_do_now(authdb, capsys):
    from api import auth
    acct = authdb.account("user")
    assert auth.main(["set-role", "--email", acct["email"], "--role", "editor"]) == 0
    assert capsys.readouterr().out == f"{acct['email']} now has Read & write access.\n"
    assert auth.main(["set-role", "--email", acct["email"], "--role", "editor"]) == 0
    assert capsys.readouterr().out == f"{acct['email']} already has Read & write access.\n"
    assert len(authdb.events("role.changed")) == 1                         # nothing changed the second time
    assert auth.main(["set-role", "--email", "nobody@example.org", "--role", "admin"]) == 1
    out = capsys.readouterr()
    assert out.out == "" and out.err == "There is no account with the email nobody@example.org.\n"


def test_create_admin_says_plainly_whether_the_account_existed(authdb, capsys, monkeypatch):
    import io

    from api import auth
    monkeypatch.setattr("sys.stdin", io.StringIO("brand-new-pass-1\n"))
    assert auth.main(["create-admin", "--email", "boss@example.org", "--name", "Boss"]) == 0
    assert capsys.readouterr().out == "Admin account created for boss@example.org. It has Full access (admin).\n"
    assert [e["detail"] for e in authdb.events("user.created")] == [{"role": "admin", "how": "create-admin"}]

    acct = authdb.account("user")
    monkeypatch.setattr("sys.stdin", io.StringIO("replaced-pass-22\n"))
    assert auth.main(["create-admin", "--email", acct["email"].upper()]) == 0
    assert capsys.readouterr().out == (f"An account with the email {acct['email']} already existed. Its password was "
                                       "replaced, and it now has Full access (admin).\n")
    assert len(authdb.events("user.created")) == 1                          # no second "created"
    assert authdb.events("password.reset")[-1]["detail"] == {"how": "create-admin"}
    assert authdb.events("role.changed")[-1]["detail"] == {"old": "user", "new": "admin"}
    r = authdb.client().post("/auth/login", json={"email": acct["email"], "password": "replaced-pass-22"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"

    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert auth.main(["create-admin", "--email", "x@example.org"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("The password needs at least") and err.rstrip().endswith(".")


def test_the_command_line_uses_the_apps_words_for_access():
    """api/auth.py ACCESS repeats web/src/auth/access.ts ROLES[*].access: the same words on screen and in a shell."""
    import re
    from pathlib import Path

    from api import auth
    ts = (Path(__file__).resolve().parents[1] / "web" / "src" / "auth" / "access.ts").read_text()
    for role, words in auth.ACCESS.items():
        block = re.search(rf"\b{role}: {{(.*?)}}", ts, re.DOTALL)
        assert block and f"access: '{words}'" in block.group(1), role


def _as_signed(authdb, acct):
    return authdb.sign_in(authdb.client(), acct)


# ---------------------------------------------------------------- the migration
def test_reader_cannot_see_or_signal_other_sessions(authdb):
    # 005_reader_functions.sql (A-DB-01): every visitor shares the reader login, and a login may signal its own
    # sessions, so these must stay closed; the migration lock (pg_advisory_xact_lock) stays open
    with authdb.conn() as c:
        for f in ("pg_terminate_backend(integer,bigint)", "pg_cancel_backend(integer)",
                  "pg_stat_get_backend_activity(integer)", "pg_stat_get_backend_idset()",
                  "pg_try_advisory_lock(bigint)", "pg_advisory_lock(integer,integer)"):
            assert not c.execute("SELECT has_function_privilege('bharatlca_reader', %s, 'EXECUTE')",
                                 (f,)).fetchone()[0], f
        assert c.execute("SELECT has_function_privilege('bharatlca_reader', 'pg_advisory_xact_lock(bigint)', "
                         "'EXECUTE')").fetchone()[0]
        assert c.execute("SELECT count(*) FROM auth.reader_open_functions").fetchone()[0] == 0
        member = c.execute("""SELECT count(*) FROM pg_auth_members m JOIN pg_roles u ON u.oid = m.member
                              WHERE u.rolname = 'bharatlca_reader'""").fetchone()[0]
        assert member == 0


def test_migration_003_is_repeatable_and_hidden_from_the_reader(authdb):
    import psycopg

    from db import connect as dbc
    from db.migrate import apply
    with authdb.conn() as c:
        assert apply(c) == apply(c) == ["001_explorer.sql", "002_auth.sql", "003_settings.sql", "004_upgrade.sql",
                                       "005_reader_functions.sql"]
        c.execute("INSERT INTO auth.app_user (email, name, role) VALUES ('e@example.org', 'E', 'editor')")
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO auth.app_user (email, name, role) VALUES ('o@example.org', 'O', 'owner')")
        cols = {r[0] for r in c.execute("""SELECT column_name FROM information_schema.columns
                                           WHERE table_schema = 'auth' AND table_name = 'app_user'""")}
        assert {"disabled", "prefs", "password_changed_at"} <= cols
    with dbc.reader_connect(authdb.url, autocommit=True) as r:
        for t in ("setting", "event", "api_token", "saved_query", "app_user", "app_session"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                r.execute(f"SELECT 1 FROM auth.{t}")
