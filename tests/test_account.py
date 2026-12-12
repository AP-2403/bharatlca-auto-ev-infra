"""Personal settings under /me (api/account.py, A-AUTH-10, A-AUTH-11, A-AUTH-14). Runs on $TEST_DATABASE_URL (the
`authdb` fixture in tests/conftest.py empties schema auth first)."""
import hashlib
from pathlib import Path

import pytest

pytestmark = pytest.mark.real_auth

GUEST = "Create an account to save settings."
TOKEN = "An API token cannot do this. Sign in to the app instead."
WRONG = "That is not your current password."
LAST_ADMIN_SELF = "You are the last admin. Make someone else admin first."

# every /me route, with a body that would pass validation
ROUTES = [("GET", "/me/profile", None), ("PATCH", "/me/profile", {"name": "Asha"}),
          ("POST", "/me/password", {"current": "longenough1", "new": "longenough2"}),
          ("GET", "/me/sessions", None), ("DELETE", "/me/sessions/000000000000", None),
          ("POST", "/me/sessions/revoke-others", None), ("GET", "/me/prefs", None),
          ("PUT", "/me/prefs", {"theme": "dark"}), ("GET", "/me/queries", None),
          ("POST", "/me/queries", {"name": "q", "sql": "SELECT 1"}), ("PUT", "/me/queries/999999", {"name": "x"}),
          ("DELETE", "/me/queries/999999", None), ("GET", "/me/tokens", None),
          ("POST", "/me/tokens", {"name": "laptop", "days": 7}), ("DELETE", "/me/tokens/999999", None),
          ("GET", "/me/export", None), ("DELETE", "/me", {"confirm": "nope"})]


def _as(authdb, who: str, acct: dict | None = None):
    cl = authdb.client()
    if who == "none":
        return cl
    if who == "guest":
        assert cl.post("/auth/guest").status_code == 200
        return cl
    if who.startswith("token-"):
        cl.headers["Authorization"] = f"Bearer {authdb.token(acct or authdb.account(who.split('-')[1]))}"
        return cl
    return authdb.sign_in(cl, acct or authdb.account(who))


def _req(cl, method, path, body=None):
    return cl.request(method, path, json=body) if body is not None else cl.request(method, path)


@pytest.mark.parametrize("who", ["none", "guest", "token-user", "token-editor", "token-admin"])
def test_guests_tokens_and_nobody_are_refused_everywhere(authdb, who):
    cl = _as(authdb, who)
    for method, path, body in ROUTES:
        r = _req(cl, method, path, body)
        if who == "none":
            assert r.status_code == 401, (method, path)
        else:
            assert r.status_code == 403, (method, path)
            assert r.json()["detail"] == (GUEST if who == "guest" else TOKEN), (method, path)


@pytest.mark.parametrize("who", ["user", "editor", "admin"])
def test_every_account_role_may_use_its_own_settings(authdb, who):
    if who == "admin":
        authdb.account("admin")                 # not the last admin, so DELETE /me is judged on its body
    cl = _as(authdb, who)
    for method, path, body in ROUTES:
        r = _req(cl, method, path, body)
        assert r.status_code not in (401, 403), (method, path, r.text)


# ---------------------------------------------------------------- profile
def test_profile_read_and_rename(authdb):
    acct = authdb.account("editor", name="Asha")
    cl = _as(authdb, "editor", acct)
    p = cl.get("/me/profile").json()
    assert p["id"] == acct["id"] and p["email"] == acct["email"] and p["name"] == "Asha"
    assert (p["role"], p["provider"], p["has_password"], p["can_write"], p["can_approve"]) == \
        ("editor", "password", True, True, False)
    assert p["created_at"] and p["last_login_at"]
    r = cl.patch("/me/profile", json={"name": "  Asha   Kumari "})
    assert r.status_code == 200 and r.json()["name"] == "Asha Kumari"
    assert cl.get("/auth/me").json()["user"]["name"] == "Asha Kumari"
    ev = authdb.events("user.updated")
    assert ev[-1]["detail"] == {"name": {"old": "Asha", "new": "Asha Kumari"}, "by": "self"}
    assert ev[-1]["actor_id"] == acct["id"]


@pytest.mark.parametrize("body", [{"name": ""}, {"name": "   "}, {"name": "x" * 81}, {"name": "a@b.org"},
                                  {"name": 5}, {}, {"name": "ok", "role": "admin"}, ["name"]])
def test_profile_refuses_bad_names_and_other_fields(authdb, body):
    cl = _as(authdb, "user")
    assert cl.patch("/me/profile", json=body).status_code == 422
    assert cl.get("/me/profile").json()["role"] == "user"


# ---------------------------------------------------------------- password
def test_change_password_signs_out_the_other_devices(authdb):
    acct = authdb.account("user")
    here, other = _as(authdb, "user", acct), _as(authdb, "user", acct)
    tok = authdb.token(acct)
    r = here.post("/me/password", json={"current": "wrong-password", "new": "a-new-password"})
    assert r.status_code == 403 and r.json()["detail"] == (WRONG) and r.json()["code"] == "wrong_password"
    r = here.post("/me/password", json={"current": authdb.PASSWORD, "new": "a-new-password"})
    assert r.status_code == 204, r.text
    assert here.get("/me/profile").status_code == 200                  # this device stays signed in
    assert other.get("/me/profile").status_code == 401                 # the other one is signed out
    assert authdb.client(headers={"Authorization": f"Bearer {tok}"}).get("/db/tables").status_code == 401  # revoked
    bad = authdb.client().post("/auth/login", json={"email": acct["email"], "password": authdb.PASSWORD})
    assert bad.status_code == 401
    ok = authdb.client().post("/auth/login", json={"email": acct["email"], "password": "a-new-password"})
    assert ok.status_code == 200
    ev = authdb.events("password.changed")
    assert ev[-1]["detail"] == {"first_password": False, "other_sessions_ended": 1, "tokens_revoked": 1}
    assert "a-new-password" not in repr(authdb.events()) and authdb.PASSWORD not in repr(authdb.events())
    with authdb.conn() as c:
        assert c.execute("SELECT password_changed_at IS NOT NULL FROM auth.app_user WHERE id = %s",
                         (acct["id"],)).fetchone()[0]


@pytest.mark.parametrize("body", [{"current": "longenough1", "new": "short"}, {"current": "longenough1"},
                                  {"current": "longenough1", "new": "longenough1"},
                                  {"current": "longenough1", "new": "x" * 300}, {"new": "fine-password", "x": 1}])
def test_change_password_refuses_bad_new_passwords(authdb, body):
    assert _as(authdb, "user").post("/me/password", json=body).status_code == 422


def test_change_password_follows_the_minimum_length_setting(authdb):
    from api import settings
    settings.set_many({"access.password_min": 20}, None)
    cl = _as(authdb, "user")
    r = cl.post("/me/password", json={"current": authdb.PASSWORD, "new": "only-fifteen-ch"})
    assert r.status_code == 422 and "20" in r.json()["detail"]


def test_a_google_account_sets_its_first_password_without_a_current_one(authdb):
    from api import auth
    with authdb.conn() as c:
        uid = c.execute("INSERT INTO auth.app_user (email, name, google_sub, role) VALUES "
                        "('g@example.org', 'G', 'sub-1', 'user') RETURNING id").fetchone()[0]
    cl = authdb.client()
    with authdb.conn() as c:                            # a session as Google sign-in would make
        token = "s-" + "x" * 40
        c.execute("INSERT INTO auth.app_session (token_hash, user_id, role, expires_at) "
                  "VALUES (%s, %s, 'user', now() + interval '1 hour')", (auth._digest(token), uid))
    cl.cookies.set(auth.COOKIE, token)
    p = cl.get("/me/profile").json()
    assert p["provider"] == "google" and p["has_password"] is False
    assert cl.post("/me/password", json={"new": "first-password-1"}).status_code == 204
    assert cl.get("/me/profile").json()["has_password"] is True
    assert authdb.client().post("/auth/login", json={"email": "g@example.org",
                                                     "password": "first-password-1"}).status_code == 200
    assert authdb.events("password.changed")[-1]["detail"]["first_password"] is True


def test_wrong_current_passwords_are_limited(authdb):
    cl = _as(authdb, "user")
    for _ in range(10):
        assert cl.post("/me/password", json={"current": "wrong-password", "new": "x-new-password"}).status_code == 403
    r = cl.post("/me/password", json={"current": authdb.PASSWORD, "new": "x-new-password"})
    assert r.status_code == 429 and r.json()["code"] == "too_many_tries" and r.headers["retry-after"] == "900"


# ---------------------------------------------------------------- sessions
def test_sessions_list_marks_this_device_and_can_end_others(authdb):
    acct = authdb.account("user")
    here = authdb.sign_in(authdb.client(headers={"User-Agent": "Here/1"}), acct)
    authdb.sign_in(authdb.client(headers={"User-Agent": "Phone/2"}), acct)
    authdb.sign_in(authdb.client(headers={"User-Agent": "Tablet/3"}), acct)
    _as(authdb, "user")                                  # someone else's session is never listed
    rows = here.get("/me/sessions").json()
    assert len(rows) == 3 and sum(r["current"] for r in rows) == 1
    assert {r["user_agent"] for r in rows} == {"Here/1", "Phone/2", "Tablet/3"}
    assert all(len(r["id"]) == 12 and r["ip"] == "testclient" and r["expires_at"] for r in rows)
    phone = next(r for r in rows if r["user_agent"] == "Phone/2")
    assert here.delete(f"/me/sessions/{phone['id']}").status_code == 204
    assert here.delete(f"/me/sessions/{phone['id']}").status_code == 404
    assert len(here.get("/me/sessions").json()) == 2
    assert here.post("/me/sessions/revoke-others").json() == {"revoked": 1}
    assert here.post("/me/sessions/revoke-others").json() == {"revoked": 0}
    left = here.get("/me/sessions").json()
    assert len(left) == 1 and left[0]["current"] is True
    ev = authdb.events("session.revoked")
    assert len(ev) == 2 and ev[0]["detail"]["session"] == phone["id"] and ev[1]["detail"]["count"] == 1


def test_a_session_of_another_account_cannot_be_ended(authdb):
    a = _as(authdb, "user")
    b = _as(authdb, "user")
    theirs = b.get("/me/sessions").json()[0]["id"]
    assert a.delete(f"/me/sessions/{theirs}").status_code == 404
    assert b.get("/me/profile").status_code == 200
    for bad in ("zz", "0" * 64, "nothexnothex"):
        assert a.delete(f"/me/sessions/{bad}").status_code == 404


# ---------------------------------------------------------------- preferences
def test_prefs_are_merged_checked_and_shown_on_auth_me(authdb):
    cl = _as(authdb, "user")
    assert cl.get("/me/prefs").json() == {}
    full = {"theme": "dark", "density": "compact", "page_size": 100, "number_format": "indian",
            "time_zone": "Asia/Kolkata", "start_page": "/db/query", "query_limit": 250}
    assert cl.put("/me/prefs", json=full).json() == full
    assert cl.put("/me/prefs", json={"theme": "light"}).json() == {**full, "theme": "light"}
    assert cl.put("/me/prefs", json={"density": None}).json() == {k: v for k, v in full.items()
                                                                  if k != "density"} | {"theme": "light"}
    assert cl.get("/auth/me").json()["user"]["prefs"]["theme"] == "light"


@pytest.mark.parametrize("body", [{"colour": "red"}, {"theme": "blue"}, {"page_size": 30}, {"page_size": "50"},
                                  {"query_limit": 5}, {"query_limit": 1001}, {"query_limit": True},
                                  {"start_page": "/admin"}, {"time_zone": "Europe/Paris"}, ["theme"]])
def test_prefs_refuse_unknown_keys_and_values(authdb, body):
    cl = _as(authdb, "user")
    assert cl.put("/me/prefs", json=body).status_code == 422
    assert cl.get("/me/prefs").json() == {}


# ---------------------------------------------------------------- saved queries
def test_saved_queries(authdb):
    cl = _as(authdb, "user")
    r = cl.post("/me/queries", json={"name": "  Steel  ", "sql": "SELECT * FROM process"})
    assert r.status_code == 201
    q = r.json()
    assert q["name"] == "Steel" and q["sql"] == "SELECT * FROM process" and q["created_at"]
    assert cl.post("/me/queries", json={"name": "Steel", "sql": "SELECT 2"}).status_code == 409
    b = cl.post("/me/queries", json={"name": "alumina", "sql": "SELECT 3"}).json()
    assert [x["name"] for x in cl.get("/me/queries").json()] == ["alumina", "Steel"]
    r = cl.put(f"/me/queries/{q['id']}", json={"sql": "SELECT 4"})
    assert r.status_code == 200 and r.json()["sql"] == "SELECT 4" and r.json()["name"] == "Steel"
    assert cl.put(f"/me/queries/{q['id']}", json={"name": "alumina"}).status_code == 409
    other = _as(authdb, "user")
    assert other.get("/me/queries").json() == []
    assert other.put(f"/me/queries/{q['id']}", json={"name": "mine"}).status_code == 404
    assert other.delete(f"/me/queries/{q['id']}").status_code == 404
    assert other.post("/me/queries", json={"name": "Steel", "sql": "SELECT 1"}).status_code == 201   # per account
    assert cl.delete(f"/me/queries/{b['id']}").status_code == 204
    assert cl.delete(f"/me/queries/{b['id']}").status_code == 404
    assert [x["name"] for x in cl.get("/me/queries").json()] == ["Steel"]


@pytest.mark.parametrize("body", [{"name": "", "sql": "SELECT 1"}, {"name": "x" * 81, "sql": "SELECT 1"},
                                  {"name": "a", "sql": "  "}, {"name": "a"}, {"name": "a", "sql": "x" * 20_001},
                                  {"name": "a", "sql": "SELECT 1", "shared": True}])
def test_saved_queries_refuse_bad_input(authdb, body):
    assert _as(authdb, "user").post("/me/queries", json=body).status_code == 422


def test_saved_queries_stop_at_200(authdb):
    acct = authdb.account("user")
    with authdb.conn() as c:
        c.execute("INSERT INTO auth.saved_query (user_id, name, sql) "
                  "SELECT %s, 'q' || i, 'SELECT ' || i FROM generate_series(1, 200) i", (acct["id"],))
    r = _as(authdb, "user", acct).post("/me/queries", json={"name": "one more", "sql": "SELECT 1"})
    assert r.status_code == 409 and "200" in r.json()["detail"]


# ---------------------------------------------------------------- API tokens
def test_tokens_are_shown_once_and_stored_as_a_hash(authdb):
    acct = authdb.account("editor")
    cl = _as(authdb, "editor", acct)
    r = cl.post("/me/tokens", json={"name": " build server ", "days": 30})
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    t = r.json()
    assert t["token"].startswith("blca_") and len(t["token"]) == 5 + 43
    assert t["prefix"] == t["token"][:8] and t["name"] == "build server" and t["expires_at"]
    listed = cl.get("/me/tokens").json()
    assert listed == [{"id": t["id"], "name": "build server", "prefix": t["prefix"], "created_at": listed[0]["created_at"],
                       "expires_at": t["expires_at"], "last_used_at": None, "revoked": False}]
    assert t["token"] not in cl.get("/me/tokens").text and t["token"] not in cl.get("/me/export").text
    with authdb.conn() as c:
        stored = c.execute("SELECT token_hash, expires_at - created_at FROM auth.api_token").fetchone()
        dump = repr(c.execute("SELECT * FROM auth.api_token").fetchall()) + repr(authdb.events())
    assert bytes(stored[0]) == hashlib.sha256(t["token"].encode()).digest() and stored[1].days == 30
    assert t["token"] not in dump and t["token"][8:] not in dump
    # it works as its account, capped at editor, and never on /me
    tc = authdb.client(headers={"Authorization": f"Bearer {t['token']}"})
    assert tc.get("/auth/me").json()["user"]["id"] == acct["id"]
    assert tc.get("/me/tokens").status_code == 403
    assert cl.get("/me/tokens").json()[0]["last_used_at"] is not None
    ev = authdb.events("token.created")
    assert ev[-1]["detail"] == {"id": t["id"], "name": "build server", "prefix": t["prefix"], "days": 30}
    # revoked: stops at once
    assert cl.delete(f"/me/tokens/{t['id']}").status_code == 204
    assert cl.delete(f"/me/tokens/{t['id']}").status_code == 204          # again: nothing more happens
    assert tc.get("/db/tables").status_code == 401
    assert cl.get("/me/tokens").json()[0]["revoked"] is True
    assert len(authdb.events("token.revoked")) == 1


@pytest.mark.parametrize("body", [{"name": "x", "days": 14}, {"name": "x", "days": "30"}, {"name": "x", "days": True},
                                  {"name": "", "days": 30}, {"name": "x" * 81, "days": 30}, {"days": 30},
                                  {"name": "x", "days": 30, "role": "admin"}])
def test_tokens_refuse_bad_input(authdb, body):
    assert _as(authdb, "user").post("/me/tokens", json=body).status_code == 422


def test_at_most_20_active_tokens_and_only_your_own(authdb):
    acct = authdb.account("user")
    for _ in range(19):
        authdb.token(acct)
    authdb.token(acct, revoked=True)                          # not active: does not count
    authdb.token(acct, days=-1)                               # expired: does not count
    cl = _as(authdb, "user", acct)
    assert cl.post("/me/tokens", json={"name": "20th", "days": 7}).status_code == 201
    r = cl.post("/me/tokens", json={"name": "21st", "days": 7})
    assert r.status_code == 409 and "20" in r.json()["detail"]
    mine = cl.get("/me/tokens").json()[0]["id"]
    assert _as(authdb, "user").delete(f"/me/tokens/{mine}").status_code == 404


def test_a_user_token_reads_but_cannot_add_data(authdb):
    cl = _as(authdb, "user")
    tok = cl.post("/me/tokens", json={"name": "script", "days": 7}).json()["token"]
    tc = authdb.client(headers={"Authorization": f"Bearer {tok}"})
    assert tc.get("/db/tables").status_code == 200
    assert tc.post("/contribute/json", json={"kind": "grid", "payload": {}}).status_code == 403


# ---------------------------------------------------------------- your data
def test_export_has_the_accounts_own_data_only(authdb):
    acct = authdb.account("editor", name="Asha")
    cl = _as(authdb, "editor", acct)
    cl.put("/me/prefs", json={"theme": "dark"})
    cl.post("/me/queries", json={"name": "mine", "sql": "SELECT 1"})
    cl.post("/me/tokens", json={"name": "t", "days": 7})
    mine = cl.post("/contribute/json", json={"kind": "grid", "payload": {}}).json()["id"]
    other = _as(authdb, "editor")
    theirs = other.post("/contribute/json", json={"kind": "grid", "payload": {}}).json()["id"]
    r = cl.get("/me/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    d = r.json()
    assert set(d) == {"exported_at", "profile", "prefs", "saved_queries", "api_tokens", "sessions", "submissions"}
    assert d["profile"]["id"] == acct["id"] and d["prefs"] == {"theme": "dark"}
    assert [q["name"] for q in d["saved_queries"]] == ["mine"] and len(d["api_tokens"]) == 1
    ids = [s["id"] for s in d["submissions"]]        # (account numbers restart in each test: earlier ones may match)
    assert mine in ids and theirs not in ids
    assert "token_hash" not in r.text and "scrypt$" not in r.text


# ---------------------------------------------------------------- deleting the account
def test_delete_account_needs_the_word_and_the_password(authdb):
    acct = authdb.account("user")
    cl = _as(authdb, "user", acct)
    cl.post("/me/queries", json={"name": "q", "sql": "SELECT 1"})
    authdb.token(acct)
    assert cl.request("DELETE", "/me", json={"password": authdb.PASSWORD}).status_code == 422
    assert cl.request("DELETE", "/me", json={"password": authdb.PASSWORD, "confirm": "delete"}).status_code == 422
    r = cl.request("DELETE", "/me", json={"password": "wrong-password", "confirm": "DELETE"})
    assert r.status_code == 403 and r.json()["detail"] == (WRONG) and r.json()["code"] == "wrong_password"
    r = cl.request("DELETE", "/me", json={"password": authdb.PASSWORD, "confirm": "DELETE"})
    assert r.status_code == 204
    assert cl.get("/me/profile").status_code == 401
    assert authdb.client().post("/auth/login", json={"email": acct["email"],
                                                     "password": authdb.PASSWORD}).status_code == 401
    with authdb.conn() as c:
        for t in ("app_user", "app_session", "api_token", "saved_query"):
            col = "id" if t == "app_user" else "user_id"
            assert c.execute(f"SELECT count(*) FROM auth.{t} WHERE {col} = %s", (acct["id"],)).fetchone()[0] == 0
    ev = authdb.events("user.deleted")
    assert ev[-1]["actor_id"] == acct["id"] and ev[-1]["detail"] == {"by": "self", "role": "user"}


def test_the_last_admin_cannot_delete_their_account(authdb):
    admin = authdb.account("admin")
    cl = _as(authdb, "admin", admin)
    authdb.account("admin", disabled=True)                     # a switched-off admin does not count
    r = cl.request("DELETE", "/me", json={"password": authdb.PASSWORD, "confirm": "DELETE"})
    assert r.status_code == 409 and r.json()["detail"] == (LAST_ADMIN_SELF)
    authdb.account("admin")
    assert cl.request("DELETE", "/me", json={"password": authdb.PASSWORD, "confirm": "DELETE"}).status_code == 204


# ---------------------------------------------------------------- personal settings and maintenance
def test_personal_settings_keep_working_in_read_only_maintenance(authdb):
    from api import settings
    cl = _as(authdb, "user")
    settings.set_many({"site.read_only": True}, None)
    assert cl.put("/me/prefs", json={"theme": "dark"}).status_code == 200
    assert cl.post("/me/queries", json={"name": "q", "sql": "SELECT 1"}).status_code == 201


# ---------------------------------------------------------------- the contract
def _spec():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml").read_text())


def contract_checker(spec):
    """check(response, path, method): the response matches what contracts/api/openapi.yaml declares for it."""
    jsonschema = pytest.importorskip("jsonschema")
    from referencing import Registry, Resource
    from referencing.jsonschema import DRAFT202012
    registry = Registry().with_resource("urn:contract", Resource(contents=spec, specification=DRAFT202012))

    def absolute(node):
        if isinstance(node, dict):
            return {k: ("urn:contract" + v if k == "$ref" and isinstance(v, str) and v.startswith("#") else absolute(v))
                    for k, v in node.items()}
        return [absolute(x) for x in node] if isinstance(node, list) else node

    def check(r, path: str, method: str):
        resp = spec["paths"][path][method]["responses"].get(str(r.status_code))
        assert resp is not None, (method, path, r.status_code, "not in the contract")
        if "$ref" in resp:
            resp = spec["components"]["responses"][resp["$ref"].rsplit("/", 1)[1]]
        content = resp.get("content") or {}
        if r.status_code == 204 or "application/json" not in content:
            return
        errors = list(jsonschema.Draft202012Validator(absolute(content["application/json"]["schema"]),
                                                      registry=registry).iter_errors(r.json()))
        assert not errors, (method, path, [f"{list(e.absolute_path)}: {e.message}" for e in errors[:5]])
    return check


def test_contract_lists_exactly_the_me_routes(authdb):
    from api import main
    spec, live = _spec(), main.app.openapi()["paths"]
    declared = {(p, m) for p, ops in spec["paths"].items() if p == "/me" or p.startswith("/me/") for m in ops}
    assert declared == {(p, m) for p, ops in live.items() if p == "/me" or p.startswith("/me/") for m in ops}


def test_me_answers_match_the_contract(authdb):
    check = contract_checker(_spec())
    acct = authdb.account("editor")
    cl = _as(authdb, "editor", acct)
    check(cl.get("/me/profile"), "/me/profile", "get")
    check(cl.patch("/me/profile", json={"name": "New"}), "/me/profile", "patch")
    check(cl.patch("/me/profile", json={"name": ""}), "/me/profile", "patch")
    check(cl.get("/me/sessions"), "/me/sessions", "get")
    check(cl.post("/me/sessions/revoke-others"), "/me/sessions/revoke-others", "post")
    check(cl.delete("/me/sessions/000000000000"), "/me/sessions/{sid}", "delete")
    check(cl.put("/me/prefs", json={"theme": "dark", "page_size": 50}), "/me/prefs", "put")
    check(cl.get("/me/prefs"), "/me/prefs", "get")
    check(cl.post("/me/queries", json={"name": "q", "sql": "SELECT 1"}), "/me/queries", "post")
    q = cl.get("/me/queries")
    check(q, "/me/queries", "get")
    check(cl.put(f"/me/queries/{q.json()[0]['id']}", json={"name": "r"}), "/me/queries/{query_id}", "put")
    check(cl.post("/me/tokens", json={"name": "t", "days": 7}), "/me/tokens", "post")
    check(cl.get("/me/tokens"), "/me/tokens", "get")
    check(cl.get("/me/export"), "/me/export", "get")
    check(cl.post("/me/password", json={"current": "nope-nope", "new": "longenough2"}), "/me/password", "post")
    check(cl.post("/me/password", json={"current": authdb.PASSWORD, "new": "longenough2"}), "/me/password", "post")
    check(cl.request("DELETE", "/me", json={"confirm": "no"}), "/me", "delete")
    check(_as(authdb, "guest").get("/me/profile"), "/me/profile", "get")
    check(authdb.client().get("/me/profile"), "/me/profile", "get")
