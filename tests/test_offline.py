"""api/offline.py: dashboard and API on one port for the offline image."""
import importlib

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
