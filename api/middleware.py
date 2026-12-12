"""The API's request pipeline (api/main.py adds these around every route; docs/api_conventions.md).

Outer to inner:

    RequestContext   request id (X-Request-ID), one JSON access-log line, security headers, Cache-Control: no-store
                     on anything that did not set its own
    GZip             (Starlette) bodies of 1 KB or more, when the browser accepts gzip
    CORS             (Starlette) the web app's origins
    HttpCache        ETag and Cache-Control on a short list of read-mostly answers; 304 when unchanged
    BodyLimit        413 for a request body over 64 KB, except the template uploads with their own limits
    RateLimit        (api/ratelimit.py) requests per visitor
    Guard            any error a route did not handle becomes a JSON 500 with the request id, inside CORS so the
                     browser can read it

Assumptions:
  A-API-02  Request ids: the X-Request-ID a caller sends is kept when it is 8 to 64 letters, digits or dashes;
            otherwise the API makes a 16-character hex id. It comes back in the X-Request-ID header and in every
            error body, and is on the access-log line and on any logged error.
  A-API-03  Caching: GET /showcase and /meta/release may be kept 5 minutes by anyone (public, max-age=300),
            GET /site/banner 30 seconds (an admin's change shows within the settings cache, A-AUTH-09): these three
            answer without a session (A-AUTH-07). GET /states and /sources need a session, so only the visitor's
            own browser keeps them (private, max-age=300): a shared cache must never hand them to someone who is
            not signed in. GET /db/info, /db/schema, /db/query/examples and /contribute/options are kept 60
            seconds, also by the visitor's own browser only (private). Each carries a weak ETag (a hash of the body), and a
            request that sends it back in If-None-Match gets 304 with no body. A route that
            sets no-store itself keeps it (GET /showcase does when a part could not be read, so a partial answer
            is never kept for five minutes). Every other answer is Cache-Control: no-store, so a shared cache never keeps a signed-in person's data.
  A-API-04  Request bodies: at most 64 KB (413 "The request is too large."), checked on the declared length and
            again while the body is read. The template routes (POST /contribute, /contribute/json,
            /contribute/check) keep their own limits of 2 MB JSON and 5 MB files (A-C-04).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import time
import uuid

from starlette.requests import ClientDisconnect

from api import errors

access_log = logging.getLogger("bharatlca.access")
log = logging.getLogger("bharatlca.api")

BODY_LIMIT = 64 * 1024                                                   # A-API-04
BODY_LIMIT_EXEMPT = {"/contribute", "/contribute/json", "/contribute/check"}
PUBLIC_300 = "public, max-age=300"
CACHE_POLICY = {                                                         # A-API-03: GET path -> Cache-Control
    "/showcase": PUBLIC_300, "/meta/release": PUBLIC_300,                  # public routes (A-AUTH-07)
    "/states": "private, max-age=300", "/sources": "private, max-age=300",   # need a session: browser only
    "/site/banner": "public, max-age=30",
    "/db/info": "private, max-age=60", "/db/schema": "private, max-age=60",
    "/db/query/examples": "private, max-age=60", "/contribute/options": "private, max-age=60",
}
CACHE_MAX_BYTES = 2_000_000                     # never buffer more than this to hash it
DOCS_PATHS = ("/docs", "/redoc", "/docs/oauth2-redirect")
_RID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
CSP = b"default-src 'none'; frame-ancestors 'none'"


def inner_path(scope: dict) -> str:
    """The path inside the API, without the mount prefix (/api on the hosted and offline apps)."""
    path, root = scope.get("path", ""), scope.get("root_path", "")
    if root and path.startswith(root):
        path = path[len(root):]
    return path.rstrip("/") or "/"


def _header(scope: dict, name: bytes) -> str | None:
    for k, v in scope.get("headers") or ():
        if k.lower() == name:
            return v.decode("latin-1")
    return None


def _has(headers: list, name: bytes) -> bool:
    return any(k.lower() == name for k, _ in headers)


def _https(scope: dict) -> bool:
    from starlette.requests import Request

    from api.auth import secure_cookie
    try:
        return secure_cookie(Request(scope))
    except (ValueError, KeyError, UnicodeError):  # a malformed header must not break the answer
        return False


async def _send_json(send, status: int, body: dict, extra_headers: list | None = None) -> None:
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode()),
                            *(extra_headers or [])]})
    await send({"type": "http.response.body", "body": raw})


# ---------------------------------------------------------------- outermost: id, headers, access log
class RequestContext:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        given = _header(scope, b"x-request-id")
        rid = given if given and _RID.match(given) else uuid.uuid4().hex[:16]
        state = scope.setdefault("state", {})
        state["request_id"] = rid
        token = errors.request_id_var.set(rid)
        path = inner_path(scope)
        docs = path in DOCS_PATHS
        https = _https(scope)
        t0 = time.perf_counter()
        seen = {"status": 500}

        async def send_wrapped(message):
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"server"]
                headers.append((b"x-request-id", rid.encode()))
                headers.append((b"x-content-type-options", b"nosniff"))
                headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                headers.append((b"cross-origin-resource-policy", b"same-site"))
                if docs:                         # the interactive docs load their own scripts and styles
                    headers.append((b"x-frame-options", b"DENY"))
                elif not _has(headers, b"content-security-policy"):
                    headers.append((b"content-security-policy", CSP))
                if https:
                    headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                if not _has(headers, b"cache-control"):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapped)
        finally:
            errors.request_id_var.reset(token)
            _access(scope, state, path, seen["status"], (time.perf_counter() - t0) * 1000, rid)


def _access(scope: dict, state: dict, path: str, status: int, ms: float, rid: str) -> None:
    if not access_log.isEnabledFor(logging.INFO):
        return
    route = scope.get("route")
    who = state.get("auth_user") or {}
    access_log.info("request", extra={"fields": {
        "request_id": rid, "method": scope.get("method"),
        "path": getattr(route, "path", None) or path, "status": status, "ms": round(ms, 1),
        "role": who.get("role"), "user_id": who.get("id") if isinstance(who.get("id"), int) else None}})


# ---------------------------------------------------------------- ETag and Cache-Control for read-mostly answers
class HttpCache:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        policy = CACHE_POLICY.get(inner_path(scope))
        if policy is None:
            await self.app(scope, receive, send)
            return
        start: dict | None = None
        chunks: list[bytes] = []
        size = 0
        passthrough = False

        async def capture(message):
            nonlocal start, size, passthrough
            if passthrough:
                await send(message)
                return
            if message["type"] == "http.response.start":
                start = message
                if message["status"] != 200:
                    passthrough = True
                    await send(message)
                return
            if message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                size += len(chunks[-1])
                if size > CACHE_MAX_BYTES:           # too big to hash: send it as it is
                    passthrough = True
                    await send(start)
                    await send({"type": "http.response.body", "body": b"".join(chunks),
                                "more_body": message.get("more_body", False)})
                    return
                if not message.get("more_body", False):
                    await self._finish(scope, send, start, b"".join(chunks), policy)

        await self.app(scope, receive, capture)

    @staticmethod
    async def _finish(scope, send, start, body: bytes, policy: str) -> None:
        tag = 'W/"' + hashlib.sha1(body).hexdigest()[:24] + '"'
        own = [v for k, v in start.get("headers", []) if k.lower() == b"cache-control"]
        if any(b"no-store" in v.lower() for v in own):   # the route says this answer must not be kept (a partial one)
            await send(start)
            await send({"type": "http.response.body", "body": body})
            return
        headers = [(k, v) for k, v in start.get("headers", []) if k.lower() not in (b"cache-control", b"etag")]
        headers += [(b"cache-control", policy.encode()), (b"etag", tag.encode())]
        sent = _header(scope, b"if-none-match")
        if sent and (sent.strip() == "*" or tag in [t.strip() for t in sent.split(",")]):
            keep = [(k, v) for k, v in headers if k.lower() not in (b"content-length", b"content-type")]
            await send({"type": "http.response.start", "status": 304, "headers": keep})
            await send({"type": "http.response.body", "body": b""})
            return
        await send({**start, "headers": headers})
        await send({"type": "http.response.body", "body": body})


# ---------------------------------------------------------------- request body limit (A-API-04)
class BodyLimit:
    """Reads a body of up to `limit` bytes before the route sees it (small, so cheap) and answers 413 above that.
    Reading it here, not while the route parses it, keeps FastAPI from turning the refusal into a 400."""

    def __init__(self, app, limit: int = BODY_LIMIT):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS") \
                or inner_path(scope) in BODY_LIMIT_EXEMPT:
            await self.app(scope, receive, send)
            return
        declared = _header(scope, b"content-length")
        if declared and declared.strip().isdigit() and int(declared) > self.limit:
            await _send_json(send, 413, errors.envelope(413, errors.TOO_LARGE, "too_large"))
            return
        messages, total = [], 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] != "http.request":
                break                                   # the client went away: let the app see it
            total += len(message.get("body", b""))
            if total > self.limit:
                await _send_json(send, 413, errors.envelope(413, errors.TOO_LARGE, "too_large"))
                return
            if not message.get("more_body", False):
                break

        async def replay():
            return messages.pop(0) if messages else await receive()

        await self.app(scope, replay, send)


# ---------------------------------------------------------------- innermost: nothing leaves as a bare 500
class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def watch(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except ClientDisconnect:                    # the visitor left: nobody to answer
            raise
        except Exception:
            log.exception("unhandled error on %s %s (request %s)", scope.get("method"), inner_path(scope),
                          errors.request_id_var.get())
            if started:
                raise
            await _send_json(watch, 500, errors.envelope(500, errors.INTERNAL, "internal"))


# ---------------------------------------------------------------- JSON logs
class JsonFormatter(logging.Formatter):
    """One JSON object per line: ts, level, logger, msg, request_id, then the record's own fields."""

    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
               "level": record.levelname.lower(), "logger": record.name, "msg": record.getMessage()}
        rid = errors.request_id_var.get()
        if rid:
            out["request_id"] = rid
        out.update(getattr(record, "fields", None) or {})
        if record.exc_info:
            out["error"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def configure_logging() -> None:
    """JSON lines for the API's own loggers (bharatlca.*), and uvicorn's plain access log switched off in favour of
    the one line per request above. Not under pytest, where the test runner shows logs its own way."""
    if "pytest" in sys.modules or os.environ.get("BHARATLCA_LOG_FORMAT", "json").lower() == "plain":
        return
    root = logging.getLogger("bharatlca")
    if not any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        h = logging.StreamHandler(sys.stderr)
        h.setFormatter(JsonFormatter())
        root.addHandler(h)
    root.setLevel(logging.INFO)
    root.propagate = False
    logging.getLogger("uvicorn.access").disabled = True
