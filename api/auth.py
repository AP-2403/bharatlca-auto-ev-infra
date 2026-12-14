"""Sign-in: email and password, Google, guest or an API token; and what each role may do.

Accounts and sessions are kept in the local database, in schema auth (db/migrations/002_auth.sql, 003_settings.sql),
which the read-only explorer login cannot see. A session is a random value in an HttpOnly cookie; the database keeps
only its SHA-256, so a copy of the table cannot be used to sign in. API tokens are kept the same way.

Assumptions:
  A-AUTH-01  Reading needs a session of any role (A-AUTH-07); what each role may change is A-AUTH-08.
  A-AUTH-02  Passwords are stored as scrypt hashes (N = 2^14, r = 8, p = 1, 16-byte random salt), at least as long
             as the site setting access.password_min (8 by default, A-AUTH-09). Ten failed sign-ins from one
             client address within 15 minutes block further tries from that address for the rest of that window.
             Failures count per address only, never per email, so a visitor who knows an admin's email can only
             lock out their own address, never the owner signing in from another one; guessing one password from
             many addresses is slowed by scrypt, not blocked. A sign-up with an email that already has an account
             counts as a failed sign-in too, so the sign-up form cannot be used to test a long list of emails; and
             sign-up, guest and Google sign-ins share a budget per address (api/ratelimit.py, A-DEP-01).
  A-AUTH-03  An account session lasts access.session_days (14 by default) and a guest session access.guest_hours
             (24 by default); the length is fixed when the session starts. Signing out deletes it. A session
             records when it started, the browser's user-agent and the client address, and when it was last used
             (updated at most once a minute). Expired sessions are removed when someone signs in, at most once
             every 10 minutes per running copy of the API, and by the admin's Maintenance action.
  A-AUTH-04  Google sign-in uses Google Identity Services: the browser receives an ID token, and the API checks it
             with Google's tokeninfo endpoint (audience = GOOGLE_CLIENT_ID, issuer Google, email verified, not
             expired). Without GOOGLE_CLIENT_ID the option is switched off. A Google account whose verified email
             matches an existing account signs into that account. Sign-up does not prove that the person owns the
             email, Google does: so the first Google sign-in to an account made with a password removes that
             password, ends the account's sessions and revokes its API tokens (event password.reset, how
             google-link); the owner can set a new password afterwards. An account already tied to another Google
             identity is refused. While new accounts are switched off (access.sign_up) Google signs in existing
             accounts only.
  A-AUTH-05  An admin is made in two ways only. From the command line (python -m api.auth create-admin), or by
             the team list: BHARATLCA_ADMIN_EMAILS, a comma-separated list of email addresses set where the API
             runs. A Google sign-in whose verified email is on the list is an admin: a new account starts as one
             (also while new accounts are switched off), and an existing account is raised to admin at that
             sign-in (event role.changed, how team-list). Only Google counts, because Google proves who owns the
             email and the sign-up form does not; a switched-off account stays switched off. While an email is on
             the list a lower role given by hand lasts until that person's next Google sign-in: take the email
             off the list to lower it for good. Every other new account, from the sign-up form or Google, starts
             with the role of access.default_role (user, which only reads, or editor), never admin; an admin
             then gives more access by hand under Settings > Accounts.
  A-AUTH-06  The session cookie is marked Secure (sent over https only) when the request reached the deployment
             over https: the API's own scheme, or the first X-Forwarded-Proto value or Forwarded proto= set by a
             proxy that ends TLS in front of it. BHARATLCA_COOKIE_SECURE=on|off overrides this. A visitor who
             forges the header over plain http only gets a cookie their browser will not send back over http.
  A-AUTH-07  Reading needs a session too: every API route answers 401 without one, and a guest session (one
             click, no account) is enough to read. The data stays open: the released dataset is public on Zenodo
             with its DOI. Only these answer without a session: the landing page's showcase (GET /showcase),
             the release record (GET /meta/release), the site banner (GET /site/banner), the health check
             (GET /health, and the readiness check GET /health/ready) and sign-in itself (/auth/...). The rule is one dependency on the whole API
             (require_session), with that list inside it, so a new route is closed unless it is added to the list.
  A-AUTH-08  Four roles, ranked guest < user < editor < admin. guest (no account) reads. user reads and keeps
             personal settings, saved queries and API tokens. editor also adds data: uploads and checks
             contribution templates and supplier-vault entries, and sees its own submissions while they wait for
             review. admin also approves or rejects submissions, publishes releases, signs off provenance, decides
             N3 review items and sends them or vault aggregates into review, sees every pending item (the N3
             review queue, its extraction runs and replays and its ready list included), and runs
             the administration pages (users, sessions, settings, events, database, maintenance). The approving
             admin must be another account than the submitter (four-eyes, A-C-02). A role change applies to open
             sessions at once (the role is read from the account on every request), and a switched-off account
             cannot sign in: its sessions and tokens stop working at once ("This account is switched off. Ask an
             admin.").
  A-AUTH-10  API tokens: "blca_" followed by 43 random URL-safe characters (32 bytes), sent as
             "Authorization: Bearer blca_...". Only the SHA-256 of a token is stored, with its first 8
             characters to tell tokens apart in lists; the token itself is shown once, when it is made. A token
             acts as its account with the account's role, but never above editor: it cannot approve, publish,
             change settings or manage users, and it cannot use the personal (/me) or administration (/admin)
             routes. It stops working when it expires, is revoked, or its account is switched off or deleted.
             Its last use is recorded at most once a minute.
  A-AUTH-11  Sign-in events are recorded in auth.event, which only admins can read (never through the explorer
             login): signing in (and failed sign-ins), signing out, new accounts, password changes and resets,
             role changes, accounts added, switched off or deleted, tokens made or revoked, setting changes and
             maintenance actions; each with the time, the account (display name and number), the client address
             and what changed. Passwords and tokens are never recorded; a failed sign-in records the email with
             its local part masked (a***@example.org), so the log does not collect other people's addresses.

Command line:
  python -m api.auth create-admin --email you@example.org --name "Your Name"   (password read from stdin)
      An email that already has an account keeps it: its password is replaced and it becomes an admin
      (events password.reset and role.changed); otherwise a new admin account is made (event user.created).
  python -m api.auth set-role --email you@example.org --role user|editor|admin
      user = Read-only access, editor = Read & write access, admin = Full access (admin); the command prints
      the new access in those words.
  Both first bring the database up to date (db/migrate.py) on DATABASE_URL, so they need the direct address of a
  hosted database, not its pooled one (docs/deploy.md); on a pooled address they say so on standard error.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb

from api import messages, settings
from api.errors import ApiError
from db.connect import connect

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "bharatlca_session"
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}            # A-AUTH-02
FAIL_MAX, FAIL_WINDOW_S = 10, 15 * 60              # A-AUTH-02
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
ROLES = ("guest", "user", "editor", "admin")       # A-AUTH-08, lowest first
ACCOUNT_ROLES = ("user", "editor", "admin")
TOKEN_PREFIX = "blca_"                             # A-AUTH-10
TOKEN_ROLE_CAP = "editor"
TOUCH_S = 60                                       # last_seen_at / last_used_at: at most once a minute

DISABLED = "This account is switched off. Ask an admin."
NO_SIGN_UP = "New accounts are switched off on this site. Ask an admin for an account."
NO_GUEST = "Guest access is switched off on this site. Sign in with an account."
NO_SESSION = "Sign in to see the data. A guest sign-in is enough to read."
GUEST_SETTINGS = "Create an account to save settings."
TOKEN_REFUSED = "An API token cannot do this. Sign in to the app instead."
READ_ONLY = settings.READ_ONLY_TEXT                # A-AUTH-13

# what auth.event records (A-AUTH-11): one name per kind of event
ACTIONS = ("sign_in.ok", "sign_in.failed", "sign_out", "account.registered", "password.changed", "password.reset",
           "role.changed", "user.created", "user.updated", "user.disabled", "user.enabled", "user.deleted",
           "session.revoked", "token.created", "token.revoked", "setting.changed", "maintenance", "data.exported")
_SECRET_KEYS = {"password", "current", "current_password", "new_password", "token", "temp_password", "secret",
                "credential", "token_hash", "password_hash"}


def google_client_id() -> str | None:
    return os.environ.get("GOOGLE_CLIENT_ID") or None


def admin_emails() -> frozenset[str]:
    """The team list (A-AUTH-05): emails whose Google sign-in is an admin. Read on every sign-in."""
    raw = os.environ.get("BHARATLCA_ADMIN_EMAILS", "")
    return frozenset(e.strip().lower() for e in raw.replace(";", ",").split(",") if "@" in e)


# ---------------------------------------------------------------- roles (A-AUTH-08)
def rank(role: str | None) -> int:
    return ROLES.index(role) if role in ROLES else -1


def at_least(role: str | None, needed: str) -> bool:
    """Whether `role` may do what `needed` may: guest < user < editor < admin."""
    return rank(role) >= rank(needed) >= 0


def cap(role: str, ceiling: str) -> str:
    return role if rank(role) <= rank(ceiling) else ceiling


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **SCRYPT)
    return "scrypt${n}${r}${p}${s}${h}".format(**SCRYPT, s=base64.b64encode(salt).decode(), h=base64.b64encode(h).decode())


def check_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, s, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(s), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


def password_min() -> int:
    return int(settings.get("access.password_min"))


# a hash to check against when the email is unknown, so a wrong email takes as long as a wrong password
_DUMMY = hash_password(secrets.token_urlsafe(12))

# ---------------------------------------------------------------- failed sign-ins (in memory, per process)
_fails: dict[str, list[float]] = defaultdict(list)


FAIL_KEYS_MAX = 20_000                             # addresses remembered before old ones are swept out


def _recent(key: str) -> list[float]:
    now = time.monotonic()
    if key not in _fails and len(_fails) >= FAIL_KEYS_MAX:
        for k in [k for k, ts in _fails.items() if not ts or now - ts[-1] >= FAIL_WINDOW_S]:
            del _fails[k]
        if len(_fails) >= FAIL_KEYS_MAX:             # still full: forget the oldest half
            for k in sorted(_fails, key=lambda k: _fails[k][-1] if _fails[k] else 0)[: len(_fails) // 2]:
                del _fails[k]
    _fails[key] = [t for t in _fails[key] if now - t < FAIL_WINDOW_S]
    return _fails[key]


def _blocked(*keys: str) -> bool:
    return any(len(_recent(k)) >= FAIL_MAX for k in keys)


def _failed(*keys: str) -> None:
    for k in keys:
        _recent(k).append(time.monotonic())


def reset_limits() -> None:
    """For tests."""
    _fails.clear()


# ---------------------------------------------------------------- events (A-AUTH-11)
def account_label(name: str | None, account_id: int | None) -> str:
    """How an account is named in the event log: display name and account number."""
    n = " ".join(name.split())[:60] if isinstance(name, str) else ""
    return f"{n or 'account'} (#{account_id})" if account_id is not None else (n or "Guest")


def signup_name(given: Any, email: str) -> str:
    """The display name of a new account (A-AUTH-14): the given name under the same rule as a renamed profile
    (1 to 80 characters, no '@', since names are public labels), else the email's local part, which has no '@'."""
    from api.account import clean_name  # api.account imports this module
    try:
        return clean_name(given)
    except HTTPException:
        return " ".join(email.split("@")[0].split())[:80] or "account"


def mask_email(email: str | None) -> str:
    """a***@example.org: enough for an admin to recognise a domain, not a list of other people's addresses."""
    e = (email or "").strip()
    local, at, domain = e.partition("@")
    if not at:
        return "***"
    return f"{local[:1]}***@{domain[:190]}"


def client_ip(request: Request | None) -> str | None:
    """The visitor's address as the API sees it (behind a trusted proxy: api/ratelimit.py, A-DEP-03)."""
    return request.client.host if request is not None and request.client else None


def log_event(conn_or_cur, actor: dict | str | None, action: str, target: str | None = None,
              detail: dict | None = None, ip: str | None = None) -> None:
    """Record one event in auth.event (A-AUTH-11), in the caller's transaction when given a cursor or connection.
    `actor` is a signed-in person (dict with id and name), a label, or None. Keys that could hold a secret are
    dropped from `detail`."""
    if isinstance(actor, dict):
        aid = actor.get("id") if isinstance(actor.get("id"), int) and not isinstance(actor.get("id"), bool) else None
        label = account_label(actor.get("name"), aid)
    else:
        aid, label = None, (actor[:200] if isinstance(actor, str) else None)
    clean = None if detail is None else {k: v for k, v in detail.items() if k not in _SECRET_KEYS}
    stmt = ("INSERT INTO auth.event (actor_id, actor_label, action, target, detail, ip) "
            "VALUES (%s, %s, %s, %s, %s, %s)")
    args = (aid, label, action[:80], None if target is None else str(target)[:300],
            None if clean is None else Jsonb(clean), ip)
    if hasattr(conn_or_cur, "cursor"):                  # a connection
        with conn_or_cur.cursor() as cur:
            cur.execute(stmt, args)
    else:
        conn_or_cur.execute(stmt, args)


# ---------------------------------------------------------------- sessions
def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _public(row: dict | None, role: str) -> dict:
    if row is None:
        return {"id": None, "email": None, "name": "Guest", "role": "guest", "provider": "guest",
                "can_write": False, "can_approve": False, "prefs": {}}
    provider = "google" if row["google_sub"] and not row["password_hash"] else "password"
    return {"id": row["id"], "email": row["email"], "name": row["name"], "role": role, "provider": provider,
            "can_write": at_least(role, "editor"), "can_approve": role == "admin",
            "prefs": row.get("prefs") or {}}


SWEEP_S = 600                                      # expired sessions are removed at most every 10 minutes
_last_sweep = 0.0


def _start(response: Response, request: Request, user_id: int | None, role: str, cur=None) -> None:
    """Begin a session and set its cookie; in the caller's transaction when given a cursor. Expired sessions are
    swept out on the way, at most once every SWEEP_S seconds per running copy (also: Maintenance, A-AUTH-03)."""
    global _last_sweep
    if cur is None:
        with connect() as c, c.transaction(), c.cursor() as own:
            return _start(response, request, user_id, role, own)
    token = secrets.token_urlsafe(32)
    vals = settings.get_all()
    seconds = int(vals["access.guest_hours"]) * 3600 if role == "guest" else int(vals["access.session_days"]) * 86400
    agent = (request.headers.get("user-agent") or "")[:300] or None
    if time.monotonic() - _last_sweep > SWEEP_S:
        _last_sweep = time.monotonic()
        cur.execute("DELETE FROM auth.app_session WHERE expires_at < now()")
    cur.execute("INSERT INTO auth.app_session (token_hash, user_id, role, expires_at, last_seen_at, user_agent, ip) "
                "VALUES (%s, %s, %s, now() + make_interval(secs => %s), now(), %s, %s)",
                (_digest(token), user_id, role, seconds, agent, client_ip(request)))
    if user_id is not None:
        cur.execute("UPDATE auth.app_user SET last_login_at = now() WHERE id = %s", (user_id,))
    response.set_cookie(COOKIE, token, max_age=seconds, httponly=True, samesite="lax",
                        secure=secure_cookie(request), path="/")


def secure_cookie(request: Request) -> bool:
    """Whether the visitor reached us over https, also behind a proxy that ends TLS (A-AUTH-06)."""
    force = os.environ.get("BHARATLCA_COOKIE_SECURE", "").strip().lower()
    if force in ("1", "on", "true", "yes", "always"):
        return True
    if force in ("0", "off", "false", "no", "never"):
        return False
    if request.url.scheme == "https":
        return True
    xfp = request.headers.get("x-forwarded-proto", "")
    if xfp.split(",")[0].strip().lower() == "https":           # "https" or "https, http" (the client-facing hop first)
        return True
    fwd = request.headers.get("forwarded", "").split(",")[0]    # RFC 7239: for=...;proto=https;host=...
    return any(p.strip().lower() == "proto=https" for p in fwd.split(";"))


_USER_COLS = "u.id, u.email, u.name, u.role, u.password_hash, u.google_sub, u.prefs, u.disabled"
_USER_KEYS = ("id", "email", "name", "role", "password_hash", "google_sub", "prefs", "disabled")


def _mark(request: Request, via: str | None, ref: Any = None) -> None:
    try:
        request.state.auth_via = via                 # "session" | "token" | None
        request.state.auth_ref = ref                 # session token hash, or token id
    except AttributeError:                           # a bare object without state (tests)
        pass


def current(request: Request) -> dict | None:
    """The signed-in person, or None. Roles come from the account row, so a change of role applies at once; a
    switched-off account is nobody (A-AUTH-08). A session comes from the cookie or from "Authorization: Bearer
    <session>"; "Bearer blca_..." is an API token (A-AUTH-10), which acts at most as an editor."""
    token = request.cookies.get(COOKIE)
    if not token:
        header = request.headers.get("authorization", "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else None
    memo = _memo(request)
    if memo is not None and token in memo:         # one lookup per request, however many checks ask
        via, ref, who = memo[token]
        _mark(request, via, ref)
        return who
    who = _lookup(request, token)
    if memo is not None:
        memo[token] = (getattr(request.state, "auth_via", None), getattr(request.state, "auth_ref", None), who)
    return who


def _memo(request: Request) -> dict | None:
    try:
        state = request.state
    except AttributeError:                           # a bare object without state (tests)
        return None
    memo = getattr(state, "auth_lookup", None)
    if memo is None:
        try:
            memo = state.auth_lookup = {}
        except AttributeError:
            return None
    return memo


def _lookup(request: Request, token: str | None) -> dict | None:
    _mark(request, None)
    if not token or len(token) > 200:
        return None
    if token.startswith(TOKEN_PREFIX):
        return _token_user(request, token)
    digest = _digest(token)
    with connect() as c, c.cursor() as cur:
        cur.execute(f"""SELECT s.last_seen_at IS NULL OR s.last_seen_at < now() - make_interval(secs => %s),
                               s.user_id IS NOT NULL, {_USER_COLS}
                        FROM auth.app_session s LEFT JOIN auth.app_user u ON u.id = s.user_id
                        WHERE s.token_hash = %s AND s.expires_at > now()""", (TOUCH_S, digest))
        r = cur.fetchone()
        if not r:
            return None
        stale, has_user, user = r[0], r[1], dict(zip(_USER_KEYS, r[2:]))
        if has_user and (user["id"] is None or user["disabled"]):
            return None
        if stale:
            cur.execute("UPDATE auth.app_session SET last_seen_at = now() WHERE token_hash = %s", (digest,))
    _mark(request, "session", digest)
    if not has_user:
        return _public(None, "guest")
    return _public(user, user["role"])


def _token_user(request: Request, token: str) -> dict | None:
    with connect() as c, c.cursor() as cur:
        cur.execute(f"""SELECT t.id, t.last_used_at IS NULL OR t.last_used_at < now() - make_interval(secs => %s),
                               {_USER_COLS}
                        FROM auth.api_token t JOIN auth.app_user u ON u.id = t.user_id
                        WHERE t.token_hash = %s AND t.revoked_at IS NULL AND t.expires_at > now()
                          AND NOT u.disabled""", (TOUCH_S, _digest(token)))
        r = cur.fetchone()
        if not r:
            return None
        if r[1]:
            cur.execute("UPDATE auth.api_token SET last_used_at = now() WHERE id = %s", (r[0],))
    user = dict(zip(_USER_KEYS, r[2:]))
    _mark(request, "token", r[0])
    return _public(user, cap(user["role"], TOKEN_ROLE_CAP))


def via_token(request: Request) -> bool:
    """Whether this request signed in with an API token (A-AUTH-10)."""
    return getattr(request.state, "auth_via", None) == "token"


def session_hash(request: Request) -> bytes | None:
    """The token hash of this request's session (to mark "this device" in a list of sessions), or None."""
    return getattr(request.state, "auth_ref", None) if getattr(request.state, "auth_via", None) == "session" else None


# A-AUTH-07: what answers without a session, by (method, route path template). The template is the path inside the
# API, so the list holds when the API is mounted under /api (api/offline.py, api/hosted.py).
PUBLIC_ROUTES = frozenset({("GET", "/health"), ("GET", "/health/ready"), ("GET", "/meta/release"), ("GET", "/showcase"),
                           ("GET", "/site/banner")})
PUBLIC_PREFIX = "/auth/"


def is_public(method: str, path: str) -> bool:
    """Whether a route (method, path template) answers without a session (A-AUTH-07)."""
    return path.startswith(PUBLIC_PREFIX) or (method, path) in PUBLIC_ROUTES


def require_session(request: Request) -> dict:
    """Dependency of the whole API (api/main.py): the signed-in person, guest included, or 401 (A-AUTH-07).
    A public route gets {} without a session lookup (the health check never touches the database); a route
    that is not found by its template (none should be) is treated as closed."""
    path = getattr(request.scope.get("route"), "path", None)
    if path is not None and is_public(request.method, path):
        return {}
    who = current(request)
    if who is None:
        raise HTTPException(401, NO_SESSION)
    request.state.auth_user = who                   # the role checks below reuse it: one lookup per request
    return who


Session = Annotated[dict, Depends(require_session)]


def _who(request: Request) -> dict | None:
    return getattr(request.state, "auth_user", None) or current(request)


def check_writable(who: dict) -> None:
    """Read-only maintenance (A-AUTH-13): 503 for everyone but admins while site.read_only is on."""
    if who.get("role") != "admin" and settings.read_only():
        raise HTTPException(503, READ_ONLY)


def require_writable(request: Request) -> dict:
    """Any session, but refused during read-only maintenance unless it is an admin's (A-AUTH-13)."""
    who = _who(request)
    if who is None:
        raise HTTPException(401, NO_SESSION)
    check_writable(who)
    return who


Writable = Annotated[dict, Depends(require_writable)]


def require_account(request: Request) -> dict:
    """Personal routes (/me/...): a signed-in account, not a guest and not an API token (A-AUTH-08, A-AUTH-10)."""
    who = _who(request)
    if who is None:
        raise HTTPException(401, "Sign in to see your account.")
    if via_token(request):
        raise ApiError(403, TOKEN_REFUSED, "token_not_allowed")
    if who.get("role") == "guest" or who.get("id") is None:
        raise ApiError(403, GUEST_SETTINGS, "guest_not_allowed")
    return who


Account = Annotated[dict, Depends(require_account)]


def require_editor(request: Request) -> dict:
    """Dependency of the routes that add data (A-AUTH-08): editor or admin; also closed during read-only
    maintenance for everyone but admins (A-AUTH-13)."""
    who = _who(request)
    if who is None:
        raise HTTPException(401, messages.SIGN_IN_TO_ADD)
    if not at_least(who.get("role"), "editor"):
        guest = who.get("role") == "guest" or who.get("id") is None
        raise ApiError(403, messages.GUEST_CANNOT_ADD if guest else messages.READ_ONLY_CANNOT_ADD,
                       "guest_not_allowed" if guest else "forbidden")
    check_writable(who)
    return who


Editor = Annotated[dict, Depends(require_editor)]


def require_admin(request: Request) -> dict:
    """Dependency of every route that approves, publishes or administers (A-AUTH-08). An API token never passes:
    it acts at most as an editor (A-AUTH-10)."""
    who = _who(request)
    if who is None:
        raise HTTPException(401, messages.SIGN_IN_AS_ADMIN)
    if via_token(request):
        raise ApiError(403, TOKEN_REFUSED, "token_not_allowed")
    if who["role"] != "admin":
        guest = who.get("role") == "guest" or who.get("id") is None
        raise ApiError(403, messages.GUEST_NOT_ADMIN if guest else messages.ADMIN_ONLY,
                       "guest_not_allowed" if guest else "forbidden")
    return who


Admin = Annotated[dict, Depends(require_admin)]


# ---------------------------------------------------------------- accounts
def _row(cur, where: str, arg: Any) -> dict | None:
    cur.execute(f"SELECT {_USER_COLS} FROM auth.app_user u WHERE {where}", (arg,))
    r = cur.fetchone()
    return None if r is None else dict(zip(_USER_KEYS, r))


def _email(v: Any) -> str:
    e = (v or "").strip() if isinstance(v, str) else ""
    if not EMAIL.match(e):
        raise ApiError(422, messages.BAD_EMAIL, "invalid_input",
                       fields=[{"path": "email", "message": messages.BAD_EMAIL}])
    return e


def _password(v: Any) -> str:
    n = password_min()
    if not isinstance(v, str) or len(v) < n:
        raise ApiError(422, messages.password_short(n), "invalid_input",
                       fields=[{"path": "password", "message": messages.password_short(n)}])
    if len(v) > 256:
        raise ApiError(422, messages.PASSWORD_TOO_LONG, "invalid_input",
                       fields=[{"path": "password", "message": messages.PASSWORD_TOO_LONG}])
    return v


def check_new_password(v: Any) -> str:
    """For other modules (password change, admin reset): the same rule as sign-up (A-AUTH-02)."""
    return _password(v)


def _client(request: Request) -> str:
    from api.ratelimit import client_key  # an IPv6 address counts by its /64 network (A-DEP-01)
    return "ip:" + client_key(request.client.host if request.client else None)


def _new_role() -> str:
    role = settings.get("access.default_role")
    return role if role in ("user", "editor") else "user"           # never admin (A-AUTH-05)


# ---------------------------------------------------------------- routes
@router.get("/config")
def config():
    vals = settings.get_all()
    return {"google_client_id": google_client_id(), "guest": bool(vals["access.guest"]),
            "sign_up": bool(vals["access.sign_up"]), "password_min": int(vals["access.password_min"]),
            "read_only": bool(vals["site.read_only"])}


@router.get("/me")
def me(request: Request):
    return {"user": current(request)}


@router.post("/register", status_code=201)
def register(request: Request, response: Response, body: Annotated[dict, Body()]):
    if not settings.get("access.sign_up"):
        raise HTTPException(403, NO_SIGN_UP)
    keys = (_client(request),)              # an email already taken counts as a failed sign-in (A-AUTH-02)
    if _blocked(*keys):
        raise ApiError(429, messages.TOO_MANY_SIGN_INS, "too_many_tries", {"Retry-After": str(FAIL_WINDOW_S)},
                       retry_after=FAIL_WINDOW_S)
    email, password = _email(body.get("email")), _password(body.get("password"))
    name = signup_name(body.get("name"), email)
    role = _new_role()
    with connect() as c, c.cursor() as cur:
        if _row(cur, "lower(email) = lower(%s)", email):
            _failed(*keys)
            raise ApiError(409, messages.EMAIL_TAKEN, "duplicate")
        cur.execute("INSERT INTO auth.app_user (email, name, password_hash, role, password_changed_at) "
                    "VALUES (%s, %s, %s, %s, now()) RETURNING id", (email, name, hash_password(password), role))
        uid = cur.fetchone()[0]
        row = _row(cur, "id = %s", uid)
        log_event(cur, row, "account.registered", account_label(name, uid), {"provider": "password", "role": role},
                  client_ip(request))
    _start(response, request, uid, role)
    return {"user": _public(row, role)}


@router.post("/login")
def login(request: Request, response: Response, body: Annotated[dict, Body()]):
    email = _email(body.get("email"))
    password = body.get("password") if isinstance(body.get("password"), str) else ""
    keys = (_client(request),)                   # A-AUTH-02: per address, never per email alone
    if _blocked(*keys):
        raise ApiError(429, messages.TOO_MANY_SIGN_INS, "too_many_tries", {"Retry-After": str(FAIL_WINDOW_S)},
                       retry_after=FAIL_WINDOW_S)
    with connect() as c, c.cursor() as cur:
        row = _row(cur, "lower(email) = lower(%s)", email)
    # every failed sign-in costs one scrypt, also for an account that only uses Google (no timing hint)
    ok = check_password(password, row["password_hash"] if row and row["password_hash"] else _DUMMY) and row is not None
    if not ok:
        _failed(*keys)
        with connect() as c:
            log_event(c, mask_email(email), "sign_in.failed", None, {"method": "password"}, client_ip(request))
        raise ApiError(401, messages.WRONG_SIGN_IN, "wrong_password")
    if row["disabled"]:                          # only told once the password is right: no account probing
        with connect() as c:
            log_event(c, row, "sign_in.failed", None, {"method": "password", "reason": "switched off"},
                      client_ip(request))
        raise HTTPException(403, DISABLED)
    with connect() as c, c.transaction(), c.cursor() as cur:      # the session and its event together
        _start(response, request, row["id"], row["role"], cur)
        log_event(cur, row, "sign_in.ok", None, {"method": "password"}, client_ip(request))
    return {"user": _public(row, row["role"])}


def verify_google(credential: str) -> dict:
    """Check a Google ID token with Google and return its claims (A-AUTH-04). Separate so tests can replace it."""
    url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": credential})
    try:
        with urllib.request.urlopen(url, timeout=8) as r:       # a fixed https address
            return json.load(r)
    except Exception as e:                                       # an invalid token answers 400
        raise HTTPException(401, messages.GOOGLE_REFUSED) from e


@router.post("/google")
def google(request: Request, response: Response, body: Annotated[dict, Body()]):
    cid = google_client_id()
    if not cid:
        raise ApiError(503, messages.GOOGLE_OFF, "not_configured")
    cred = body.get("credential")
    if not isinstance(cred, str) or not cred or len(cred) > 4096:
        raise ApiError(422, messages.GOOGLE_NO_CREDENTIAL, "invalid_input",
                       fields=[{"path": "credential", "message": "This value is required."}])
    claims = verify_google(cred)
    if (claims.get("aud") != cid or claims.get("iss") not in GOOGLE_ISSUERS
            or str(claims.get("email_verified")).lower() != "true" or not claims.get("sub")
            or int(claims.get("exp", 0)) < time.time()):
        raise HTTPException(401, messages.GOOGLE_REFUSED)
    sub, email = str(claims["sub"]), _email(claims.get("email"))
    name = signup_name(claims.get("name"), email)
    ip = client_ip(request)
    team = email.lower() in admin_emails()                           # A-AUTH-05: Google has proved this email
    with connect() as c, c.cursor() as cur:
        row = _row(cur, "google_sub = %s", sub) or _row(cur, "lower(email) = lower(%s)", email)
        if row is not None and row["google_sub"] and row["google_sub"] != sub:
            # the email's account is tied to another Google identity: never switch it over
            log_event(cur, row, "sign_in.failed", None, {"method": "google", "reason": "other google account"}, ip)
            raise ApiError(403, messages.GOOGLE_OTHER_ACCOUNT, "forbidden")
        if row is None:
            if not team and not settings.get("access.sign_up"):
                raise HTTPException(403, NO_SIGN_UP)
            role = "admin" if team else _new_role()
            cur.execute("INSERT INTO auth.app_user (email, name, google_sub, role) VALUES (%s, %s, %s, %s) "
                        "RETURNING id", (email, name, sub, role))
            row = _row(cur, "id = %s", cur.fetchone()[0])
            log_event(cur, row, "account.registered", account_label(name, row["id"]),
                      {"provider": "google", "role": role}, ip)
        elif row["disabled"]:
            log_event(cur, row, "sign_in.failed", None, {"method": "google", "reason": "switched off"}, ip)
            raise HTTPException(403, DISABLED)
        elif not row["google_sub"]:
            # First Google sign-in to an account made with a password (A-AUTH-04). Sign-up never proves the email,
            # Google does: whoever set that password may not own it. So the password, the other sessions and the
            # API tokens end here; the owner can set a new password under Password & security.
            detail: dict[str, Any] = {"how": "google-link"}
            if row["password_hash"]:
                with c.transaction():                     # all of it or nothing
                    cur.execute("UPDATE auth.app_user SET google_sub = %s, password_hash = NULL WHERE id = %s",
                                (sub, row["id"]))
                    cur.execute("DELETE FROM auth.app_session WHERE user_id = %s", (row["id"],))
                    detail["sessions_ended"] = cur.rowcount
                    cur.execute("UPDATE auth.api_token SET revoked_at = now() "
                                "WHERE user_id = %s AND revoked_at IS NULL", (row["id"],))
                    detail["tokens_revoked"] = cur.rowcount
                    log_event(cur, row, "password.reset", account_label(row["name"], row["id"]), detail, ip)
                row["password_hash"] = None
            else:
                cur.execute("UPDATE auth.app_user SET google_sub = %s WHERE id = %s", (sub, row["id"]))
            row["google_sub"] = sub
        # the account's own email decides, not the token's: an account found by its Google identity keeps its email
        if team and row["role"] != "admin" and str(row["email"]).lower() in admin_emails():
            cur.execute("UPDATE auth.app_user SET role = 'admin' WHERE id = %s", (row["id"],))
            log_event(cur, row, "role.changed", account_label(row["name"], row["id"]),
                      {"old": row["role"], "new": "admin", "how": "team-list"}, ip)
            row["role"] = "admin"
    _start(response, request, row["id"], row["role"])
    with connect() as c:
        log_event(c, row, "sign_in.ok", None, {"method": "google"}, ip)
    return {"user": _public(row, row["role"])}


@router.post("/guest")
def guest(request: Request, response: Response):
    if not settings.get("access.guest"):
        raise HTTPException(403, NO_GUEST)
    _start(response, request, None, "guest")
    return {"user": _public(None, "guest")}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with connect() as c, c.cursor() as cur:
            cur.execute("""DELETE FROM auth.app_session s WHERE s.token_hash = %s
                           RETURNING (SELECT json_build_object('id', u.id, 'name', u.name)
                                      FROM auth.app_user u WHERE u.id = s.user_id)""", (_digest(token),))
            r = cur.fetchone()
            if r and r[0]:
                log_event(cur, r[0], "sign_out", None, None, client_ip(request))
    response.delete_cookie(COOKIE, path="/")
    response.status_code = 204
    return response


# ---------------------------------------------------------------- command line (A-AUTH-05)
# What each role may do, in the words the app uses (web/src/auth/access.ts ROLES, `access`): the command line says
# the same, never the stored role names.
ACCESS = {"guest": "Guest · read-only access", "user": "Read-only access", "editor": "Read & write access",
          "admin": "Full access (admin)"}


def _fail(text: str) -> int:
    print(text, file=sys.stderr)
    return 1


def _detail(e: HTTPException) -> str:
    return str(e.detail)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m api.auth", description="Accounts from the command line.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin", help="Make an admin account, or make an existing account an admin. The "
                                            "password is read from standard input.")
    a.add_argument("--email", required=True)
    a.add_argument("--name", default="")
    s = sub.add_parser("set-role", help="Change what an existing account may do.")
    s.add_argument("--email", required=True)
    s.add_argument("--role", choices=ACCOUNT_ROLES, required=True,
                   help="user = Read-only access, editor = Read & write access, admin = Full access (admin)")
    args = ap.parse_args(argv)
    from db.connect import is_pooled, url
    from db.migrate import apply
    if is_pooled(url()):
        # both commands first bring the database up to date, which needs the direct address (docs/deploy.md)
        print("Note: DATABASE_URL goes through a connection pooler. This command also updates the database setup, "
              "so use the direct address (the host without -pooler), as in docs/deploy.md step 3.", file=sys.stderr)
    with connect() as c:
        apply(c)
        with c.cursor() as cur:
            if args.cmd == "set-role":
                row = _row(cur, "lower(email) = lower(%s)", args.email)
                if not row:
                    return _fail(f"There is no account with the email {args.email}.")
                if row["role"] == args.role:
                    print(f"{row['email']} already has {ACCESS[args.role]}.")
                    return 0
                cur.execute("UPDATE auth.app_user SET role = %s WHERE id = %s", (args.role, row["id"]))
                log_event(cur, "command line", "role.changed", account_label(row["name"], row["id"]),
                          {"old": row["role"], "new": args.role})
                print(f"{row['email']} now has {ACCESS[args.role]}.")
                return 0
            password = sys.stdin.readline().rstrip("\n")
            try:
                email, password = _email(args.email), _password(password)
            except HTTPException as e:
                return _fail(_detail(e))
            row = _row(cur, "lower(email) = lower(%s)", email)
            if row is None:
                cur.execute("""INSERT INTO auth.app_user (email, name, password_hash, role, password_changed_at)
                               VALUES (%s, %s, %s, 'admin', now()) RETURNING id, name""",
                            (email, signup_name(args.name, email), hash_password(password)))
                uid, name = cur.fetchone()
                log_event(cur, "command line", "user.created", account_label(name, uid),
                          {"role": "admin", "how": "create-admin"})
                print(f"Admin account created for {email}. It has {ACCESS['admin']}.")
                return 0
            # the email has an account already: its password is replaced and it becomes an admin
            cur.execute("UPDATE auth.app_user SET password_hash = %s, role = 'admin', password_changed_at = now() "
                        "WHERE id = %s", (hash_password(password), row["id"]))
            target = account_label(row["name"], row["id"])
            log_event(cur, "command line", "password.reset", target, {"how": "create-admin"})
            if row["role"] != "admin":
                log_event(cur, "command line", "role.changed", target, {"old": row["role"], "new": "admin"})
            print(f"An account with the email {row['email']} already existed. Its password was replaced, and it now "
                  f"has {ACCESS['admin']}.")
            if row["disabled"]:
                print("It is switched off, so it cannot sign in until an admin switches it on under Settings > "
                      "Users & roles.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
