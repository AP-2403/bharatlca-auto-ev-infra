"""Request limits per visitor and the visitor's address behind a proxy (api/ratelimit.py, A-DEP-01..03)."""
import pytest

pytest.importorskip("fastapi")
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from api import ratelimit as rl


def _app(config: rl.Config, mount: str | None = None) -> FastAPI:
    inner = FastAPI()

    @inner.post("/db/query")
    def query():
        return {"ok": True}

    @inner.get("/db/tables")
    def tables():
        return {"ok": True}

    @inner.post("/compare")
    def compare():
        return {"ok": True}

    @inner.get("/quality/gaps")
    def gaps():
        return {"ok": True}

    @inner.get("/meta/release")
    def release():
        return {"ok": True}

    @inner.get("/whoami")
    def whoami(request: Request):
        return {"client": request.client.host if request.client else None, "scheme": request.url.scheme}

    # same order as api/main.py: the limiter first, so CORS is the outer layer
    inner.add_middleware(rl.RateLimit, config=config)
    inner.add_middleware(CORSMiddleware, allow_origin_regex=r"https?://localhost(:\d+)?", allow_credentials=True,
                         allow_methods=["*"], allow_headers=["*"])
    if not mount:
        return inner
    outer = FastAPI()
    outer.mount(mount, inner)
    return outer


def cfg(**limits) -> rl.Config:
    base = dict(rl.DEFAULTS)
    base.update(limits)
    return rl.Config(enabled=True, limits=base)


# ---------------------------------------------------------------- settings and pieces
def test_parse_rate():
    assert rl.parse_rate("30/60") == (30, 60.0)
    assert rl.parse_rate(" 5/0.5 ") == (5, 0.5)
    for bad in ("30", "0/60", "5/0", "x/60", "5/-1", "5/inf"):
        with pytest.raises(ValueError):
            rl.parse_rate(bad)


def test_config_from_env():
    assert rl.Config.from_env({}).enabled is False                   # pytest is loaded: off unless asked for
    on = rl.Config.from_env({"BHARATLCA_RATE_LIMIT": "on", "BHARATLCA_RATE_QUERY": "3/10",
                             "BHARATLCA_PROXY_HOPS": "1"})
    assert on.enabled and on.limits["query"] == (3, 10.0) and on.limits["db"] == rl.DEFAULTS["db"]
    assert on.proxy_hops == 1
    assert rl.Config.from_env({"BHARATLCA_RATE_LIMIT": "off"}).enabled is False
    with pytest.raises(ValueError):
        rl.Config.from_env({"BHARATLCA_RATE_ENGINE": "lots"})
    with pytest.raises(ValueError):
        rl.Config.from_env({"BHARATLCA_PROXY_HOPS": "-1"})


def test_buckets():
    assert rl.bucket("POST", "/db/query") == "query"
    assert rl.bucket("GET", "/db/query/examples") == "db"
    assert rl.bucket("GET", "/db/tables/process/rows") == "db"
    assert rl.bucket("OPTIONS", "/db/query") is None
    for p in ("/assess", "/compare", "/map", "/battery", "/insights"):
        assert rl.bucket("POST", p) == "engine"
    assert rl.bucket("GET", "/quality/gaps") == "engine"
    assert rl.bucket("GET", "/quality/gaps.csv") == "engine"
    assert rl.bucket("GET", "/vehicles") is None
    assert rl.bucket("POST", "/auth/login") is None
    assert rl.bucket("GET", "/dbx") is None
    assert rl.bucket("GET", "/showcase") == "db"                     # the public landing page's data
    assert rl.bucket("GET", "/showcase/") == "db"
    assert rl.bucket("GET", "/meta/release") is None


def test_sliding_window():
    t = [0.0]
    w = rl.Windows(clock=lambda: t[0])
    key = ("query", "1.2.3.4")
    assert [w.hit(key, 2, 10) for _ in range(2)] == [0, 0]
    assert w.hit(key, 2, 10) == pytest.approx(10)                    # full: wait for the oldest to age out
    t[0] = 4
    assert w.hit(key, 2, 10) == pytest.approx(6)
    t[0] = 10.5                                                     # both earlier requests are out of the window
    assert w.hit(key, 2, 10) == 0
    assert w.hit(("query", "5.6.7.8"), 2, 10) == 0                  # another address has its own budget


def test_sweep_forgets_idle_addresses(monkeypatch):
    monkeypatch.setattr(rl, "MAX_KEYS", 3)
    t = [0.0]
    w = rl.Windows(clock=lambda: t[0])
    for i in range(3):
        w.hit(("db", f"10.0.0.{i}"), 5, 60)
    t[0] = 61
    w.hit(("db", "10.0.0.9"), 5, 60)
    assert set(w.log) == {("db", "10.0.0.9")}


def test_forwarded_client():
    scope = {"headers": [(b"x-forwarded-for", b"6.6.6.6, 1.2.3.4"), (b"x-forwarded-proto", b"HTTPS")]}
    assert rl.forwarded_client(scope, 0) == (None, None)            # no trusted proxy: headers ignored
    assert rl.forwarded_client(scope, 1) == ("1.2.3.4", "https")    # the entry the trusted proxy added
    assert rl.forwarded_client(scope, 2) == ("6.6.6.6", "https")
    assert rl.forwarded_client(scope, 5) == ("6.6.6.6", "https")
    assert rl.forwarded_client({"headers": []}, 1) == (None, None)


# ---------------------------------------------------------------- the middleware
def test_query_budget_answers_429_with_retry_after():
    c = TestClient(_app(cfg(query=(2, 60.0))))
    assert [c.post("/db/query").status_code for _ in range(2)] == [200, 200]
    r = c.post("/db/query")
    assert r.status_code == 429
    assert 1 <= int(r.headers["retry-after"]) <= 60
    body = r.json()
    assert "SQL query console" in body["detail"] and "2 a minute" in body["detail"]
    assert body["retry_after"] == int(r.headers["retry-after"])
    assert c.get("/db/tables").status_code == 200                   # other budgets are separate
    assert c.get("/meta/release").status_code == 200                # not counted at all


def test_db_and_engine_budgets():
    c = TestClient(_app(cfg(db=(3, 60.0), engine=(1, 60.0))))
    assert [c.get("/db/tables").status_code for _ in range(4)] == [200, 200, 200, 429]
    assert c.post("/compare").status_code == 200
    assert c.get("/quality/gaps").status_code == 429                # the same calculation budget
    assert c.post("/db/query").status_code == 200


def test_switched_off():
    c = TestClient(_app(rl.Config(enabled=False, limits={k: (1, 60.0) for k in rl.DEFAULTS})))
    assert all(c.post("/db/query").status_code == 200 for _ in range(5))


def test_mounted_under_api_prefix():
    c = TestClient(_app(cfg(query=(1, 60.0)), mount="/api"))
    assert c.post("/api/db/query").status_code == 200
    assert c.post("/api/db/query").status_code == 429


def test_429_carries_cors_headers():
    c = TestClient(_app(cfg(query=(1, 60.0))))
    origin = {"Origin": "http://localhost:5173"}
    c.post("/db/query", headers=origin)
    r = c.post("/db/query", headers=origin)
    assert r.status_code == 429
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_counts_per_forwarded_address_behind_trusted_proxy():
    c = TestClient(_app(rl.Config(enabled=True, limits={**rl.DEFAULTS, "query": (1, 60.0)}, proxy_hops=1)))
    a = {"X-Forwarded-For": "203.0.113.7"}
    b = {"X-Forwarded-For": "203.0.113.8"}
    assert c.post("/db/query", headers=a).status_code == 200
    assert c.post("/db/query", headers=a).status_code == 429
    assert c.post("/db/query", headers=b).status_code == 200        # another visitor behind the same proxy
    # a visitor cannot dodge the limit by writing their own entries to the left of the proxy's
    assert c.post("/db/query", headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.7"}).status_code == 429


def test_forwarded_address_and_scheme_reach_the_routes():
    c = TestClient(_app(rl.Config(enabled=False, proxy_hops=1)))
    r = c.get("/whoami", headers={"X-Forwarded-For": "198.51.100.4", "X-Forwarded-Proto": "https"})
    assert r.json() == {"client": "198.51.100.4", "scheme": "https"}
    plain = TestClient(_app(rl.Config(enabled=False, proxy_hops=0)))
    r = plain.get("/whoami", headers={"X-Forwarded-For": "198.51.100.4", "X-Forwarded-Proto": "https"})
    assert r.json() == {"client": "testclient", "scheme": "http"}  # untrusted headers are ignored


def test_registered_on_the_api_inside_cors():
    from api import main
    names = [m.cls.__name__ for m in main.app.user_middleware]
    assert names.index("CORSMiddleware") < names.index("RateLimit")  # first in the list = outermost layer
