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
    assert rl.bucket("POST", "/auth/login") is None                 # failed sign-ins have their own limit
    for p in ("/auth/register", "/auth/guest", "/auth/google"):
        assert rl.bucket("POST", p) == "auth"
    assert rl.bucket("GET", "/auth/me") is None
    assert rl.bucket("GET", "/dbx") is None
    assert rl.bucket("GET", "/showcase") == "db"                     # the public landing page's data
    assert rl.bucket("GET", "/showcase/") == "db"
    assert rl.bucket("GET", "/meta/release") is None


def test_client_key_groups_ipv6_by_network():
    assert rl.client_key("203.0.113.7") == "203.0.113.7"
    assert rl.client_key("::ffff:203.0.113.7") == "203.0.113.7"         # an IPv4 address written as IPv6
    assert rl.client_key("2001:db8:1:2::1") == rl.client_key("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert rl.client_key("2001:db8:1:3::1") != rl.client_key("2001:db8:1:2::1")
    assert rl.client_key("testclient") == "testclient" and rl.client_key(None) == "unknown"


def test_one_ipv6_network_shares_a_budget():
    c = TestClient(_app(rl.Config(enabled=True, limits={**rl.DEFAULTS, "query": (1, 60.0)}, proxy_hops=1)))
    assert c.post("/db/query", headers={"X-Forwarded-For": "2001:db8::1"}).status_code == 200
    assert c.post("/db/query", headers={"X-Forwarded-For": "2001:db8::2"}).status_code == 429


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


# ---------------------------------------------------------------- capacity: heavy calculations at once (A-DEP-10)
def test_capacity_from_env():
    assert (rl.Capacity.from_env({}).slots, rl.Capacity.from_env({}).wait) == (rl.CALC_SLOTS, rl.CALC_WAIT_S)
    c = rl.Capacity.from_env({"BHARATLCA_CALC_SLOTS": "4", "BHARATLCA_CALC_WAIT": "1.5"})
    assert (c.slots, c.wait) == (4, 1.5)
    with pytest.raises(ValueError):
        rl.Capacity.from_env({"BHARATLCA_CALC_SLOTS": "-1"})
    assert rl.heavy("POST", "/compare") and rl.heavy("POST", "/assess/")
    assert not rl.heavy("GET", "/quality/gaps") and not rl.heavy("GET", "/health/ready")
    assert not rl.heavy("POST", "/auth/guest") and not rl.heavy("POST", "/db/query")


def test_capacity_bounds_calculations_and_keeps_health_free():
    """Two slots: a third calculation waits, then gets the busy 429; health and sign-in never wait."""
    import asyncio

    import httpx

    async def run():
        gate = asyncio.Event()
        started = 0
        app = FastAPI()

        @app.post("/compare")
        async def compare():
            nonlocal started
            started += 1
            await gate.wait()
            return {"ok": True}

        @app.get("/health/ready")
        async def ready():
            return {"status": "ready"}

        @app.post("/auth/guest")
        async def guest():
            return {"ok": True}

        cap = rl.Capacity(slots=2, wait=0.3, poll=0.01)
        app.add_middleware(rl.RateLimit, config=rl.Config(enabled=False), capacity=cap)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            first = [asyncio.create_task(c.post("/compare")) for _ in range(2)]
            while started < 2:
                await asyncio.sleep(0.01)
            assert cap.busy == 2
            assert (await c.get("/health/ready")).status_code == 200      # not a calculation: no waiting
            assert (await c.post("/auth/guest")).status_code == 200
            busy = await c.post("/compare")                                # no slot within 0.3 s
            assert busy.status_code == 429
            assert busy.headers["retry-after"] == str(rl.CALC_RETRY_S)
            body = busy.json()
            assert body["code"] == "too_many_requests" and body["retry_after"] == rl.CALC_RETRY_S
            assert body["detail"] == rl.BUSY and body["detail"].endswith(".")
            waiting = asyncio.create_task(c.post("/compare"))              # waits for a slot ...
            await asyncio.sleep(0.05)
            gate.set()                                                     # ... which comes free in time
            assert [r.status_code for r in await asyncio.gather(*first, waiting)] == [200, 200, 200]
        assert cap.busy == 0
        assert started == 3

    asyncio.run(run())


def test_capacity_zero_slots_means_no_limit():
    import asyncio
    cap = rl.Capacity(slots=0, wait=0)
    assert all(asyncio.run(cap.acquire()) for _ in range(5))


def _calc_app(cap, started, gate):
    app = FastAPI()

    @app.post("/compare")
    async def compare():
        started.append(1)
        await gate.wait()
        return {"ok": True}
    app.add_middleware(rl.RateLimit, config=rl.Config(enabled=False), capacity=cap)
    return app


def _from(app, host):
    import httpx
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(host, 1)), base_url="http://t")


def test_one_address_holds_one_slot_and_others_still_get_theirs():
    """A-DEP-10: one visitor's second calculation waits for its own first; another visitor takes the free slot."""
    import asyncio

    async def run():
        gate, started = asyncio.Event(), []
        cap = rl.Capacity(slots=2, wait=0.3, per_client=1)
        app = _calc_app(cap, started, gate)
        async with _from(app, "198.51.100.1") as a, _from(app, "198.51.100.2") as b:
            first = asyncio.create_task(a.post("/compare"))
            while len(started) < 1:
                await asyncio.sleep(0.01)
            second = await a.post("/compare")                    # same address: waits its turn, then 429
            assert second.status_code == 429 and len(started) == 1
            other = asyncio.create_task(b.post("/compare"))      # another address gets the second slot at once
            while len(started) < 2:
                await asyncio.sleep(0.01)
            gate.set()
            assert [r.status_code for r in await asyncio.gather(first, other)] == [200, 200]
        assert cap.busy == 0 and cap.held == {}

    asyncio.run(run())


def test_waiting_calculations_are_served_in_order():
    """B-02: a freed slot goes to the oldest waiter, not to a newcomer."""
    import asyncio

    async def run():
        cap = rl.Capacity(slots=1, wait=2)
        assert await cap.acquire("a")
        order = []

        async def wait(name):
            assert await cap.acquire(name)
            order.append(name)
            cap.release(name)
        early = asyncio.create_task(wait("early"))
        await asyncio.sleep(0.02)
        cap.release("a")                                         # handed to "early" before anyone else can take it
        assert not cap.try_take("late")
        await early
        assert order == ["early"] and cap.busy == 0

    asyncio.run(run())


def test_a_visitor_who_leaves_gives_up_the_place_in_line():
    """B-07: a queued request whose connection closed does not run."""
    import asyncio

    async def run():
        gate, started = asyncio.Event(), []
        cap = rl.Capacity(slots=1, wait=5)
        app = _calc_app(cap, started, gate)
        async with _from(app, "198.51.100.1") as a:
            first = asyncio.create_task(a.post("/compare"))
            while len(started) < 1:
                await asyncio.sleep(0.01)
            sent = []

            async def receive():
                if not sent:
                    sent.append(1)
                    return {"type": "http.request", "body": b"", "more_body": False}
                return {"type": "http.disconnect"}

            async def send(_m):
                raise AssertionError("nothing is sent to a visitor who has gone")
            scope = {"type": "http", "method": "POST", "path": "/compare", "headers": [], "client": ("x", 1),
                     "query_string": b"", "root_path": ""}
            mw = app.middleware_stack
            await asyncio.wait_for(mw(scope, receive, send), 2)
            assert len(started) == 1 and len(cap._queue) == 0
            gate.set()
            assert (await first).status_code == 200
        assert cap.busy == 0

    asyncio.run(run())


def test_explorer_requests_of_one_address_wait_their_turn():
    """A-DEP-12: at most N explorer requests of one address at once; more wait, then 429."""
    import asyncio

    async def run():
        gate, running = asyncio.Event(), []
        app = FastAPI()

        @app.get("/db/tables")
        async def tables():
            running.append(1)
            await gate.wait()
            return {"ok": True}
        app.add_middleware(rl.RateLimit, config=cfg(), explorer=rl.Capacity(0, 0.2, per_client=2))
        async with _from(app, "198.51.100.1") as a, _from(app, "198.51.100.2") as b:
            held = [asyncio.create_task(a.get("/db/tables")) for _ in range(2)]
            while len(running) < 2:
                await asyncio.sleep(0.01)
            r = await a.get("/db/tables")
            assert r.status_code == 429 and r.json()["code"] == "too_many_requests"
            other = asyncio.create_task(b.get("/db/tables"))
            while len(running) < 3:
                await asyncio.sleep(0.01)
            gate.set()
            assert [x.status_code for x in await asyncio.gather(*held, other)] == [200, 200, 200]

    asyncio.run(run())
