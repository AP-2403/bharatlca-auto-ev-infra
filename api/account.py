"""Personal settings of a signed-in account: profile, password, sessions, preferences, saved queries, API tokens,
a copy of the account's own data, and deleting the account. Routes under /me.

Every route here needs an account signed in to the app (auth.Account): a guest gets 403 "Create an account to save
settings." and an API token 403 "An API token cannot do this. Sign in to the app instead." (A-AUTH-10). Changes to
the account's security (password, sessions, tokens, deleting the account) are recorded in auth.event (A-AUTH-11).

Assumptions:
  A-AUTH-14  Personal settings: a display name has 1 to 80 characters and no "@" (names are shown publicly next to
             what an account adds, A-C-03); a new account (sign-up or Google) whose given name breaks this rule
             is named after its email's local part instead. Changing a password needs the current one (an account that only signs
             in with Google may set a first password without it), signs the account out on every other device
             and revokes its API tokens. Ending the other sessions leaves API tokens working until they are revoked. Ten wrong current passwords for one account within
             15 minutes block further tries for the rest of that window. Preferences are a fixed list of keys and
             values (theme, density, rows per page, number format, time zone, start page, console row limit); a
             change is merged into what is stored and null removes a key. An account keeps at most 200 saved
             queries (each at most as long as the console accepts) and 20 active API tokens, which last 7, 30,
             90 or 365 days. Deleting the account needs the word DELETE and, for an account with a password, the
             password; it is refused for the last active admin. Its sessions, tokens and saved queries go with it;
             what it added to the database stays, labelled with its name and number. Personal settings keep
             working during read-only maintenance (A-AUTH-13): they are not part of the dataset.
"""
from __future__ import annotations

import hmac
import secrets
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from api import auth
from api.http import ts
from db.connect import connect

router = APIRouter(prefix="/me", tags=["account"])

NAME_MAX = 80
QUERIES_MAX = 200
TOKENS_MAX = 20
TOKEN_DAYS = (7, 30, 90, 365)
SESSION_ID_HEX = 12                        # what a list shows of a session: the first 6 bytes of its hash, in hex
NO_STORE = {"Cache-Control": "no-store"}

WRONG_PASSWORD = "That is not your current password."
LAST_ADMIN_SELF = "You are the last admin. Make someone else admin first."
# a wrong current password counts per account; ten within 15 minutes block more tries for that window (A-AUTH-14)
TOO_MANY_TRIES = {"detail": "Too many wrong passwords. Try again in 15 minutes.", "code": "too_many_tries",
                  "retry_after": 15 * 60}
PREFS: dict[str, tuple] = {
    "theme": ("light", "dark", "system"),
    "density": ("comfortable", "compact"),
    "page_size": (25, 50, 100, 200),
    "number_format": ("indian", "international"),
    "time_zone": ("Asia/Kolkata", "UTC", "local"),
    "start_page": ("/db", "/db/search", "/db/query", "/db/visualize", "/tools"),
}
PREF_LABELS = {"theme": "Theme", "density": "Density", "page_size": "Rows per page",
               "number_format": "Number format", "time_zone": "Time zone", "start_page": "Start page"}
QUERY_LIMIT = (10, 1000)                   # prefs.query_limit: the console's default row limit


# ---------------------------------------------------------------- shared helpers (api/admin.py uses them too)
def iso(v: Any) -> str | None:
    """A moment in the API's one form: UTC, milliseconds, Z (api/http.py ts, A-API-05)."""
    return ts(v)


def clean_name(v: Any) -> str:
    """A display name: 1 to 80 characters after trimming, no '@' (A-AUTH-14)."""
    if not isinstance(v, str):
        raise HTTPException(422, "Enter a name of 1 to 80 characters.")
    name = " ".join(v.split())
    if not 1 <= len(name) <= NAME_MAX:
        raise HTTPException(422, "Enter a name of 1 to 80 characters.")
    if "@" in name:
        raise HTTPException(422, "A name cannot contain @: names are shown publicly next to what an account adds.")
    return name


def body_object(body: Any, allowed: set[str] | None = None) -> dict:
    if not isinstance(body, dict):
        raise HTTPException(422, "Send the changes as a JSON object.")
    if allowed is not None and (extra := sorted(set(body) - allowed)):
        raise HTTPException(422, f"These cannot be changed here: {', '.join(extra)}.")
    return body


def provider(password_hash: str | None, google_sub: str | None) -> str:
    return "google" if google_sub and not password_hash else "password"


def session_id(token_hash: bytes) -> str:
    return bytes(token_hash)[:SESSION_ID_HEX // 2].hex()


def session_key(sid: str) -> bytes:
    """The hash prefix a session id stands for; 404 for anything that is not one."""
    try:
        if len(sid) == SESSION_ID_HEX:
            return bytes.fromhex(sid)
    except ValueError:
        pass
    raise HTTPException(404, "That session is not signed in any more.")


def lock_active_admins(cur) -> list[int]:
    """The active admins' account numbers, locked until the transaction ends, so two admins cannot demote, switch
    off or delete each other at the same moment and leave none (A-AUTH-12)."""
    cur.execute("SELECT id FROM auth.app_user WHERE role = 'admin' AND NOT disabled ORDER BY id FOR UPDATE")
    return [r[0] for r in cur.fetchall()]


def leaves_no_admin(cur, uid: int) -> bool:
    admins = lock_active_admins(cur)
    return uid in admins and len(admins) == 1


def _uid(who: dict) -> int:
    return int(who["id"])


def _profile(cur, uid: int) -> dict:
    cur.execute("""SELECT id, email, name, role, password_hash, google_sub, created_at, last_login_at
                   FROM auth.app_user WHERE id = %s""", (uid,))
    r = cur.fetchone()
    if r is None:                                        # deleted while this request ran
        raise HTTPException(401, "Sign in to see your account.")
    role = r[3]
    return {"id": r[0], "email": r[1], "name": r[2], "role": role, "provider": provider(r[4], r[5]),
            "created_at": iso(r[6]), "last_login_at": iso(r[7]), "has_password": r[4] is not None,
            "can_write": auth.at_least(role, "editor"), "can_approve": role == "admin"}


# ---------------------------------------------------------------- profile
@router.get("/profile")
def get_profile(who: auth.Account):
    with connect() as c, c.cursor() as cur:
        return _profile(cur, _uid(who))


@router.patch("/profile")
def patch_profile(request: Request, who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"name"})
    if "name" not in body:
        raise HTTPException(422, "Send the new name.")
    name, uid = clean_name(body["name"]), _uid(who)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT name FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))
        old = cur.fetchone()[0]
        if old != name:
            cur.execute("UPDATE auth.app_user SET name = %s WHERE id = %s", (name, uid))
            auth.log_event(cur, {"id": uid, "name": name}, "user.updated", auth.account_label(name, uid),
                           {"name": {"old": old, "new": name}, "by": "self"}, auth.client_ip(request))
        return _profile(cur, uid)


# ---------------------------------------------------------------- password
@router.post("/password", status_code=204)
def change_password(request: Request, who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"current", "new"})
    uid = _uid(who)
    key = f"pw:{uid}"                                    # wrong current passwords count per account (A-AUTH-14)
    if auth._blocked(key):
        raise HTTPException(429, TOO_MANY_TRIES, headers={"Retry-After": str(auth.FAIL_WINDOW_S)})
    new = auth.check_new_password(body.get("new"))
    current = body.get("current")
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT password_hash FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))
        stored = cur.fetchone()[0]
        if stored is not None:
            if not isinstance(current, str) or not auth.check_password(current, stored):
                auth._failed(key)
                raise HTTPException(403, {"detail": WRONG_PASSWORD, "code": "wrong_password"})
            if hmac.compare_digest(current.encode(), new.encode()):
                raise HTTPException(422, "Choose a new password that differs from the current one.")
        cur.execute("UPDATE auth.app_user SET password_hash = %s, password_changed_at = now() WHERE id = %s",
                    (auth.hash_password(new), uid))
        cur.execute("DELETE FROM auth.app_session WHERE user_id = %s AND token_hash IS DISTINCT FROM %s",
                    (uid, auth.session_hash(request)))
        ended = cur.rowcount
        # a token made from a stolen session must not outlive the change (as an admin's reset, api/admin.py)
        cur.execute("UPDATE auth.api_token SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL", (uid,))
        revoked = cur.rowcount
        auth.log_event(cur, who, "password.changed", auth.account_label(who.get("name"), uid),
                       {"first_password": stored is None, "other_sessions_ended": ended, "tokens_revoked": revoked},
                       auth.client_ip(request))
    return Response(status_code=204)


# ---------------------------------------------------------------- sessions
@router.get("/sessions")
def list_sessions(request: Request, who: auth.Account):
    mine = auth.session_hash(request)
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT token_hash, created_at, last_seen_at, expires_at, user_agent, ip FROM auth.app_session
                       WHERE user_id = %s AND expires_at > now()
                       ORDER BY coalesce(last_seen_at, created_at) DESC""", (_uid(who),))
        rows = cur.fetchall()
    return [{"id": session_id(r[0]), "current": mine is not None and bytes(r[0]) == bytes(mine),
             "created_at": iso(r[1]), "last_seen_at": iso(r[2]), "expires_at": iso(r[3]), "user_agent": r[4],
             "ip": r[5]} for r in rows]


@router.delete("/sessions/{sid}", status_code=204)
def end_session(sid: str, request: Request, who: auth.Account):
    key, uid = session_key(sid), _uid(who)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("""DELETE FROM auth.app_session WHERE user_id = %s AND substring(token_hash FROM 1 FOR %s) = %s
                       RETURNING token_hash""", (uid, len(key), key))
        gone = cur.fetchall()
        if not gone:
            raise HTTPException(404, "That session is not signed in any more.")
        mine = auth.session_hash(request)
        auth.log_event(cur, who, "session.revoked", auth.account_label(who.get("name"), uid),
                       {"session": sid, "by": "self", "this_device": any(bytes(g[0]) == bytes(mine or b"")
                                                                         for g in gone)},
                       auth.client_ip(request))
    return Response(status_code=204)


@router.post("/sessions/revoke-others")
def end_other_sessions(request: Request, who: auth.Account):
    uid = _uid(who)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("DELETE FROM auth.app_session WHERE user_id = %s AND token_hash IS DISTINCT FROM %s",
                    (uid, auth.session_hash(request)))
        n = cur.rowcount
        if n:
            auth.log_event(cur, who, "session.revoked", auth.account_label(who.get("name"), uid),
                           {"count": n, "by": "self", "others": True}, auth.client_ip(request))
    return {"revoked": n}


# ---------------------------------------------------------------- preferences
def check_prefs(values: Any) -> dict:
    """{key: value or None}; 422 for an unknown key or a value outside its choices (A-AUTH-14)."""
    if not isinstance(values, dict):
        raise HTTPException(422, "Send the settings as a JSON object.")
    out: dict[str, Any] = {}
    for k, v in values.items():
        if v is None:
            if k not in PREFS and k != "query_limit":
                raise HTTPException(422, f"There is no personal setting called {k!r}.")
            out[k] = None
        elif k == "query_limit":
            if isinstance(v, bool) or not isinstance(v, int) or not QUERY_LIMIT[0] <= v <= QUERY_LIMIT[1]:
                raise HTTPException(422, f"Default row limit: enter a whole number from {QUERY_LIMIT[0]} to "
                                         f"{QUERY_LIMIT[1]}.")
            out[k] = v
        elif k in PREFS:
            if isinstance(v, bool) or v not in PREFS[k]:
                raise HTTPException(422, f"{PREF_LABELS[k]}: choose one of "
                                         f"{', '.join(str(x) for x in PREFS[k])}.")
            out[k] = v
        else:
            raise HTTPException(422, f"There is no personal setting called {k!r}.")
    return out


def _known_prefs(stored: Any) -> dict:
    """Stored preferences without keys or values that are no longer allowed."""
    out = {}
    for k, v in (stored or {}).items() if isinstance(stored, dict) else ():
        try:
            out.update({k: x for k, x in check_prefs({k: v}).items() if x is not None})
        except HTTPException:
            continue
    return out


@router.get("/prefs")
def get_prefs(who: auth.Account):
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT prefs FROM auth.app_user WHERE id = %s", (_uid(who),))
        r = cur.fetchone()
    return _known_prefs(r[0] if r else {})


@router.put("/prefs")
def put_prefs(who: auth.Account, body: Annotated[Any, Body()] = None):
    change = check_prefs(body)
    uid = _uid(who)
    from psycopg.types.json import Jsonb
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT prefs FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))
        prefs = _known_prefs(cur.fetchone()[0])
        for k, v in change.items():
            if v is None:
                prefs.pop(k, None)
            else:
                prefs[k] = v
        cur.execute("UPDATE auth.app_user SET prefs = %s WHERE id = %s", (Jsonb(prefs), uid))
    return prefs


# ---------------------------------------------------------------- saved queries
def _query_out(r) -> dict:
    return {"id": r[0], "name": r[1], "sql": r[2], "created_at": iso(r[3]), "updated_at": iso(r[4])}


def _query_name(v: Any) -> str:
    if not isinstance(v, str) or not 1 <= len(" ".join(v.split())) <= NAME_MAX:
        raise HTTPException(422, "Give the query a name of 1 to 80 characters.")
    return " ".join(v.split())


def _query_sql(v: Any) -> str:
    from api.dbexplorer import QUERY_MAX_CHARS
    if not isinstance(v, str) or not v.strip():
        raise HTTPException(422, "Write the query to save.")
    if len(v) > QUERY_MAX_CHARS:
        raise HTTPException(422, f"The query is longer than {QUERY_MAX_CHARS:,} characters.")
    return v


DUPLICATE_QUERY = "You already have a saved query with that name."
_Q = "id, name, sql, created_at, updated_at"


@router.get("/queries")
def list_queries(who: auth.Account):
    with connect() as c, c.cursor() as cur:
        cur.execute(f"SELECT {_Q} FROM auth.saved_query WHERE user_id = %s ORDER BY lower(name), id", (_uid(who),))
        return [_query_out(r) for r in cur.fetchall()]


@router.post("/queries", status_code=201)
def save_query(who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"name", "sql"})
    name, text, uid = _query_name(body.get("name")), _query_sql(body.get("sql")), _uid(who)
    try:
        with connect() as c, c.transaction(), c.cursor() as cur:
            cur.execute("SELECT 1 FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))   # one change at a time
            cur.execute("SELECT count(*) FROM auth.saved_query WHERE user_id = %s", (uid,))
            if cur.fetchone()[0] >= QUERIES_MAX:
                raise HTTPException(409, f"You have {QUERIES_MAX} saved queries, the most allowed. Delete one first.")
            cur.execute(f"INSERT INTO auth.saved_query (user_id, name, sql) VALUES (%s, %s, %s) RETURNING {_Q}",
                        (uid, name, text))
            return _query_out(cur.fetchone())
    except psycopg.errors.UniqueViolation as e:
        raise HTTPException(409, DUPLICATE_QUERY) from e


@router.put("/queries/{query_id}")
def update_query(query_id: int, who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"name", "sql"})
    if not body:
        raise HTTPException(422, "Send a new name or query.")
    sets, args = [], []
    if "name" in body:
        sets.append("name = %s")
        args.append(_query_name(body["name"]))
    if "sql" in body:
        sets.append("sql = %s")
        args.append(_query_sql(body["sql"]))
    try:
        with connect() as c, c.transaction(), c.cursor() as cur:
            cur.execute(f"UPDATE auth.saved_query SET {', '.join(sets)}, updated_at = now() "
                        f"WHERE id = %s AND user_id = %s RETURNING {_Q}", (*args, query_id, _uid(who)))
            r = cur.fetchone()
    except psycopg.errors.UniqueViolation as e:
        raise HTTPException(409, DUPLICATE_QUERY) from e
    if r is None:
        raise HTTPException(404, "That saved query was not found.")
    return _query_out(r)


@router.delete("/queries/{query_id}", status_code=204)
def delete_query(query_id: int, who: auth.Account):
    with connect() as c, c.cursor() as cur:
        cur.execute("DELETE FROM auth.saved_query WHERE id = %s AND user_id = %s", (query_id, _uid(who)))
        if not cur.rowcount:
            raise HTTPException(404, "That saved query was not found.")
    return Response(status_code=204)


# ---------------------------------------------------------------- API tokens (A-AUTH-10)
def _token_out(r) -> dict:
    return {"id": r[0], "name": r[1], "prefix": r[2], "created_at": iso(r[3]), "expires_at": iso(r[4]),
            "last_used_at": iso(r[5]), "revoked": r[6] is not None}


_T = "id, name, prefix, created_at, expires_at, last_used_at, revoked_at"


@router.get("/tokens")
def list_tokens(who: auth.Account):
    with connect() as c, c.cursor() as cur:
        cur.execute(f"SELECT {_T} FROM auth.api_token WHERE user_id = %s ORDER BY created_at DESC, id DESC",
                    (_uid(who),))
        return [_token_out(r) for r in cur.fetchall()]


@router.post("/tokens", status_code=201)
def make_token(request: Request, who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"name", "days"})
    name = body.get("name")
    if not isinstance(name, str) or not 1 <= len(" ".join(name.split())) <= NAME_MAX:
        raise HTTPException(422, "Give the token a name of 1 to 80 characters, for example where it is used.")
    name = " ".join(name.split())
    days = body.get("days")
    if isinstance(days, bool) or days not in TOKEN_DAYS:
        raise HTTPException(422, "Choose how long the token lasts: 7, 30, 90 or 365 days.")
    uid = _uid(who)
    token = auth.TOKEN_PREFIX + secrets.token_urlsafe(32)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT 1 FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))       # one change at a time
        cur.execute("""SELECT count(*) FROM auth.api_token
                       WHERE user_id = %s AND revoked_at IS NULL AND expires_at > now()""", (uid,))
        if cur.fetchone()[0] >= TOKENS_MAX:
            raise HTTPException(409, f"You have {TOKENS_MAX} active tokens, the most allowed. Revoke one first.")
        cur.execute("""INSERT INTO auth.api_token (user_id, name, token_hash, prefix, expires_at)
                       VALUES (%s, %s, %s, %s, now() + make_interval(days => %s)) RETURNING id, expires_at""",
                    (uid, name, auth._digest(token), token[:8], days))
        tid, expires = cur.fetchone()
        auth.log_event(cur, who, "token.created", auth.account_label(who.get("name"), uid),
                       {"id": tid, "name": name, "prefix": token[:8], "days": days}, auth.client_ip(request))
    return JSONResponse({"id": tid, "name": name, "prefix": token[:8], "expires_at": iso(expires), "token": token},
                        status_code=201, headers=NO_STORE)


@router.delete("/tokens/{token_id}", status_code=204)
def revoke_token(token_id: int, request: Request, who: auth.Account):
    uid = _uid(who)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT name, prefix, revoked_at FROM auth.api_token WHERE id = %s AND user_id = %s FOR UPDATE",
                    (token_id, uid))
        r = cur.fetchone()
        if r is None:
            raise HTTPException(404, "That token was not found.")
        if r[2] is None:
            cur.execute("UPDATE auth.api_token SET revoked_at = now() WHERE id = %s", (token_id,))
            auth.log_event(cur, who, "token.revoked", auth.account_label(who.get("name"), uid),
                           {"id": token_id, "name": r[0], "prefix": r[1], "by": "self"}, auth.client_ip(request))
    return Response(status_code=204)


# ---------------------------------------------------------------- your data
@router.get("/export")
def export_mine(who: auth.Account):
    """Everything kept about this account, as one JSON file."""
    from ingestion.contribute import submitted_by
    uid = _uid(who)
    with connect() as c, c.cursor() as cur:
        profile = _profile(cur, uid)
        cur.execute("SELECT prefs FROM auth.app_user WHERE id = %s", (uid,))
        prefs = _known_prefs(cur.fetchone()[0])
        cur.execute(f"SELECT {_Q} FROM auth.saved_query WHERE user_id = %s ORDER BY lower(name), id", (uid,))
        queries = [_query_out(r) for r in cur.fetchall()]
        cur.execute(f"SELECT {_T} FROM auth.api_token WHERE user_id = %s ORDER BY created_at DESC, id DESC", (uid,))
        tokens = [_token_out(r) for r in cur.fetchall()]
        cur.execute("""SELECT created_at, last_seen_at, expires_at, user_agent, ip FROM auth.app_session
                       WHERE user_id = %s AND expires_at > now() ORDER BY created_at""", (uid,))
        sessions = [{"created_at": iso(r[0]), "last_seen_at": iso(r[1]), "expires_at": iso(r[2]),
                     "user_agent": r[3], "ip": r[4]} for r in cur.fetchall()]
        cur.execute(r"""SELECT id, template_kind, status, submitter, reviewer, release_version, created_at
                        FROM submission WHERE btrim(submitter) ~ ('\(#' || %s::bigint || '\)$') ORDER BY id""",
                    (uid,))
        subs = [{"id": r[0], "kind": r[1], "status": r[2], "reviewer": r[4], "release_version": r[5],
                 "created_at": iso(r[6])} for r in cur.fetchall() if submitted_by(r[3], uid)]
        cur.execute("SELECT now()")
        now = cur.fetchone()[0]
    out = {"exported_at": iso(now), "profile": profile, "prefs": prefs, "saved_queries": queries,
           "api_tokens": tokens, "sessions": sessions, "submissions": subs}
    return JSONResponse(out, headers={**NO_STORE,
                                      "Content-Disposition": 'attachment; filename="bharatlca-my-data.json"'})


@router.delete("", status_code=204)
def delete_me(request: Request, who: auth.Account, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"password", "confirm"})
    if body.get("confirm") != "DELETE":
        raise HTTPException(422, "Type DELETE to confirm.")
    uid = _uid(who)
    key = f"pw:{uid}"
    if auth._blocked(key):
        raise HTTPException(429, TOO_MANY_TRIES, headers={"Retry-After": str(auth.FAIL_WINDOW_S)})
    with connect() as c, c.transaction(), c.cursor() as cur:
        if leaves_no_admin(cur, uid):
            raise HTTPException(409, {"detail": LAST_ADMIN_SELF, "code": "last_admin"})
        cur.execute("SELECT password_hash, name, role FROM auth.app_user WHERE id = %s FOR UPDATE", (uid,))
        stored, name, role = cur.fetchone()
        if stored is not None:
            pw = body.get("password")
            if not isinstance(pw, str) or not auth.check_password(pw, stored):
                auth._failed(key)
                raise HTTPException(403, {"detail": WRONG_PASSWORD, "code": "wrong_password"})
        cur.execute("DELETE FROM auth.app_user WHERE id = %s", (uid,))
        auth.log_event(cur, {"id": uid, "name": name}, "user.deleted", auth.account_label(name, uid),
                       {"by": "self", "role": role}, auth.client_ip(request))
    resp = Response(status_code=204)
    resp.delete_cookie(auth.COOKIE, path="/")
    return resp
