"""Request limits per visitor for a public deployment (docs/deploy.md), and the visitor's real address behind a proxy.

One ASGI middleware, registered on the API in api/main.py. It counts requests per client address in three budgets
and answers 429 with a Retry-After header and a plain JSON `detail` once a budget is used up:

    query    POST /db/query                     the SQL console: each query may run for up to 5 s (A-DB-03)
    db       every other /db/... request        the database explorer: browse, search, charts, downloads;
             and GET /showcase                  also the public landing page's data (api/main.py, A-AUTH-07)
    engine   POST /assess /compare /map /battery /insights, GET /quality/gaps(.csv)
                                                 calculations: Monte Carlo runs, Sobol indices

Everything else (reading releases, provenance, documents, sign-in) is not counted here; sign-in has its own limit
on failed tries (api/auth.py, A-AUTH-02). /showcase answers from a 5-minute cache, but it is the one data route that
needs no session, so it shares the explorer's budget.

Settings (environment, read when the app starts):
    BHARATLCA_RATE_LIMIT        off | on            default on; under pytest default off (tests/test_ratelimit.py
                                                    switches it on explicitly)
    BHARATLCA_RATE_QUERY        N/S                 N requests per S seconds per address, default 30/60
    BHARATLCA_RATE_DB           N/S                 default 300/60
    BHARATLCA_RATE_ENGINE       N/S                 default 30/60
    BHARATLCA_PROXY_HOPS        0, 1, 2 ...         how many proxies in front of the app add to X-Forwarded-For;
                                                    default 0 = trust no forwarding header

Assumptions:
  A-DEP-01  Limits per client address and sliding window: 30 queries a minute on the SQL console, 300 other
            database-explorer requests a minute (the public landing page's GET /showcase counts here too), 30
            calculations a minute (assess, compare, map, battery, insights, data-gap ranking). A person clicking
            through the app stays well below these; a script does not. Every address behind one shared network (a
            campus or office NAT) shares the same budget, which is why the numbers are generous and can be changed
            by environment.
  A-DEP-02  The counts live in the memory of one running copy of the API. A serverless host runs several copies
            and starts new ones at will, so the limit holds per copy, not across the whole site; a restart
            forgets them. That is enough to stop one visitor from tying up a copy, not a guarantee across copies.
  A-DEP-03  The client address is the connection's peer unless BHARATLCA_PROXY_HOPS says how many proxies stand in
            front of the app; then it is that many entries from the right of X-Forwarded-For (entries further
            left can be written by the visitor and are ignored), and the scheme comes from X-Forwarded-Proto. The
            same address and scheme are passed on to the rest of the API, so the sign-in limit (A-AUTH-02) and the
            Secure flag of the session cookie (A-AUTH-06) see the visitor, not the proxy.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from collections import deque
from dataclasses import dataclass, field

DEFAULTS = {"query": (30, 60.0), "db": (300, 60.0), "engine": (30, 60.0)}          # A-DEP-01
ENV = {"query": "BHARATLCA_RATE_QUERY", "db": "BHARATLCA_RATE_DB", "engine": "BHARATLCA_RATE_ENGINE"}
WHAT = {"query": "the SQL query console", "db": "the database explorer",
        "engine": "calculations (assess, compare, map, battery, insights, data gaps)"}
ENGINE_POSTS = {"/assess", "/compare", "/map", "/battery", "/insights"}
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


@dataclass(frozen=True)
class Config:
    enabled: bool = True
    limits: dict[str, tuple[int, float]] = field(default_factory=lambda: dict(DEFAULTS))
    proxy_hops: int = 0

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
        return cls(enabled, limits, hops)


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
    return None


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
    """ASGI middleware: proxy address and scheme (A-DEP-03), then the three budgets (A-DEP-01)."""

    def __init__(self, app, config: Config | None = None):
        self.app = app
        self.config = config or Config.from_env()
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
        if cfg.enabled:
            path, root = scope.get("path", ""), scope.get("root_path", "")
            if root and path.startswith(root):           # mounted under /api (api/hosted.py, api/offline.py)
                path = path[len(root):]
            b = bucket(scope.get("method", "GET"), path)
            if b:
                client = scope.get("client")
                who = client[0] if client else "unknown"
                limit, window = cfg.limits[b]
                wait = self.windows.hit((b, who), limit, window)
                if wait:
                    await self._refuse(send, b, limit, window, wait)
                    return
        await self.app(scope, receive, send)

    @staticmethod
    async def _refuse(send, b: str, limit: int, window: float, wait: float) -> None:
        secs = max(1, math.ceil(wait))
        body = json.dumps({"detail": f"Too many requests to {WHAT[b]}: at most {limit} {_per(window)} from one "
                                     f"address. Please wait {secs} s and try again.",
                           "retry_after": secs}).encode()
        await send({"type": "http.response.start", "status": 429,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"retry-after", str(secs).encode())]})
        await send({"type": "http.response.body", "body": body})
