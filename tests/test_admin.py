"""Administration under /admin (api/admin.py, A-AUTH-11, A-AUTH-12, A-AUTH-15). Runs on $TEST_DATABASE_URL (the
`authdb` fixture in tests/conftest.py empties schema auth first)."""
import csv
import io
from pathlib import Path

import pytest

from tests.test_account import _as, _req, contract_checker

pytestmark = pytest.mark.real_auth

TOKEN = "An API token cannot do this. Sign in to the app instead."
LAST_ADMIN = "This is the last admin. Make someone else admin first."

ROUTES = [("GET", "/admin/users", None), ("POST", "/admin/users", {"email": "new@example.org"}),
          ("PATCH", "/admin/users/999999", {"name": "x"}), ("POST", "/admin/users/999999/reset-password", None),
          ("DELETE", "/admin/users/999999", None), ("GET", "/admin/sessions", None),
          ("DELETE", "/admin/sessions/000000000000", None), ("GET", "/admin/settings", None),
          ("PUT", "/admin/settings", {"access.guest": True}), ("GET", "/admin/events", None),
          ("GET", "/admin/database", None), ("POST", "/admin/maintenance/clear-showcase", None),
          ("GET", "/admin/export/source.csv", None)]


@pytest.mark.parametrize("who", ["none", "guest", "user", "editor", "token-user", "token-editor", "token-admin"])
def test_only_admins_signed_in_to_the_app_get_in(authdb, who):
    cl = _as(authdb, who)
    for method, path, body in ROUTES:
        r = _req(cl, method, path, body)
        assert r.status_code == (401 if who == "none" else 403), (method, path, r.status_code)
        if who.startswith("token-"):
            assert r.json()["detail"] == (TOKEN)
    with authdb.conn() as c:
        assert c.execute("SELECT count(*) FROM auth.app_user WHERE email = 'new@example.org'").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM auth.setting").fetchone()[0] == 0


def test_an_admin_gets_in_everywhere(authdb):
    cl = _as(authdb, "admin")
    for method, path, body in ROUTES:
        assert _req(cl, method, path, body).status_code not in (401, 403), (method, path)


@pytest.fixture
def admin(authdb):
    acct = authdb.account("admin", name="Root")
    return acct, _as(authdb, "admin", acct)


# ---------------------------------------------------------------- users
def test_users_list_and_filters(authdb, admin):
    _, cl = admin
    asha = authdb.account("editor", name="Asha")
    authdb.account("user", name="Ravi", disabled=True)
    authdb.sign_in(authdb.client(), asha)
    rows = cl.get("/admin/users").json()
    assert [u["name"] for u in rows] == ["Root", "Asha", "Ravi"]
    a = rows[1]
    assert a == {"id": asha["id"], "email": asha["email"], "name": "Asha", "role": "editor", "provider": "password",
                 "disabled": False, "created_at": a["created_at"], "last_login_at": a["last_login_at"],
                 "sessions": 1}
    assert [u["name"] for u in cl.get("/admin/users", params={"q": "asH"}).json()] == ["Asha"]
    assert [u["name"] for u in cl.get("/admin/users", params={"q": asha["email"]}).json()] == ["Asha"]
    assert cl.get("/admin/users", params={"q": "%"}).json() == []
    assert [u["name"] for u in cl.get("/admin/users", params={"role": "admin"}).json()] == ["Root"]
    assert [u["name"] for u in cl.get("/admin/users", params={"status": "disabled"}).json()] == ["Ravi"]
    assert cl.get("/admin/users", params={"role": "owner"}).status_code == 422
    assert cl.get("/admin/users", params={"status": "gone"}).status_code == 422


def test_add_user_with_a_temporary_password_shown_once(authdb, admin):
    me, cl = admin
    r = cl.post("/admin/users", json={"email": "Meera@Example.org", "name": "Meera", "role": "editor"})
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    d = r.json()
    temp = d["temp_password"]
    assert len(temp) >= 16 and d["user"]["role"] == "editor" and d["user"]["email"] == "Meera@Example.org"
    assert temp not in cl.get("/admin/users").text
    with authdb.conn() as c:
        h = c.execute("SELECT password_hash FROM auth.app_user WHERE id = %s", (d["user"]["id"],)).fetchone()[0]
    assert h.startswith("scrypt$") and temp not in h and temp not in repr(authdb.events())
    s = authdb.client().post("/auth/login", json={"email": "meera@example.org", "password": temp})
    assert s.status_code == 200 and s.json()["user"]["role"] == "editor"
    ev = authdb.events("user.created")[-1]
    assert ev["actor_id"] == me["id"] and ev["detail"] == {"role": "editor", "temporary": True}
    assert ev["target"] == f"Meera (#{d['user']['id']})"


def test_add_user_with_a_password_and_the_temporary_length_follows_the_setting(authdb, admin):
    from api import settings
    _, cl = admin
    r = cl.post("/admin/users", json={"email": "k@example.org", "password": "given-password-1"})
    assert r.status_code == 201 and "temp_password" not in r.json() and r.json()["user"]["name"] == "k"
    assert r.json()["user"]["role"] == "user"
    settings.set_many({"access.password_min": 40}, None)
    t = cl.post("/admin/users", json={"email": "l@example.org"}).json()["temp_password"]
    assert len(t) == 40


@pytest.mark.parametrize("body, status", [
    ({"email": "bad"}, 422), ({"email": "x@example.org", "role": "owner"}, 422),
    ({"email": "x@example.org", "password": "short"}, 422), ({"email": "x@example.org", "name": "a@b"}, 422),
    ({"email": "x@example.org", "disabled": True}, 422), (["x@example.org"], 422)])
def test_add_user_refuses_bad_input(authdb, admin, body, status):
    assert admin[1].post("/admin/users", json=body).status_code == status


def test_add_user_refuses_an_email_in_use(authdb, admin):
    acct = authdb.account("user")
    r = admin[1].post("/admin/users", json={"email": acct["email"].upper()})
    assert r.status_code == 409


def test_change_role_name_and_switch_off_and_on(authdb, admin):
    me, cl = admin
    acct = authdb.account("user", name="Ravi")
    ucl = _as(authdb, "user", acct)
    tok = authdb.token(acct)
    r = cl.patch(f"/admin/users/{acct['id']}", json={"role": "editor", "name": "Ravi K"})
    assert r.status_code == 200 and r.json()["role"] == "editor" and r.json()["name"] == "Ravi K"
    assert ucl.get("/auth/me").json()["user"]["role"] == "editor"               # at once, same session
    r = cl.patch(f"/admin/users/{acct['id']}", json={"disabled": True})
    assert r.status_code == 200 and r.json()["disabled"] is True and r.json()["sessions"] == 0
    assert ucl.get("/db/tables").status_code == 401
    assert authdb.client(headers={"Authorization": f"Bearer {tok}"}).get("/db/tables").status_code == 401
    assert cl.patch(f"/admin/users/{acct['id']}", json={"disabled": False}).json()["disabled"] is False
    assert authdb.client(headers={"Authorization": f"Bearer {tok}"}).get("/db/tables").status_code == 401  # stays revoked
    assert authdb.sign_in(authdb.client(), acct).get("/db/tables").status_code == 200
    acts = [(e["action"], e["detail"]) for e in authdb.events() if e["actor_id"] == me["id"]]
    assert ("role.changed", {"old": "user", "new": "editor"}) in acts
    assert ("user.updated", {"name": {"old": "Ravi", "new": "Ravi K"}}) in acts
    assert ("user.disabled", {"sessions_ended": 1, "tokens_revoked": 1}) in acts
    assert ("user.enabled", None) in acts
    n = len(authdb.events())
    assert cl.patch(f"/admin/users/{acct['id']}", json={"role": "editor"}).status_code == 200      # no change
    assert len(authdb.events()) == n


@pytest.mark.parametrize("body", [{}, {"role": "owner"}, {"disabled": "yes"}, {"name": ""}, {"email": "x@y.org"},
                                  {"name": "x@y"}])
def test_change_user_refuses_bad_input(authdb, admin, body):
    acct = authdb.account("user")
    assert admin[1].patch(f"/admin/users/{acct['id']}", json=body).status_code == 422


def test_an_admin_cannot_demote_switch_off_reset_or_delete_themselves(authdb, admin):
    me, cl = admin
    authdb.account("admin")                                             # not the last admin: the self rule alone
    for body in ({"role": "user"}, {"role": "editor"}, {"disabled": True}):
        r = cl.patch(f"/admin/users/{me['id']}", json=body)
        assert r.status_code == 403 and r.json()["code"] == "forbidden", body      # refused, nothing conflicts
    assert cl.patch(f"/admin/users/{me['id']}", json={"name": "Root Two"}).status_code == 200      # a name is fine
    assert cl.post(f"/admin/users/{me['id']}/reset-password").status_code == 403
    assert cl.delete(f"/admin/users/{me['id']}").status_code == 403
    assert cl.get("/auth/me").json()["user"]["role"] == "admin"


def test_the_last_active_admin_is_kept(authdb, admin):
    """An admin whose account is gone mid-request (the race the lock guards against): the only active admin left
    cannot be demoted, switched off or deleted."""
    from api import auth, main
    me, cl = admin
    ghost = {"id": 999_999, "email": "g@example.org", "name": "Ghost", "role": "admin", "provider": "password",
             "can_write": True, "can_approve": True, "prefs": {}}
    main.app.dependency_overrides[auth.require_admin] = lambda: ghost
    try:
        for body in ({"role": "editor"}, {"disabled": True}):
            r = cl.patch(f"/admin/users/{me['id']}", json=body)
            assert r.status_code == 409 and r.json()["detail"] == (LAST_ADMIN), body
        r = cl.delete(f"/admin/users/{me['id']}")
        assert r.status_code == 409 and r.json()["detail"] == (LAST_ADMIN)
        other = authdb.account("admin")
        assert cl.patch(f"/admin/users/{me['id']}", json={"role": "editor"}).status_code == 200
        r = cl.patch(f"/admin/users/{other['id']}", json={"disabled": True})
        assert r.status_code == 409
    finally:
        main.app.dependency_overrides.pop(auth.require_admin, None)


def test_reset_password_shows_it_once_and_signs_the_account_out(authdb, admin):
    me, cl = admin
    acct = authdb.account("user")
    ucl = _as(authdb, "user", acct)
    tcl = authdb.client(headers={"Authorization": f"Bearer {authdb.token(acct)}"})
    assert tcl.get("/db/tables").status_code == 200
    authdb.token(acct, revoked=True)                           # already revoked: not counted again
    r = cl.post(f"/admin/users/{acct['id']}/reset-password")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    temp = r.json()["temp_password"]
    assert ucl.get("/db/tables").status_code == 401
    assert tcl.get("/db/tables").status_code == 401            # its API tokens stop working too (A-AUTH-12)
    assert authdb.client().post("/auth/login", json={"email": acct["email"],
                                                     "password": authdb.PASSWORD}).status_code == 401
    assert authdb.client().post("/auth/login", json={"email": acct["email"], "password": temp}).status_code == 200
    ev = authdb.events("password.reset")[-1]
    assert ev["actor_id"] == me["id"] and ev["detail"] == {"sessions_ended": 1, "tokens_revoked": 1} and temp not in repr(authdb.events())
    assert cl.post("/admin/users/999999/reset-password").status_code == 404


def test_delete_user(authdb, admin):
    me, cl = admin
    acct = authdb.account("editor", name="Gone")
    ucl = _as(authdb, "editor", acct)
    assert cl.delete(f"/admin/users/{acct['id']}").status_code == 204
    assert cl.delete(f"/admin/users/{acct['id']}").status_code == 404
    assert ucl.get("/db/tables").status_code == 401
    ev = authdb.events("user.deleted")[-1]
    assert ev["actor_id"] == me["id"] and ev["target"] == f"Gone (#{acct['id']})" and ev["detail"] == {"role": "editor"}


# ---------------------------------------------------------------- sessions
def test_sessions_list_and_sign_out_one(authdb, admin):
    me, cl = admin
    acct = authdb.account("user", name="Ravi")
    ucl = authdb.sign_in(authdb.client(headers={"User-Agent": "Phone/2"}), acct)
    g = _as(authdb, "guest")
    rows = cl.get("/admin/sessions").json()
    assert len(rows) == 3 and sum(r["current"] for r in rows) == 1
    labels = {r["user_label"]: r for r in rows}
    assert set(labels) == {f"Root (#{me['id']})", f"Ravi (#{acct['id']})", "Guest"}
    assert labels["Guest"]["user_id"] is None and labels["Guest"]["role"] == "guest"
    assert labels[f"Ravi (#{acct['id']})"]["user_agent"] == "Phone/2"
    assert cl.delete(f"/admin/sessions/{labels[f'Ravi (#{acct['id']})']['id']}").status_code == 204
    assert ucl.get("/db/tables").status_code == 401
    assert cl.delete(f"/admin/sessions/{labels['Guest']['id']}").status_code == 204
    assert g.get("/db/tables").status_code == 401
    assert cl.delete(f"/admin/sessions/{labels['Guest']['id']}").status_code == 404
    assert cl.delete("/admin/sessions/not-an-id").status_code == 404
    ev = authdb.events("session.revoked")
    assert [e["target"] for e in ev] == [f"Ravi (#{acct['id']})", "Guest"] and ev[0]["actor_id"] == me["id"]


# ---------------------------------------------------------------- site settings
def test_settings_read_and_change_all_or_nothing(authdb, admin):
    me, cl = admin
    rows = cl.get("/admin/settings").json()
    assert len(rows) == 13 and {r["key"] for r in rows} >= {"access.sign_up", "site.banner", "site.read_only"}
    pw = next(r for r in rows if r["key"] == "access.password_min")
    assert (pw["value"], pw["default"], pw["min"], pw["max"], pw["type"]) == (8, 8, 8, 64, "int") and pw["label"]
    r = cl.put("/admin/settings", json={"access.guest": False, "access.password_min": 12})
    assert r.status_code == 200
    got = {x["key"]: x for x in r.json()}
    assert got["access.guest"]["value"] is False and got["access.password_min"]["value"] == 12
    assert got["access.guest"]["updated_by_label"] == f"Root (#{me['id']})"
    assert authdb.client().get("/auth/config").json()["guest"] is False
    r = cl.put("/admin/settings", json={"access.guest": True, "access.password_min": 7})
    assert r.status_code == 422 and "8" in r.json()["detail"]
    assert {x["key"]: x["value"] for x in cl.get("/admin/settings").json()}["access.guest"] is False   # none stored
    assert cl.put("/admin/settings", json={"no.such": 1}).status_code == 422
    assert cl.put("/admin/settings", json={}).status_code == 422
    assert cl.put("/admin/settings", json=[1]).status_code == 422
    r = cl.put("/admin/settings", json={"access.guest": None})
    assert {x["key"]: x["value"] for x in r.json()}["access.guest"] is True
    ev = authdb.events("setting.changed")
    assert [e["detail"]["key"] for e in ev] == ["access.guest", "access.password_min", "access.guest"]
    assert all(e["actor_id"] == me["id"] for e in ev)


def test_the_banner_set_here_shows_without_a_session(authdb, admin):
    _, cl = admin
    assert cl.put("/admin/settings", json={"site.banner": {"on": True, "text": "Upgrade at 6 pm", "tone": "warning"}}) \
        .status_code == 200
    assert authdb.client().get("/site/banner").json() == {"on": True, "text": "Upgrade at 6 pm", "tone": "warning"}


# ---------------------------------------------------------------- events
def test_events_filter_search_and_pages(authdb, admin):
    _, cl = admin
    acct = authdb.account("user", name="Zed")
    authdb.client().post("/auth/login", json={"email": acct["email"], "password": "wrong-password"})
    authdb.sign_in(authdb.client(), acct)
    d = cl.get("/admin/events").json()
    assert d["total"] == len(d["rows"]) == 3 and "sign_in.ok" in d["actions"] and "data.exported" in d["actions"]
    assert d["rows"][0]["action"] == "sign_in.ok" and d["rows"][0]["actor_label"] == f"Zed (#{acct['id']})"
    assert [r["action"] for r in cl.get("/admin/events", params={"action": "sign_in"}).json()["rows"]] == \
        ["sign_in.ok", "sign_in.failed", "sign_in.ok"]
    assert cl.get("/admin/events", params={"action": "sign_in.failed"}).json()["total"] == 1
    assert cl.get("/admin/events", params={"action": "sign"}).json()["total"] == 0
    assert cl.get("/admin/events", params={"q": "zed"}).json()["total"] == 1
    assert cl.get("/admin/events", params={"q": "a***@"}).json()["total"] == 1                       # masked email
    p = cl.get("/admin/events", params={"limit": 2, "offset": 2}).json()
    assert p["total"] == 3 and [r["id"] for r in p["rows"]] == [d["rows"][2]["id"]]
    assert cl.get("/admin/events", params={"limit": 201}).status_code == 422
    assert cl.get("/admin/events", params={"offset": -1}).status_code == 422


def test_events_leave_out_actions_on_the_server(authdb, admin):
    _, cl = admin
    acct = authdb.account("user", name="Zed")
    authdb.client().post("/auth/login", json={"email": acct["email"], "password": "wrong-password"})
    for _ in range(3):
        authdb.sign_in(authdb.client(), acct)
    everything = cl.get("/admin/events").json()
    acts = [r["action"] for r in everything["rows"]]
    others = [a for a in acts if not a.startswith("sign_in")]
    assert acts.count("sign_in.ok") >= 3 and acts.count("sign_in.failed") == 1 and everything["total"] == len(acts)
    d = cl.get("/admin/events", params={"exclude": "sign_in.ok", "limit": 1}).json()
    assert d["total"] == 1 + len(others) and len(d["rows"]) == 1 and d["rows"][0]["action"] != "sign_in.ok"
    assert cl.get("/admin/events", params={"exclude": ["sign_in.ok", "sign_in.failed"]}).json()["total"] == len(others)
    assert cl.get("/admin/events", params={"exclude": "sign_in"}).json()["total"] == len(others)  # first part, as action=
    assert cl.get("/admin/events", params={"exclude": "sign"}).json()["total"] == len(acts)
    assert cl.get("/admin/events", params={"action": "sign_in", "exclude": "sign_in.ok"}).json()["total"] == 1
    assert set(everything) == set(d) == {"total", "rows", "actions"}                              # the same list shape
    for bad in ({"exclude": "x" * 81}, {"exclude": ""}, {"exclude": [f"a{i}" for i in range(21)]}):
        r = cl.get("/admin/events", params=bad)
        assert r.status_code == 422 and r.json()["code"] and r.json()["detail"].endswith("."), bad


# ---------------------------------------------------------------- database and maintenance
def test_database_figures(authdb, admin):
    d = admin[1].get("/admin/database").json()
    assert d["postgres_version"] and d["database_size_bytes"] > 0
    names = {(t["schema"], t["name"]) for t in d["tables"]}
    assert {("public", "process"), ("public", "submission"), ("auth", "app_user"), ("auth", "event")} <= names
    assert d["connections"]["total"] >= 1 and d["connections"]["max"] > 0
    assert d["migrations_applied"] == ["001_explorer.sql", "002_auth.sql", "003_settings.sql", "004_upgrade.sql",
                                       "005_reader_functions.sql"]
    assert d["reader_logins"] == {"public": True, "auth": False, "open_functions": []}
    assert set(d["release"]) == {"version", "doi", "data_hash"} and isinstance(d["engine_cache"]["model_loaded"], bool)


def test_maintenance_actions_can_be_repeated(authdb, admin):
    me, cl = admin
    with authdb.conn() as c:
        c.execute("INSERT INTO auth.app_session (token_hash, role, expires_at) VALUES "
                  "('\\x01'::bytea, 'guest', now() - interval '1 hour'), ('\\x02'::bytea, 'guest', now() - interval '1 day')")
    r = cl.post("/admin/maintenance/expire-sessions")
    assert r.json() == {"done": True, "detail": "Removed 2 expired sessions."}
    assert cl.post("/admin/maintenance/expire-sessions").json()["detail"] == "Removed 0 expired sessions."
    assert cl.get("/db/tables").status_code == 200                          # the admin's own session is kept
    from api.routers import meta
    meta._showcase_cache = (0.0, {"x": 1})
    for _ in range(2):
        assert cl.post("/admin/maintenance/clear-showcase").json()["done"] is True
        assert meta._showcase_cache is None
        assert cl.post("/admin/maintenance/refresh-engine").json()["done"] is True
    assert cl.post("/admin/maintenance/drop-everything").status_code == 404
    r = cl.post("/admin/maintenance/update-statistics").json()
    assert r["done"] is True and r["detail"].endswith(".")
    ev = authdb.events("maintenance")
    assert [e["detail"]["action"] for e in ev] == ["expire-sessions", "expire-sessions", "clear-showcase",
                                                   "refresh-engine", "clear-showcase", "refresh-engine",
                                                   "update-statistics"]
    assert ev[0]["detail"]["removed"] == 2 and ev[0]["actor_id"] == me["id"]


def test_remove_old_log_entries_by_age_only(authdb, admin):
    """prune-log calls auth.prune_old_rows(180): events older than 180 days and expired sessions go, the rest stay."""
    me, cl = admin
    with authdb.conn() as c:            # the session first: a new session already sweeps old events (A-DB-10)
        c.execute("INSERT INTO auth.app_session (token_hash, role, expires_at) VALUES "
                  "('\\x03'::bytea, 'guest', now() - interval '1 hour')")
        c.execute("INSERT INTO auth.event (at, actor_label, action) VALUES "
                  "(now() - interval '400 days', 'old', 'sign_out'), (now() - interval '181 days', 'old', 'sign_out'), "
                  "(now() - interval '179 days', 'recent', 'sign_out')")
        before = c.execute("SELECT count(*) FROM auth.event").fetchone()[0]
    r = cl.post("/admin/maintenance/prune-log").json()
    assert r == {"done": True,
                 "detail": "Removed 2 log entries older than 180 days and 1 expired session."}
    with authdb.conn() as c:
        labels = [x[0] for x in c.execute("SELECT actor_label FROM auth.event WHERE action = 'sign_out'").fetchall()]
        after = c.execute("SELECT count(*) FROM auth.event").fetchone()[0]
    assert labels == ["recent"] and after == before - 2 + 1                    # + the maintenance event itself
    ev = authdb.events("maintenance")[-1]
    assert ev["detail"] == {"action": "prune-log", "removed": 2, "sessions_removed": 1, "days": 180}
    assert ev["actor_id"] == me["id"]
    assert cl.post("/admin/maintenance/prune-log").json()["detail"] == \
        "Removed 0 log entries older than 180 days and 0 expired sessions."


def test_database_counts_a_table_that_was_never_analysed(authdb, admin):
    with authdb.conn() as c:
        c.execute("CREATE TABLE public.never_analysed_t (id int)")
        c.execute("INSERT INTO public.never_analysed_t SELECT generate_series(1, 7)")
    try:
        with authdb.conn() as c:
            assert c.execute("SELECT reltuples FROM pg_class WHERE relname = 'never_analysed_t'").fetchone()[0] < 0
        t = next(t for t in admin[1].get("/admin/database").json()["tables"] if t["name"] == "never_analysed_t")
        assert t["rows_estimate"] == 7
        assert all(isinstance(t["rows_estimate"], int) for t in admin[1].get("/admin/database").json()["tables"])
    finally:
        with authdb.conn() as c:
            c.execute("DROP TABLE public.never_analysed_t")


# ---------------------------------------------------------------- table downloads
def test_export_a_table_with_rows_the_explorer_hides(authdb, admin, monkeypatch):
    from api import admin as adm
    _, cl = admin
    ed = _as(authdb, "editor")
    pending = ed.post("/contribute/json", json={"kind": "grid", "payload": {}}).json()["id"]
    ed.post("/contribute/json", json={"kind": "grid", "payload": {}})
    r = cl.get("/admin/export/submission.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["x-truncated"] == "false" and 'filename="submission.csv"' in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert str(pending) in [x["id"] for x in rows] and "payload" in rows[0]
    assert [int(x["id"]) for x in rows] == sorted(int(x["id"]) for x in rows)          # primary-key order
    monkeypatch.setattr(adm, "EXPORT_MAX_ROWS", 1)
    r = cl.get("/admin/export/submission.csv")
    assert r.headers["x-truncated"] == "true" and len(list(csv.DictReader(io.StringIO(r.text)))) == 1
    for bad in ("app_user", "nope", "submission;drop", "pg_class"):
        assert cl.get(f"/admin/export/{bad}.csv").status_code == 404, bad
    ev = authdb.events("data.exported")
    assert [e["target"] for e in ev] == ["public.submission"] * 2 and ev[1]["detail"]["truncated"] is True


# ---------------------------------------------------------------- the contract
def _spec():
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((Path(__file__).resolve().parents[1] / "contracts" / "api" / "openapi.yaml").read_text())


def test_contract_lists_exactly_the_admin_routes(authdb):
    from api import main
    spec, live = _spec(), main.app.openapi()["paths"]
    declared = {(p, m) for p, ops in spec["paths"].items() if p.startswith("/admin/") for m in ops}
    assert declared == {(p, m) for p, ops in live.items() if p.startswith("/admin/") for m in ops}


def test_admin_answers_match_the_contract(authdb, admin):
    check = contract_checker(_spec())
    me, cl = admin
    acct = authdb.account("user")
    check(cl.get("/admin/users"), "/admin/users", "get")
    check(cl.post("/admin/users", json={"email": "c@example.org"}), "/admin/users", "post")
    check(cl.post("/admin/users", json={"email": "c@example.org"}), "/admin/users", "post")
    check(cl.patch(f"/admin/users/{acct['id']}", json={"role": "editor"}), "/admin/users/{user_id}", "patch")
    check(cl.patch(f"/admin/users/{me['id']}", json={"role": "user"}), "/admin/users/{user_id}", "patch")
    check(cl.post(f"/admin/users/{acct['id']}/reset-password"), "/admin/users/{user_id}/reset-password", "post")
    check(cl.get("/admin/sessions"), "/admin/sessions", "get")
    check(cl.get("/admin/settings"), "/admin/settings", "get")
    check(cl.put("/admin/settings", json={"site.read_only": True}), "/admin/settings", "put")
    check(cl.put("/admin/settings", json={"site.read_only": 3}), "/admin/settings", "put")
    check(cl.get("/admin/events"), "/admin/events", "get")
    check(cl.get("/admin/database"), "/admin/database", "get")
    check(cl.post("/admin/maintenance/clear-showcase"), "/admin/maintenance/{action}", "post")
    check(cl.delete(f"/admin/users/{acct['id']}"), "/admin/users/{user_id}", "delete")
    check(_as(authdb, "user").get("/admin/users"), "/admin/users", "get")
    check(authdb.client().get("/admin/users"), "/admin/users", "get")
