"""Sign-in: email and password, Google, or guest; and who may write.

Accounts and sessions are kept in the local database, in schema auth (db/migrations/002_auth.sql), which the
read-only explorer login cannot see. A session is a random value in an HttpOnly cookie; the database keeps only its
SHA-256, so a copy of the table cannot be used to sign in.

Assumptions:
  A-AUTH-01  Three roles. guest (no account) and user can read everything the API serves; only admin can write
             (sign-offs, review decisions, contributions, releases, the supplier vault). Reading needs a session
             (A-AUTH-07).
  A-AUTH-02  Passwords are stored as scrypt hashes (N = 2^14, r = 8, p = 1, 16-byte random salt), at least 8
             characters long. Ten failed sign-ins from one client address within 15 minutes block further
             tries from that address for the rest of that window. Failures count per address only, never per
             email, so a visitor who knows an admin's email can only lock out their own address, never the
             owner signing in from another one; guessing one password from many addresses is slowed by
             scrypt, not blocked.
  A-AUTH-03  A session lasts 14 days for an account and 1 day for a guest. Signing out deletes it.
  A-AUTH-04  Google sign-in uses Google Identity Services: the browser receives an ID token, and the API checks it
             with Google's tokeninfo endpoint (audience = GOOGLE_CLIENT_ID, issuer Google, email verified, not
             expired). Without GOOGLE_CLIENT_ID the option is switched off. A Google account whose verified email
             matches an existing account signs into that account.
  A-AUTH-05  The first admin is made from the command line (python -m api.auth create-admin), never through the
             web: a new account from the sign-up form is always a plain user.
  A-AUTH-06  The session cookie is marked Secure (sent over https only) when the request reached the deployment
             over https: the API's own scheme, or the first X-Forwarded-Proto value or Forwarded proto= set by a
             proxy that ends TLS in front of it. BHARATLCA_COOKIE_SECURE=on|off overrides this. A visitor who
             forges the header over plain http only gets a cookie their browser will not send back over http.
  A-AUTH-07  Reading needs a session too: every API route answers 401 without one, and a guest session (one
             click, no account) is enough to read. The data stays open: the released dataset is public on Zenodo
             with its DOI. Only these answer without a session: the landing page's showcase (GET /showcase),
             the release record (GET /meta/release), the health check (GET /health) and sign-in itself (/auth/...).
             The rule is one dependency on the whole API (require_session), with that list inside it, so a new
             route is closed unless it is added to the list.

Command line:
  python -m api.auth create-admin --email you@example.org --name "Your Name"   (password read from stdin)
  python -m api.auth set-role --email you@example.org --role admin|user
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

from db.connect import connect

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "bharatlca_session"
USER_DAYS, GUEST_DAYS = 14, 1                      # A-AUTH-03
PASSWORD_MIN = 8                                   # A-AUTH-02
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}            # A-AUTH-02
FAIL_MAX, FAIL_WINDOW_S = 10, 15 * 60              # A-AUTH-02
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def google_client_id() -> str | None:
    return os.environ.get("GOOGLE_CLIENT_ID") or None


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


# a hash to check against when the email is unknown, so a wrong email takes as long as a wrong password
_DUMMY = hash_password(secrets.token_urlsafe(12))

# ---------------------------------------------------------------- failed sign-ins (in memory, per process)
_fails: dict[str, list[float]] = defaultdict(list)


def _recent(key: str) -> list[float]:
    now = time.monotonic()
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


# ---------------------------------------------------------------- sessions
def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _public(row: dict | None, role: str) -> dict:
    if row is None:
        return {"id": None, "email": None, "name": "Guest", "role": "guest", "provider": "guest", "can_write": False}
    provider = "google" if row["google_sub"] and not row["password_hash"] else "password"
    return {"id": row["id"], "email": row["email"], "name": row["name"], "role": role, "provider": provider,
            "can_write": role == "admin"}


def _start(response: Response, request: Request, user_id: int | None, role: str) -> None:
    token = secrets.token_urlsafe(32)
    days = GUEST_DAYS if role == "guest" else USER_DAYS
    with connect() as c, c.cursor() as cur:
        cur.execute("DELETE FROM auth.app_session WHERE expires_at < now()")
        cur.execute("INSERT INTO auth.app_session (token_hash, user_id, role, expires_at) "
                    "VALUES (%s, %s, %s, now() + make_interval(days => %s))", (_digest(token), user_id, role, days))
        if user_id is not None:
            cur.execute("UPDATE auth.app_user SET last_login_at = now() WHERE id = %s", (user_id,))
    response.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, samesite="lax",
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


def current(request: Request) -> dict | None:
    """The signed-in person, or None. Roles come from the account row, so a change of role applies at once."""
    token = request.cookies.get(COOKIE)
    if not token:
        auth = request.headers.get("authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else None
    if not token or len(token) > 200:
        return None
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT s.role, u.id, u.email, u.name, u.role, u.password_hash, u.google_sub
                       FROM auth.app_session s LEFT JOIN auth.app_user u ON u.id = s.user_id
                       WHERE s.token_hash = %s AND s.expires_at > now()""", (_digest(token),))
        r = cur.fetchone()
    if not r:
        return None
    if r[1] is None:
        return _public(None, "guest")
    return _public({"id": r[1], "email": r[2], "name": r[3], "password_hash": r[5], "google_sub": r[6]}, r[4])


# A-AUTH-07: what answers without a session, by (method, route path template). The template is the path inside the
# API, so the list holds when the API is mounted under /api (api/offline.py, api/hosted.py).
PUBLIC_ROUTES = frozenset({("GET", "/health"), ("GET", "/meta/release"), ("GET", "/showcase")})
PUBLIC_PREFIX = "/auth/"
NO_SESSION = "Sign in to see the data. A guest sign-in is enough to read."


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
    request.state.auth_user = who                   # require_admin reuses it: one session lookup per request
    return who


Session = Annotated[dict, Depends(require_session)]


def require_admin(request: Request) -> dict:
    """Dependency of every route that writes (A-AUTH-01)."""
    who = getattr(request.state, "auth_user", None) or current(request)
    if who is None:
        raise HTTPException(401, "sign in as an admin to make changes")
    if who["role"] != "admin":
        raise HTTPException(403, "only an admin can make changes; your account can read")
    return who


Admin = Annotated[dict, Depends(require_admin)]


# ---------------------------------------------------------------- accounts
def _row(cur, where: str, arg: Any) -> dict | None:
    cur.execute(f"SELECT id, email, name, role, password_hash, google_sub FROM auth.app_user WHERE {where}", (arg,))
    r = cur.fetchone()
    return None if r is None else dict(zip(("id", "email", "name", "role", "password_hash", "google_sub"), r))


def _email(v: Any) -> str:
    e = (v or "").strip() if isinstance(v, str) else ""
    if not EMAIL.match(e):
        raise HTTPException(422, "enter a valid email address")
    return e


def _password(v: Any) -> str:
    if not isinstance(v, str) or len(v) < PASSWORD_MIN:
        raise HTTPException(422, f"the password needs at least {PASSWORD_MIN} characters")
    if len(v) > 256:
        raise HTTPException(422, "the password is too long")
    return v


def _client(request: Request) -> str:
    return "ip:" + (request.client.host if request.client else "?")


# ---------------------------------------------------------------- routes
@router.get("/config")
def config():
    return {"google_client_id": google_client_id(), "guest": True, "sign_up": True, "password_min": PASSWORD_MIN}


@router.get("/me")
def me(request: Request):
    return {"user": current(request)}


@router.post("/register", status_code=201)
def register(request: Request, response: Response, body: Annotated[dict, Body()]):
    email, password = _email(body.get("email")), _password(body.get("password"))
    name = (body.get("name") or "").strip()[:80] if isinstance(body.get("name"), str) else ""
    name = name or email.split("@")[0]
    with connect() as c, c.cursor() as cur:
        if _row(cur, "lower(email) = lower(%s)", email):
            raise HTTPException(409, "an account with this email already exists; sign in instead")
        cur.execute("INSERT INTO auth.app_user (email, name, password_hash, role) VALUES (%s, %s, %s, 'user') "
                    "RETURNING id", (email, name, hash_password(password)))
        uid = cur.fetchone()[0]
        row = _row(cur, "id = %s", uid)
    _start(response, request, uid, "user")
    return {"user": _public(row, "user")}


@router.post("/login")
def login(request: Request, response: Response, body: Annotated[dict, Body()]):
    email = _email(body.get("email"))
    password = body.get("password") if isinstance(body.get("password"), str) else ""
    keys = (_client(request),)                   # A-AUTH-02: per address, never per email alone
    if _blocked(*keys):
        raise HTTPException(429, "too many failed sign-ins; try again in 15 minutes")
    with connect() as c, c.cursor() as cur:
        row = _row(cur, "lower(email) = lower(%s)", email)
    if not check_password(password, row["password_hash"] if row else _DUMMY) or not row:
        _failed(*keys)
        raise HTTPException(401, "wrong email or password")
    _start(response, request, row["id"], row["role"])
    return {"user": _public(row, row["role"])}


def verify_google(credential: str) -> dict:
    """Check a Google ID token with Google and return its claims (A-AUTH-04). Separate so tests can replace it."""
    url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": credential})
    try:
        with urllib.request.urlopen(url, timeout=8) as r:       # a fixed https address
            return json.load(r)
    except Exception as e:                                       # an invalid token answers 400
        raise HTTPException(401, "Google did not accept this sign-in") from e


@router.post("/google")
def google(request: Request, response: Response, body: Annotated[dict, Body()]):
    cid = google_client_id()
    if not cid:
        raise HTTPException(503, "Google sign-in is not set up on this server")
    cred = body.get("credential")
    if not isinstance(cred, str) or not cred or len(cred) > 4096:
        raise HTTPException(422, "credential is required")
    claims = verify_google(cred)
    if (claims.get("aud") != cid or claims.get("iss") not in GOOGLE_ISSUERS
            or str(claims.get("email_verified")).lower() != "true" or not claims.get("sub")
            or int(claims.get("exp", 0)) < time.time()):
        raise HTTPException(401, "Google did not accept this sign-in")
    sub, email = str(claims["sub"]), _email(claims.get("email"))
    name = (claims.get("name") or email.split("@")[0])[:80]
    with connect() as c, c.cursor() as cur:
        row = _row(cur, "google_sub = %s", sub) or _row(cur, "lower(email) = lower(%s)", email)
        if row is None:
            cur.execute("INSERT INTO auth.app_user (email, name, google_sub, role) VALUES (%s, %s, %s, 'user') "
                        "RETURNING id", (email, name, sub))
            row = _row(cur, "id = %s", cur.fetchone()[0])
        elif not row["google_sub"]:
            cur.execute("UPDATE auth.app_user SET google_sub = %s WHERE id = %s", (sub, row["id"]))
            row["google_sub"] = sub
    _start(response, request, row["id"], row["role"])
    return {"user": _public(row, row["role"])}


@router.post("/guest")
def guest(request: Request, response: Response):
    _start(response, request, None, "guest")
    return {"user": _public(None, "guest")}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        with connect() as c, c.cursor() as cur:
            cur.execute("DELETE FROM auth.app_session WHERE token_hash = %s", (_digest(token),))
    response.delete_cookie(COOKIE, path="/")
    response.status_code = 204
    return response


# ---------------------------------------------------------------- command line (A-AUTH-05)
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m api.auth")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("create-admin", help="make an admin account; the password is read from stdin")
    a.add_argument("--email", required=True)
    a.add_argument("--name", default="")
    s = sub.add_parser("set-role", help="change the role of an existing account")
    s.add_argument("--email", required=True)
    s.add_argument("--role", choices=("user", "admin"), required=True)
    args = ap.parse_args(argv)
    from db.migrate import apply
    with connect() as c:
        apply(c)
        with c.cursor() as cur:
            if args.cmd == "set-role":
                cur.execute("UPDATE auth.app_user SET role = %s WHERE lower(email) = lower(%s)", (args.role, args.email))
                if not cur.rowcount:
                    print(f"no account with email {args.email}", file=sys.stderr)
                    return 1
                print(f"{args.email} is now {args.role}")
                return 0
            password = sys.stdin.readline().rstrip("\n")
            try:
                email, password = _email(args.email), _password(password)
            except HTTPException as e:
                print(e.detail, file=sys.stderr)
                return 1
            cur.execute("""INSERT INTO auth.app_user (email, name, password_hash, role) VALUES (%s, %s, %s, 'admin')
                           ON CONFLICT (lower(email)) DO UPDATE SET password_hash = EXCLUDED.password_hash, role = 'admin'""",
                        (email, args.name or email.split("@")[0], hash_password(password)))
            print(f"admin account ready: {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
