"""api/offline.py: dashboard and API on one port for the offline image."""
import importlib

import pytest
from starlette.testclient import TestClient


def _client(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html>dashboard")
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    monkeypatch.setenv("BHARATLCA_WEB_DIST", str(tmp_path))
    from api import offline
    return TestClient(importlib.reload(offline).app)


def test_static_spa_and_api(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    assert c.get("/api/health").json() == {"status": "ok"}
    assert c.get("/assets/app.js").text == "console.log(1)"
    for path in ("/", "/compare", "/provenance?x=1"):
        assert c.get(path).text.startswith("<!doctype html>")
    secret = tmp_path.parent / "secret.txt"
    secret.write_text("no")
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt"):
        assert c.get(path).text != "no"


def test_unbuilt_dashboard(tmp_path, monkeypatch):
    monkeypatch.setenv("BHARATLCA_WEB_DIST", str(tmp_path / "missing"))
    from api import offline
    assert TestClient(importlib.reload(offline).app).get("/").status_code == 503


def test_missing_files_are_404_and_assets_are_cached(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    assert c.get("/assets/index-OLD.js").status_code == 404          # a stale tab must not get a web page as a script
    assert c.get("/favicon.ico").status_code == 404
    assert c.get("/assets/app.js").headers["cache-control"] == "public, max-age=31536000, immutable"
    r = c.get("/tools/compare")                                       # a dashboard route: no file extension
    assert r.text.startswith("<!doctype html>") and r.headers["cache-control"] == "no-cache"


@pytest.mark.real_auth
def test_warm_up_signs_in_first(authdb, capsys):
    """Every engine route needs a session: the warm-up must sign in as a guest and never die on a 401."""
    import io
    import urllib.error

    from starlette.testclient import TestClient

    from api import offline
    from scripts.offline_start import warm
    client = TestClient(offline.app)
    seen: list[tuple[str, int]] = []

    HEAVY = {"/api/compare", "/api/insights", "/api/assess", "/api/battery", "/api/map"}

    class Resp(io.BytesIO):
        def __init__(self, r):
            super().__init__(r.content)
            self.headers = type("H", (), {"get_all": staticmethod(lambda n: r.headers.get_list(n))})()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        path = url.removeprefix("http://testserver")
        data = None if isinstance(req, str) else req.data
        headers = {} if isinstance(req, str) else {k: v for k, v in req.header_items()}
        if path.split("?")[0] in HEAVY:                              # the engine runs are not what is tested here
            seen.append((path, 200 if "bharatlca_session=" in headers.get("Cookie", "") else 401))
            return io.BytesIO(b"{}")
        r = client.request("POST" if data is not None else "GET", path, content=data, headers=headers)
        seen.append((path, r.status_code))
        if r.status_code >= 400:
            raise urllib.error.HTTPError(url, r.status_code, r.text, {}, None)
        return Resp(r)

    failed = warm("http://testserver/api", gaps=False, opener=opener)
    out = capsys.readouterr().out
    assert "warm-up done" in out                                     # the line the README tells the presenter to wait for
    assert ("/api/auth/guest", 200) in seen
    assert not [s for s in seen if s[1] == 401]                      # nothing was sent without the guest session
    assert ("/api/vehicles", 200) in seen
    assert isinstance(failed, int)


def test_warm_up_survives_a_closed_guest_door(capsys):
    import urllib.error

    from scripts.offline_start import warm

    def opener(req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/health"):
            import io
            return io.BytesIO(b"{}")
        raise urllib.error.HTTPError(url, 403, "no guests", {}, None)

    assert warm("http://x/api", gaps=False, opener=opener) >= 1
    out = capsys.readouterr().out
    assert "guest sign-in is switched off" in out and "warm-up done" in out


def test_the_offline_app_runs_the_api_start_up(authdb, tmp_path, monkeypatch):
    """D-01: the mounted API's own lifespan does not run, so the offline app opens the pools itself."""
    pytest.importorskip("psycopg_pool")
    from db import connect as dbc
    monkeypatch.setenv("BHARATLCA_DB_POOL", "on")
    monkeypatch.setenv("BHARATLCA_WARM", "off")
    with _client(tmp_path, monkeypatch) as c:
        assert set(dbc.pool_stats()) == {"writer", "reader"}
        assert c.get("/api/health/ready").json()["pools"]["writer"]["size"] >= 1
    assert dbc.pool_stats() == {}
