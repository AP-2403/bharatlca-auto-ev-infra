"""Request limits per visitor for a public deployment (docs/deploy.md), and the visitor's real address behind a proxy.

One ASGI middleware, registered on the API in api/main.py. It counts requests per client address in four budgets
and answers 429 with a Retry-After header and the API's error body (api/errors.py: detail, code "too_many_requests",
request_id, retry_after) once a budget is used up:

    query    POST /db/query                     the SQL console: each query may run for up to 5 s (A-DB-03)
    db       every other /db/... request        the database explorer: browse, search, charts, downloads;
             and GET /showcase                  also the public landing page's data (api/main.py, A-AUTH-07)
    engine   POST /assess /compare /map /battery /insights, GET /quality/gaps(.csv)
                                                 calculations: Monte Carlo runs, Sobol indices
    auth     POST /auth/register /auth/guest /auth/google
                                                 new accounts and sessions: each stores a row, sign-up runs scrypt

Capacity (A-DEP-10): besides the per-visitor budgets, at most BHARATLCA_CALC_SLOTS heavy calculations (POST /assess
/compare /map /battery /insights) run at once in one copy of the API, and at most BHARATLCA_CALC_PER_CLIENT of them
for one address. A further one waits in line (first come, first served) up to BHARATLCA_CALC_WAIT seconds for a
free slot, without holding a worker thread, and then gets 429 with a short Retry-After ("too_many_requests"), which
the web app waits out and retries. A request whose visitor has gone (closed tab, aborted fetch) leaves the line.
Health, sign-in and the database explorer never wait here. The database explorer has its own line per address
(A-DEP-12): at most BHARATLCA_DB_AT_ONCE requests of one address to /db and /showcase run at once.

Everything else (reading releases, provenance, documents, sign-in) is not counted here; sign-in has its own limit
on failed tries (api/auth.py, A-AUTH-02). /showcase answers from a 5-minute cache, but it is the one data route that
needs no session, so it shares the explorer's budget.

An admin can change the first three budgets from the app (site settings limits.query_per_min, limits.db_per_min,
limits.calc_per_min in api/settings.py, A-AUTH-09): a stored setting replaces that budget with N requests per 60 s;
a budget with no stored setting keeps its environment value below. The middleware reads the settings from their
30-second cache and only waits on the database when the cache has run out.

Settings (environment, read when the app starts):
    BHARATLCA_RATE_LIMIT        off | on            default on; under pytest default off (tests/test_ratelimit.py
                                                    switches it on explicitly)
    BHARATLCA_RATE_QUERY        N/S                 N requests per S seconds per address, default 30/60
    BHARATLCA_RATE_DB           N/S                 default 300/60
    BHARATLCA_RATE_ENGINE       N/S                 default 120/60
    BHARATLCA_RATE_AUTH         N/S                 default 20/60
    BHARATLCA_CALC_SLOTS        N                   heavy calculations at once per copy, default 2 (0 = no limit)
    BHARATLCA_CALC_PER_CLIENT   N                   of which one address may hold, default 1 (0 = no limit)
    BHARATLCA_CALC_WAIT         seconds             how long a calculation waits for a slot, default 20
    BHARATLCA_DB_AT_ONCE        N                   explorer requests of one address at once, default 3 (0 = off)
    BHARATLCA_DB_WAIT           seconds             how long one of them waits for its turn, default 10
    BHARATLCA_PROXY_HOPS        0, 1, 2 ...         how many proxies in front of the app add to X-Forwarded-For;
                                                    default 0 = trust no forwarding header

Assumptions:
  A-DEP-01  Limits per client address and sliding window: 30 queries a minute on the SQL console, 300 other
            database-explorer requests a minute (the public landing page's GET /showcase counts here too), 120
            calculations a minute (assess, compare, map, battery, insights, data-gap ranking; one visit to the
            Scenarios page alone asks for 34, and how many run at once is capped separately, A-DEP-10). A person clicking
            through the app stays well below these; a script does not. Every address behind one shared network (a
            campus or office NAT) shares the same budget, which is why the numbers are generous and can be changed
            by environment, or from the app by an admin as requests per minute (A-AUTH-09). New accounts, guest
            sessions and Google sign-ins share a fourth budget of 20 a minute per address (environment only).
            An IPv6 address counts by its /64 network, the block one home or cloud machine usually gets; an IPv4
            address (also one written as ::ffff:a.b.c.d) counts on its own. The sign-in limit uses the same key.
  A-DEP-02  The counts live in the memory of one running copy of the API. A serverless host runs several copies
            and starts new ones at will, so the limit holds per copy, not across the whole site; a restart
            forgets them. That is enough to stop one visitor from tying up a copy, not a guarantee across copies.
  A-DEP-03  The client address is the connection's peer unless BHARATLCA_PROXY_HOPS says how many proxies stand in
            front of the app; then it is that many entries from the right of X-Forwarded-For (entries further
            left can be written by the visitor and are ignored), and the scheme comes from X-Forwarded-Proto. The
            same address and scheme are passed on to the rest of the API, so the sign-in limit (A-AUTH-02) and the
            Secure flag of the session cookie (A-AUTH-06) see the visitor, not the proxy.
  A-DEP-10  Capacity: two heavy calculations at a time per running copy (BHARATLCA_CALC_SLOTS), on by default and
            also when the per-visitor limits are off. A calculation takes a fraction of a second to a few seconds
            once the data is loaded, so a waiting one usually gets its slot within the 20 s it may wait
            (BHARATLCA_CALC_WAIT); past that the answer is 429 with Retry-After 3 s. This bounds the memory and
            the processor a burst of requests can take, so the health checks, sign-in and the database explorer
            keep answering while calculations run (they do not count against the slots). One address holds at
            most one slot (BHARATLCA_CALC_PER_CLIENT); its next calculation waits for its own to finish, so one
            visitor cannot keep everyone else waiting. Waiting requests are served in the order they came, skipping
            one whose address already holds its share.
  A-DEP-12  The database explorer shares one small pool of read-only connections (db/connect.py). One address runs
            at most 3 explorer requests at once (BHARATLCA_DB_AT_ONCE, while the per-visitor limits are on); its
            further ones wait their turn, without holding a worker thread, up to 10 s (BHARATLCA_DB_WAIT) and then
            get 429. A page that asks for many charts at once still loads; one visitor's slow console queries
            cannot take every connection.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import math
import os
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field

DEFAULTS = {"query": (30, 60.0), "db": (300, 60.0), "engine": (120, 60.0), "auth": (20, 60.0)}      # A-DEP-01
ENV = {"query": "BHARATLCA_RATE_QUERY", "db": "BHARATLCA_RATE_DB", "engine": "BHARATLCA_RATE_ENGINE",
       "auth": "BHARATLCA_RATE_AUTH"}
WHAT = {"query": "the SQL query console", "db": "the database explorer",
        "engine": "calculations (assess, compare, map, battery, insights, data gaps)",
        "auth": "sign-up and guest sign-in"}
ENGINE_POSTS = {"/assess", "/compare", "/map", "/battery", "/insights"}
AUTH_POSTS = {"/auth/register", "/auth/guest", "/auth/google"}
ENGINE_GETS = {"/quality/gaps", "/quality/gaps.csv"}
MAX_KEYS = 50_000                       # tracked (budget, address) pairs before old ones are swept out
OFF = {"0", "off", "false", "no"}


def parse_rate(text: str) -> tuple[int, float]:
    """'30/60' -> (30, 60.0): N requests per S seconds. Raises ValueError on anything else."""
    n, _, s = text.strip().partition("/")
    count, seconds = int(n), float(s)
    if count < 1 or not seconds > 0 or not math.isfinite(seconds):
        raise ValueError(f"rate {text!r}: want N/S with N >= 1 and S > 0, e.g. 30/60")
    return count, seconds


SETTING_KEYS = {"query": "limits.query_per_min", "db": "limits.db_per_min", "engine": "limits.calc_per_min"}


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    limits: dict[str, tuple[int, float]] = field(default_factory=lambda: dict(DEFAULTS))
    proxy_hops: int = 0
    use_settings: bool = False                  # the app's own limiter reads the admin's settings (from_env)

    def effective(self, stored: dict | None) -> dict[str, tuple[int, float]]:
        """The budgets in force: a stored per-minute setting replaces the environment's N/S for its budget."""
        if not stored:
            return self.limits
        out = dict(self.limits)
        for b, key in SETTING_KEYS.items():
            v = stored.get(key)
            if isinstance(v, int) and not isinstance(v, bool) and v >= 1:
                out[b] = (v, 60.0)
        return out

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Config:
        env = os.environ if env is None else env
        flag = env.get("BHARATLCA_RATE_LIMIT", "").strip().lower()
        # Under pytest the suite fires hundreds of requests from one test client; it is on only when asked for.
        enabled = flag not in OFF if flag else "pytest" not in sys.modules
        limits = {k: parse_rate(env[ENV[k]]) if env.get(ENV[k], "").strip() else v for k, v in DEFAULTS.items()}
        hops = int(env.get("BHARATLCA_PROXY_HOPS", "0") or 0)
        if hops < 0:
            raise ValueError("BHARATLCA_PROXY_HOPS must be 0 or more")
        return cls(enabled, limits, hops, use_settings=True)


def bucket(method: str, path: str) -> str | None:
    """Which budget a request counts against, from its method and its path inside the API (no mount prefix)."""
    p = path.rstrip("/") or "/"
    if method == "OPTIONS":                      # CORS preflight: no work done
        return None
    if p == "/db/query" and method == "POST":
        return "query"
    if p == "/db" or p.startswith("/db/") or (p == "/showcase" and method == "GET"):
        return "db"
    if (method == "POST" and p in ENGINE_POSTS) or (method == "GET" and p in ENGINE_GETS):
        return "engine"
    if method == "POST" and p in AUTH_POSTS:
        return "auth"
    return None


def client_key(addr: str | None) -> str:
    """The key an address counts under (A-DEP-01): an IPv4 address as it is (also written ::ffff:a.b.c.d), an IPv6
    address by its /64 network, anything else (a test client's name) as given."""
    if not addr:
        return "unknown"
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return addr
    if ip.version == 6:
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def _header(scope: dict, name: bytes) -> str | None:
    vals = [v.decode("latin-1") for k, v in scope.get("headers") or () if k.lower() == name]
    return ",".join(vals) if vals else None


def forwarded_client(scope: dict, hops: int) -> tuple[str | None, str | None]:
    """(address, scheme) as reported by the trusted proxies, or (None, None). A-DEP-03."""
    if hops <= 0:
        return None, None
    addr = scheme = None
    xff = _header(scope, b"x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            addr = parts[-hops] if len(parts) >= hops else parts[0]
    proto = _header(scope, b"x-forwarded-proto")
    if proto:
        first = proto.split(",")[0].strip().lower()
        scheme = first if first in ("http", "https") else None
    return addr, scheme


CALC_SLOTS, CALC_WAIT_S, CALC_RETRY_S, CALC_PER_CLIENT = 2, 20.0, 3, 1                 # A-DEP-10
DB_AT_ONCE, DB_WAIT_S = 3, 10.0                                                         # A-DEP-12
BUSY = "The calculator is busy with other calculations. Please try again in a few seconds."
DB_BUSY = ("Too many requests to the database explorer at once from one address. Please wait a few seconds and "
           "try again.")


class _Waiter:
    __slots__ = ("fut", "granted", "key", "loop")

    def __init__(self, key: str, loop: asyncio.AbstractEventLoop):
        self.key, self.loop, self.fut, self.granted = key, loop, loop.create_future(), False


def _wake(fut: asyncio.Future) -> None:
    if not fut.done():
        fut.set_result(True)


class Capacity:
    """At most `slots` holders at once in total (0 = no total limit) and `per_client` per key (0 = none). Waiters
    queue first come, first served; one whose key already holds its share is skipped until it may take one. Waiting
    holds no worker thread. Each waiter's future belongs to its own event loop (the test clients start their own),
    and is woken with call_soon_threadsafe."""

    def __init__(self, slots: int = CALC_SLOTS, wait: float = CALC_WAIT_S, poll: float = 0.05,
                 per_client: int = 0):
        self.slots, self.wait, self.per_client = slots, wait, per_client
        self.poll = poll                              # kept for callers; waiting no longer polls
        self.busy = 0
        self.held: dict[str, int] = {}
        self._queue: deque[_Waiter] = deque()
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Capacity:
        env = os.environ if env is None else env
        slots = int(env.get("BHARATLCA_CALC_SLOTS", "").strip() or CALC_SLOTS)
        wait = float(env.get("BHARATLCA_CALC_WAIT", "").strip() or CALC_WAIT_S)
        per = int(env.get("BHARATLCA_CALC_PER_CLIENT", "").strip() or CALC_PER_CLIENT)
        if slots < 0 or per < 0 or not wait >= 0:
            raise ValueError("BHARATLCA_CALC_SLOTS, BHARATLCA_CALC_PER_CLIENT and BHARATLCA_CALC_WAIT must be 0 or "
                             "more")
        return cls(slots, wait, per_client=per)

    @property
    def off(self) -> bool:
        return self.slots <= 0 and self.per_client <= 0

    def _fits(self, key: str) -> bool:
        return ((self.slots <= 0 or self.busy < self.slots)
                and (self.per_client <= 0 or self.held.get(key, 0) < self.per_client))

    def _grant(self, key: str) -> None:
        self.busy += 1
        self.held[key] = self.held.get(key, 0) + 1

    def try_take(self, key: str = "") -> bool:
        """Take a slot now if one is free and nobody who could use it is waiting (first come, first served)."""
        if self.off:
            return True
        with self._lock:
            if self._fits(key) and not any(self._fits(w.key) for w in self._queue):
                self._grant(key)
                return True
            return False

    def _dispatch(self) -> None:
        """Hand free slots to the oldest waiters that may take one (under the lock)."""
        for w in list(self._queue):
            if self.slots > 0 and self.busy >= self.slots:
                break
            if self._fits(w.key):
                self._queue.remove(w)
                self._grant(w.key)
                w.granted = True
                w.loop.call_soon_threadsafe(_wake, w.fut)

    async def acquire(self, key: str = "") -> bool:
        """True once a slot is held (release(key) it afterwards); False when none came free in time. Cancelled
        while waiting, it leaves the line (and gives back a slot handed to it at that moment)."""
        if self.try_take(key):
            return True
        w = _Waiter(key, asyncio.get_running_loop())
        with self._lock:
            if self._fits(key) and not any(self._fits(q.key) for q in self._queue):
                self._grant(key)
                return True
            self._queue.append(w)
        try:
            await asyncio.wait_for(asyncio.shield(w.fut), self.wait)
            return True
        except TimeoutError:
            with self._lock:
                if w.granted:
                    return True
                self._queue.remove(w)
            return False
        except asyncio.CancelledError:
            with self._lock:
                if not w.granted:
                    self._queue.remove(w)
                    raise
            self.release(key)
            raise

    def release(self, key: str = "") -> None:
        if self.off:
            return
        with self._lock:
            self.busy = max(self.busy - 1, 0)
            n = self.held.get(key, 0) - 1
            if n > 0:
                self.held[key] = n
            else:
                self.held.pop(key, None)
            self._dispatch()


def heavy(method: str, path: str) -> bool:
    """A calculation that takes a capacity slot (A-DEP-10): the engine POSTs, not the stored data-gap ranking."""
    return method == "POST" and (path.rstrip("/") or "/") in ENGINE_POSTS


class Windows:
    """Sliding-window log: the times of the requests of the last window, per (budget, address)."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.log: dict[tuple[str, str], deque[float]] = {}
        self.longest = 0.0                       # longest window in use: older entries are never needed

    def hit(self, key: tuple[str, str], limit: int, window: float) -> float:
        """Count one request. Returns 0 when allowed, else the seconds until the next one would be."""
        now = self.clock()
        self.longest = max(self.longest, window)
        q = self.log.get(key)
        if q is None:
            if len(self.log) >= MAX_KEYS:
                self.sweep(now)
            q = self.log[key] = deque()
        while q and q[0] <= now - window:
            q.popleft()
        if len(q) >= limit:
            return max(q[0] + window - now, 0.001)
        q.append(now)
        return 0.0

    def sweep(self, now: float) -> None:
        for k in [k for k, q in self.log.items() if not q or q[-1] <= now - self.longest]:
            del self.log[k]
        if len(self.log) >= MAX_KEYS:            # still full: forget the least recently active half
            for k in sorted(self.log, key=lambda k: self.log[k][-1])[: len(self.log) // 2]:
                del self.log[k]


def _per(window: float) -> str:
    if window == 60:
        return "a minute"
    if window == 3600:
        return "an hour"
    return f"every {window:g} seconds"


class RateLimit:
    """ASGI middleware: proxy address and scheme (A-DEP-03), then the four budgets (A-DEP-01) and the waiting lines (A-DEP-10, A-DEP-12)."""

    def __init__(self, app, config: Config | None = None, capacity: Capacity | None = None,
                 explorer: Capacity | None = None):
        self.app = app
        self.config = config or Config.from_env()
        self.capacity = capacity or Capacity.from_env()
        if explorer is None:                                                            # A-DEP-12
            at_once = int(os.environ.get("BHARATLCA_DB_AT_ONCE", "").strip() or DB_AT_ONCE)
            wait = float(os.environ.get("BHARATLCA_DB_WAIT", "").strip() or DB_WAIT_S)
            if at_once < 0 or not wait >= 0:
                raise ValueError("BHARATLCA_DB_AT_ONCE and BHARATLCA_DB_WAIT must be 0 or more")
            explorer = Capacity(0, wait, per_client=at_once)
        self.explorer = explorer
        self.windows = Windows()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cfg = self.config
        addr, scheme = forwarded_client(scope, cfg.proxy_hops)
        if addr or scheme:
            scope = dict(scope)
            if addr:
                port = (scope.get("client") or (None, 0))[1]
                scope["client"] = (addr, port)
            if scheme:
                scope["scheme"] = scheme
        path, root = scope.get("path", ""), scope.get("root_path", "")
        if root and path.startswith(root):               # mounted under /api (api/hosted.py, api/offline.py)
            path = path[len(root):]
        method = scope.get("method", "GET")
        client = scope.get("client")
        who = client_key(client[0] if client else None)
        b = bucket(method, path) if cfg.enabled else None
        if b:
            limit, window = (await self._limits())[b]
            wait = self.windows.hit((b, who), limit, window)
            if wait:
                await self._refuse(send, b, limit, window, wait)
                return
        if heavy(method, path):
            gate, refuse = self.capacity, self._busy                                   # A-DEP-10
        elif b in ("query", "db"):
            gate, refuse = self.explorer, self._db_busy                                # A-DEP-12
        else:
            await self.app(scope, receive, send)
            return
        if gate.try_take(who):
            got = True
        else:
            got, receive = await self._wait_in_line(gate, who, receive)
            if got is None:                       # the visitor has gone: nothing to answer
                return
        if not got:
            await refuse(send)
            return
        try:
            await self.app(scope, receive, send)
        finally:
            gate.release(who)

    @staticmethod
    async def _wait_in_line(gate: Capacity, who: str, receive):
        """Wait for a slot while watching the connection: (True, receive) with a slot, (False, receive) when none
        came in time, (None, receive) when the visitor went away meanwhile. Messages read while waiting (the
        request body) are handed to the app first by the returned receive."""
        held: list[dict] = []
        slot = asyncio.ensure_future(gate.acquire(who))
        gone = False
        while not gone:
            peek = asyncio.ensure_future(receive())
            done, _ = await asyncio.wait({slot, peek}, return_when=asyncio.FIRST_COMPLETED)
            if peek not in done:
                peek.cancel()
            try:
                msg = await peek
            except asyncio.CancelledError:
                msg = None
            if msg is not None:
                held.append(msg)
                gone = msg.get("type") == "http.disconnect"
            if slot.done():
                break
        if gone and not slot.done():
            slot.cancel()
            try:
                if await slot:
                    gate.release(who)
            except asyncio.CancelledError:
                pass
            return None, receive
        got = slot.result()
        if gone and got:
            gate.release(who)
            return None, receive

        async def replay():
            return held.pop(0) if held else await receive()
        return got, replay
    async def _limits(self) -> dict[str, tuple[int, float]]:
        if not self.config.use_settings:
            return self.config.limits
        from api import settings
        stored = settings.peek_overrides()
        if stored is None:                       # the cache ran out: read once, off the event loop
            from starlette.concurrency import run_in_threadpool
            stored = await run_in_threadpool(settings.overrides)
        return self.config.effective(stored)

    @staticmethod
    async def _db_busy(send) -> None:
        from api.errors import envelope
        body = json.dumps(envelope(429, DB_BUSY, "too_many_requests", retry_after=CALC_RETRY_S)).encode()
        await send({"type": "http.response.start", "status": 429,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"retry-after", str(CALC_RETRY_S).encode())]})
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _busy(send) -> None:
        from api.errors import envelope
        body = json.dumps(envelope(429, BUSY, "too_many_requests", retry_after=CALC_RETRY_S)).encode()
        await send({"type": "http.response.start", "status": 429,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"retry-after", str(CALC_RETRY_S).encode())]})
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _refuse(send, b: str, limit: int, window: float, wait: float) -> None:
        secs = max(1, math.ceil(wait))
        from api.errors import envelope  # the API's one error shape (api/errors.py)
        body = json.dumps(envelope(429, f"Too many requests to {WHAT[b]}: at most {limit} {_per(window)} from one "
                                        f"address. Please wait {secs} s and try again.",
                                   "too_many_requests", retry_after=secs)).encode()
        await send({"type": "http.response.start", "status": 429,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"retry-after", str(secs).encode())]})
        await send({"type": "http.response.body", "body": body})
