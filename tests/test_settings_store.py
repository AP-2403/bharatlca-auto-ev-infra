"""Site settings (api/settings.py, A-AUTH-09): bounds, all-or-nothing changes, events, the cache, and what each
setting changes in the app. Runs on $TEST_DATABASE_URL (the `authdb` fixture in tests/conftest.py)."""
import pytest

pytestmark = pytest.mark.real_auth


@pytest.fixture
def st(authdb):
    from api import settings
    return settings


# ---------------------------------------------------------------- checking values
def test_every_setting_has_a_label_help_and_a_valid_default(st):
    assert set(st.SPECS) == {"access.sign_up", "access.guest", "access.default_role", "access.password_min",
                             "access.session_days", "access.guest_hours", "console.max_rows", "console.timeout_s",
                             "limits.query_per_min", "limits.db_per_min", "limits.calc_per_min", "site.banner",
                             "site.read_only"}
    for key, spec in st.SPECS.items():
        assert spec.label and spec.help and spec.group in ("access", "limits", "site")
        assert st.validate(key, spec.default_value()) == spec.default_value()


@pytest.mark.parametrize("key, lo, hi", [
    ("access.password_min", 8, 64), ("access.session_days", 1, 90), ("access.guest_hours", 1, 72),
    ("console.max_rows", 10, 1000), ("console.timeout_s", 1, 30), ("limits.query_per_min", 1, 600),
    ("limits.db_per_min", 10, 6000), ("limits.calc_per_min", 1, 600)])
def test_whole_numbers_within_bounds(st, key, lo, hi):
    assert st.validate(key, lo) == lo and st.validate(key, hi) == hi and st.validate(key, float(lo)) == lo
    for bad in (lo - 1, hi + 1, True, "10", 10.5, None, float("nan")):
        with pytest.raises(st.SettingError) as e:
            st.validate(key, bad)
        assert f"from {lo} to {hi}" in str(e.value)


def test_switches_choices_and_the_banner(st):
    for key in ("access.sign_up", "access.guest", "site.read_only"):
        assert st.validate(key, False) is False
        for bad in (0, 1, "true", None):
            with pytest.raises(st.SettingError):
                st.validate(key, bad)
    assert st.validate("access.default_role", "editor") == "editor"
    for bad in ("admin", "guest", "", None):
        with pytest.raises(st.SettingError):
            st.validate("access.default_role", bad)
    assert st.validate("site.banner", {"on": True, "text": "  Planned   upkeep  ", "tone": "warning"}) == \
        {"on": True, "text": "Planned upkeep", "tone": "warning"}
    assert st.validate("site.banner", {"on": False}) == {"on": False, "text": "", "tone": "info"}
    for bad in ({"on": True, "text": ""}, {"on": True, "text": "x" * 281}, {"tone": "alarm"}, {"colour": "red"},
                {"on": "yes"}, {"text": 5}, "on", None):
        with pytest.raises(st.SettingError):
            st.validate("site.banner", bad)


def test_unknown_keys_are_refused(st):
    with pytest.raises(st.SettingError) as e:
        st.validate("access.owner", True)
    assert "no setting" in str(e.value)
    with pytest.raises(KeyError):
        st.get("access.owner")


# ---------------------------------------------------------------- storing values
def test_all_or_nothing_with_one_event_per_change(st, authdb):
    admin = authdb.account("admin", name="Asha")
    with pytest.raises(st.SettingError):
        st.set_many({"access.guest": False, "console.max_rows": 5}, admin)
    with pytest.raises(st.SettingError):
        st.set_many({"access.guest": False, "no.such": 1}, admin)
    with pytest.raises(st.SettingError):
        st.set_many({}, admin)
    assert st.get("access.guest") is True and authdb.events() == []          # nothing stored, nothing recorded
    out = st.set_many({"access.guest": False, "console.max_rows": 100, "access.sign_up": True}, admin, "10.0.0.1")
    by_key = {d["key"]: d for d in out}
    assert by_key["access.guest"]["value"] is False and by_key["access.guest"]["default"] is True
    assert by_key["access.guest"]["updated_by_label"] == f"Asha (#{admin['id']})"
    assert by_key["console.max_rows"] | {"updated_at": None} == {
        "key": "console.max_rows", "type": "int", "label": "Query console: most rows", "group": "limits",
        "help": by_key["console.max_rows"]["help"], "default": 1000, "min": 10, "max": 1000, "value": 100,
        "updated_at": None, "updated_by_label": f"Asha (#{admin['id']})"}
    assert by_key["access.default_role"]["choices"] == ["user", "editor"]
    ev = authdb.events("setting.changed")
    assert [e["detail"] for e in ev] == [{"key": "access.guest", "old": True, "new": False},
                                         {"key": "console.max_rows", "old": 1000, "new": 100}]
    assert ev[0]["actor_id"] == admin["id"] and ev[0]["ip"] == "10.0.0.1" and ev[0]["target"] == "access.guest"
    # None puts a setting back to its default and deletes its row
    st.set_many({"access.guest": None}, admin)
    assert st.get("access.guest") is True
    with authdb.conn() as c:
        assert {r[0] for r in c.execute("SELECT key FROM auth.setting")} == {"console.max_rows", "access.sign_up"}
    assert authdb.events("setting.changed")[-1]["detail"] == {"key": "access.guest", "old": False, "new": True}


def test_an_actor_without_an_account_row_is_recorded_without_a_link(st, authdb):
    st.set_many({"site.read_only": True}, {"id": 0, "name": "Tests"})
    assert st.describe()[-1]["updated_by_label"] is None
    assert authdb.events()[0]["actor_label"] == "Tests (#0)"


def test_the_cache_and_its_invalidation(st, authdb):
    assert st.get("access.password_min") == 8
    with authdb.conn() as c:                                   # another copy of the API changed it
        c.execute("""INSERT INTO auth.setting (key, value) VALUES ('access.password_min', '12')""")
    assert st.get("access.password_min") == 8                  # still the cached value (up to 30 s)
    assert st.peek() is not None and st.peek_overrides() == {}
    st.invalidate()
    assert st.peek() is None
    assert st.get("access.password_min") == 12 and st.overrides() == {"access.password_min": 12}


def test_a_load_that_started_before_a_save_does_not_put_old_values_back(st, authdb, monkeypatch):
    """A request reads the settings while an admin saves: the save's fresh cache must win, not the older read."""
    real_load, seen = st._load, []

    def slow_load(url):
        e = real_load(url)                                     # reads read_only = false ...
        if not seen:
            seen.append(1)
            st.set_many({"site.read_only": True}, {"id": 0, "name": "Tests"})     # ... while a save lands
        return e

    st.invalidate()
    monkeypatch.setattr(st, "_load", slow_load)
    assert st.get("site.read_only") is False                   # the caller still gets what it read
    monkeypatch.setattr(st, "_load", real_load)
    assert st.peek() is not None and st.peek()["site.read_only"] is True      # the cache keeps the saved value
    assert st.get("site.read_only") is True


def test_a_stored_value_out_of_bounds_is_ignored(st, authdb):
    with authdb.conn() as c:
        c.execute("""INSERT INTO auth.setting (key, value) VALUES ('access.password_min', '3'),
                     ('access.default_role', '"admin"'), ('old.key', 'true')""")
    st.invalidate()
    assert st.get("access.password_min") == 8 and st.get("access.default_role") == "user"


def test_without_the_table_the_defaults_apply(st, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:nothing@127.0.0.1:1/none")
    st.invalidate()
    assert st.get("access.sign_up") is True and st.get("console.timeout_s") == 5


def test_limit_defaults_come_from_the_environment(st, monkeypatch):
    monkeypatch.setenv("BHARATLCA_RATE_QUERY", "12/30")
    monkeypatch.setenv("BHARATLCA_RATE_DB", "1/60")                    # below the bound: the bound
    monkeypatch.delenv("BHARATLCA_RATE_ENGINE", raising=False)
    assert st.SPECS["limits.query_per_min"].default_value() == 24
    assert st.SPECS["limits.db_per_min"].default_value() == 10
    assert st.SPECS["limits.calc_per_min"].default_value() == 120


# ---------------------------------------------------------------- effects
def test_sign_up_switched_off(st, authdb):
    st.set_many({"access.sign_up": False}, None)
    cl = authdb.client()
    assert cl.get("/auth/config").json()["sign_up"] is False
    r = cl.post("/auth/register", json={"email": "new@example.org", "password": "longenough1"})
    assert r.status_code == 403 and r.json()["detail"] == ("New accounts are switched off on this site. Ask an admin "
                                                           "for an account.")
    acct = authdb.account("user")
    authdb.sign_in(cl, acct)                                   # existing accounts still sign in


def test_sign_up_switched_off_stops_new_google_accounts_only(st, authdb, monkeypatch):
    import time

    from api import auth
    st.set_many({"access.sign_up": False}, None)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    claims = {"aud": "cid", "iss": "accounts.google.com", "sub": "g-new", "email": "g-new@example.org",
              "email_verified": True, "exp": time.time() + 60}
    monkeypatch.setattr(auth, "verify_google", lambda _c: claims)
    assert authdb.client().post("/auth/google", json={"credential": "x"}).status_code == 403
    acct = authdb.account("user")
    claims.update(sub="g-old", email=acct["email"])
    assert authdb.client().post("/auth/google", json={"credential": "x"}).status_code == 200


def test_guest_switched_off(st, authdb):
    st.set_many({"access.guest": False}, None)
    cl = authdb.client()
    assert cl.get("/auth/config").json()["guest"] is False
    r = cl.post("/auth/guest")
    assert r.status_code == 403 and r.json()["detail"] == ("Guest access is switched off on this site. Sign in with "
                                                           "an account.")


def test_new_accounts_can_start_as_editors(st, authdb, monkeypatch):
    import time

    from api import auth
    st.set_many({"access.default_role": "editor"}, None)
    r = authdb.client().post("/auth/register", json={"email": "ed@example.org", "password": "longenough1",
                                                     "role": "admin"})
    assert r.status_code == 201 and r.json()["user"]["role"] == "editor" and r.json()["user"]["can_write"] is True
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(auth, "verify_google", lambda _c: {"aud": "cid", "iss": "accounts.google.com", "sub": "g-ed",
                                                            "email": "g-ed@example.org", "email_verified": True,
                                                            "exp": time.time() + 60})
    assert authdb.client().post("/auth/google", json={"credential": "x"}).json()["user"]["role"] == "editor"
    with authdb.conn() as c:                                   # forced into the table by hand: never admin
        c.execute("""UPDATE auth.setting SET value = '"admin"' WHERE key = 'access.default_role'""")
    st.invalidate()
    r = authdb.client().post("/auth/register", json={"email": "ed2@example.org", "password": "longenough1"})
    assert r.json()["user"]["role"] == "user"


def test_password_length(st, authdb):
    st.set_many({"access.password_min": 12}, None)
    cl = authdb.client()
    assert cl.get("/auth/config").json()["password_min"] == 12
    r = cl.post("/auth/register", json={"email": "pw@example.org", "password": "elevenchars"})
    assert r.status_code == 422 and "12 characters" in r.json()["detail"]
    assert cl.post("/auth/register", json={"email": "pw@example.org", "password": "twelve-chars"}).status_code == 201


def test_session_lengths(st, authdb):
    st.set_many({"access.session_days": 3, "access.guest_hours": 2}, None)
    cl = authdb.client()
    r = cl.post("/auth/guest")
    assert "max-age=7200" in r.headers["set-cookie"].lower()
    acct = authdb.account("user")
    r = cl.post("/auth/login", json={"email": acct["email"], "password": authdb.PASSWORD})
    assert f"max-age={3 * 86400}" in r.headers["set-cookie"].lower()
    with authdb.conn() as c:
        rows = c.execute("""SELECT user_id IS NULL, round(extract(epoch FROM expires_at - created_at))
                            FROM auth.app_session ORDER BY created_at""").fetchall()
    assert [(g, int(s)) for g, s in rows] == [(True, 7200), (False, 3 * 86400)]


def test_console_row_cap_and_time_limit(st, authdb):
    cl = authdb.client()
    cl.post("/auth/guest")
    st.set_many({"console.max_rows": 10, "console.timeout_s": 1}, None)
    info = cl.get("/db/info").json()["query"]
    assert info["max_rows"] == 10 and info["timeout_s"] == 1
    r = cl.post("/db/query", json={"sql": "SELECT generate_series(1, 50) AS n"})
    assert r.status_code == 200 and r.json()["row_count"] == 10 and r.json()["truncated"] and r.json()["limit"] == 10
    assert cl.post("/db/query", json={"sql": "SELECT 1", "limit": 500}).json()["limit"] == 10
    r = cl.post("/db/query", json={"sql": "SELECT pg_sleep(3)"})
    from api import dbexplorer
    assert r.status_code >= 400 and r.json()["detail"] == dbexplorer.stopped(1) == (
        "The query ran longer than 1 second, so it was stopped. Narrow it down, for example with WHERE or LIMIT.")
    st.set_many({"console.timeout_s": 10}, None)                # longer than the reader login's own 5 s
    r = cl.post("/db/query", json={"sql": "SELECT pg_sleep(5.5) IS NULL AS slept"})
    assert r.status_code == 200, r.text


def test_rate_limits_follow_the_settings(st, authdb):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import ratelimit as rl
    app = FastAPI()

    @app.post("/db/query")
    def q():
        return {"ok": True}

    app.add_middleware(rl.RateLimit, config=rl.Config(enabled=True, use_settings=True))
    st.set_many({"limits.query_per_min": 2}, None)
    cl = TestClient(app)
    assert [cl.post("/db/query").status_code for _ in range(3)] == [200, 200, 429]
    assert "at most 2 a minute" in cl.post("/db/query").json()["detail"]
    cfg = rl.Config(enabled=True, limits={"query": (5, 10.0), "db": (7, 60.0), "engine": (9, 60.0)})
    assert cfg.effective({"limits.db_per_min": 70}) == {"query": (5, 10.0), "db": (70, 60.0), "engine": (9, 60.0)}
    assert cfg.effective({}) == cfg.limits and cfg.effective(None) == cfg.limits
    assert rl.Config.from_env({}).use_settings is True and rl.Config().use_settings is False


def test_the_banner_is_public(st, authdb):
    cl = authdb.client()
    assert cl.get("/site/banner").json() == {"on": False, "text": "", "tone": "info"}
    st.set_many({"site.banner": {"on": True, "text": "Upkeep on Sunday 10:00 IST.", "tone": "warning"}}, None)
    assert cl.get("/site/banner").json() == {"on": True, "text": "Upkeep on Sunday 10:00 IST.", "tone": "warning"}
