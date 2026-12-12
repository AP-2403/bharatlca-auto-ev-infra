"""Administration: accounts and roles, sessions, site settings, the sign-in event log, the database's own figures,
maintenance actions and full table downloads. Routes under /admin, for admins signed in to the app (auth.Admin:
403 for everyone else and for every API token, A-AUTH-10). Nothing here goes through the read-only explorer login;
the auth schema is never readable from the explorer or the SQL console.

Every change made here is recorded in auth.event (A-AUTH-11). Passwords made here (a new account without one, a
reset) are returned once, in that answer only, and stored as scrypt hashes like any other.

The public GET /site/banner lives with the settings themselves (api/settings.py).

Assumptions:
  A-AUTH-12  An admin cannot change their own role, switch off or delete their own account from the users list, or
             reset their own password there (each has its own place in the admin's personal settings), and no
             change may leave the site without an active admin: demoting, switching off or deleting the last one
             is refused ("This is the last admin. Make someone else admin first."), and so is deleting one's own
             account while being the last admin. The active admins are locked while such a change is checked, so
             two admins acting at the same moment cannot both succeed. Switching an account off ends its sessions
             and revokes its API tokens; so does a password reset, which signs the account out everywhere (a
             token made from a stolen session must not outlive the reset). A temporary password has max(16, access.password_min) random URL-safe
             characters and is shown once.
  A-AUTH-15  Administration pages: the event log is read newest first, up to 200 events a page. The database page
             reads PostgreSQL's own catalogue (version, sizes, row estimates from the last ANALYZE, connections to
             this database; a table PostgreSQL has never analysed is counted with count(*) instead); a migration
             counts as applied when the object it creates exists. Maintenance actions can be repeated safely:
             reload the calculation engine's data in this API process, clear the landing page's cached showcase,
             remove expired sessions, remove sign-in and administration log entries older than 180 days together
             with expired sessions (auth.prune_old_rows, A-DB-10; by age only, never the whole log), and refresh
             the planner's statistics (ANALYZE). The event log can leave out actions (exclude=, the same rule as
             action=: a whole action or its first part). A table download (public schema only) reads
             through the read-write login, so it includes rows the explorer hides (pending submissions); it is
             streamed as CSV of at most 200,000 rows, says in X-Truncated whether rows were left out, and is
             recorded in the event log.
"""
from __future__ import annotations

import csv
import io
import re
import secrets
from decimal import Decimal
from typing import Annotated, Any

import psycopg
from fastapi import APIRouter, Body, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg import sql
from pydantic import StringConstraints

from api import auth, settings
from api.account import NO_STORE, body_object, clean_name, iso, leaves_no_admin, provider, session_id, session_key
from db.connect import connect

router = APIRouter(prefix="/admin", tags=["admin"])

LAST_ADMIN = "This is the last admin. Make someone else admin first."
OWN_ROLE = "You cannot change your own role. Ask another admin."
OWN_SWITCH_OFF = "You cannot switch off your own account. Ask another admin."
OWN_PASSWORD = "Change your own password under Password & security."
OWN_DELETE = ("You cannot delete your own account from the users list. Delete it from your own settings, or ask "
              "another admin.")
EMAIL_TAKEN = "An account with this email already exists."
NO_USER = "That account was not found."
EVENTS_MAX = 200
SESSIONS_MAX = 1000
EXPORT_MAX_ROWS = 200_000
MAINTENANCE = {
    "refresh-engine": "Reload the calculation engine's data",
    "clear-showcase": "Clear the landing page's saved copy",
    "expire-sessions": "Remove expired sessions",
    "prune-log": "Remove old log entries",
    "update-statistics": "Update statistics",
}
LOG_KEEP_DAYS = 180                        # auth.event retention (A-DB-10); prune-log removes only what is older
EXCLUDE_MAX = 20


def _ip(request: Request) -> str | None:
    return auth.client_ip(request)


def _temp_password() -> str:
    return secrets.token_urlsafe(48)[:max(16, auth.password_min())]


# ---------------------------------------------------------------- users and roles
_U = """u.id, u.email, u.name, u.role, u.password_hash, u.google_sub, u.disabled, u.created_at, u.last_login_at,
        (SELECT count(*) FROM auth.app_session s WHERE s.user_id = u.id AND s.expires_at > now())"""


def _user_out(r) -> dict:
    return {"id": r[0], "email": r[1], "name": r[2], "role": r[3], "provider": provider(r[4], r[5]),
            "disabled": r[6], "created_at": iso(r[7]), "last_login_at": iso(r[8]), "sessions": r[9]}


def _user(cur, uid: int) -> dict:
    cur.execute(f"SELECT {_U} FROM auth.app_user u WHERE u.id = %s", (uid,))
    r = cur.fetchone()
    if r is None:
        raise HTTPException(404, NO_USER)
    return _user_out(r)


@router.get("/users")
def users(_who: auth.Admin,
          q: Annotated[str | None, Query(max_length=200, description="part of the email or name")] = None,
          role: Annotated[str | None, Query(pattern="^(user|editor|admin)$")] = None,
          status: Annotated[str | None, Query(pattern="^(active|disabled)$")] = None):
    where, args = [], []
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(u.email ILIKE %s OR u.name ILIKE %s)")
        args += [like, like]
    if role:
        where.append("u.role = %s")
        args.append(role)
    if status:
        where.append("u.disabled = %s")
        args.append(status == "disabled")
    with connect() as c, c.cursor() as cur:
        cur.execute(f"SELECT {_U} FROM auth.app_user u" + (" WHERE " + " AND ".join(where) if where else "")
                    + " ORDER BY u.id", args)
        return [_user_out(r) for r in cur.fetchall()]


@router.post("/users", status_code=201)
def add_user(request: Request, who: auth.Admin, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"email", "name", "role", "password"})
    email = auth._email(body.get("email"))
    name = clean_name(body["name"]) if body.get("name") not in (None, "") else clean_name(email.split("@")[0])
    role = body.get("role", "user")
    if role not in auth.ACCOUNT_ROLES:
        raise HTTPException(422, "Choose a role: user, editor or admin.")
    given = body.get("password")
    temp = None
    if given in (None, ""):
        temp = _temp_password()
        password = temp
    else:
        password = auth.check_new_password(given)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT 1 FROM auth.app_user WHERE lower(email) = lower(%s)", (email,))
        if cur.fetchone():
            raise HTTPException(409, {"detail": EMAIL_TAKEN, "code": "duplicate"})
        try:
            cur.execute("""INSERT INTO auth.app_user (email, name, password_hash, role, password_changed_at)
                           VALUES (%s, %s, %s, %s, now()) RETURNING id""",
                        (email, name, auth.hash_password(password), role))
        except psycopg.errors.UniqueViolation as e:
            raise HTTPException(409, {"detail": EMAIL_TAKEN, "code": "duplicate"}) from e
        uid = cur.fetchone()[0]
        auth.log_event(cur, who, "user.created", auth.account_label(name, uid),
                       {"role": role, "temporary": temp is not None}, _ip(request))
        user = _user(cur, uid)
    out = {"user": user}
    if temp is not None:
        out["temp_password"] = temp
    return JSONResponse(out, status_code=201, headers=NO_STORE)


@router.patch("/users/{user_id}")
def change_user(user_id: int, request: Request, who: auth.Admin, body: Annotated[Any, Body()] = None):
    body = body_object(body, {"role", "disabled", "name"})
    if not body:
        raise HTTPException(422, "Send what to change: role, disabled or name.")
    if "role" in body and body["role"] not in auth.ACCOUNT_ROLES:
        raise HTTPException(422, "Choose a role: user, editor or admin.")
    if "disabled" in body and not isinstance(body["disabled"], bool):
        raise HTTPException(422, "Switched off is yes or no.")
    name = clean_name(body["name"]) if "name" in body else None
    me, ip = int(who["id"]), _ip(request)
    with connect() as c, c.transaction(), c.cursor() as cur:
        only_admin = leaves_no_admin(cur, user_id)                  # locks the active admins first (A-AUTH-12)
        cur.execute("SELECT name, role, disabled FROM auth.app_user WHERE id = %s FOR UPDATE", (user_id,))
        r = cur.fetchone()
        if r is None:
            raise HTTPException(404, NO_USER)
        old_name, old_role, old_disabled = r
        role, disabled = body.get("role", old_role), body.get("disabled", old_disabled)
        if user_id == me and role != old_role:
            raise HTTPException(403, {"detail": OWN_ROLE, "code": "forbidden"})
        if user_id == me and disabled and not old_disabled:
            raise HTTPException(403, {"detail": OWN_SWITCH_OFF, "code": "forbidden"})
        if only_admin and (role != "admin" or disabled):
            raise HTTPException(409, {"detail": LAST_ADMIN, "code": "last_admin"})
        label = auth.account_label(name or old_name, user_id)
        if name is not None and name != old_name:
            cur.execute("UPDATE auth.app_user SET name = %s WHERE id = %s", (name, user_id))
            auth.log_event(cur, who, "user.updated", label, {"name": {"old": old_name, "new": name}}, ip)
        if role != old_role:
            cur.execute("UPDATE auth.app_user SET role = %s WHERE id = %s", (role, user_id))
            auth.log_event(cur, who, "role.changed", label, {"old": old_role, "new": role}, ip)
        if disabled != old_disabled:
            cur.execute("UPDATE auth.app_user SET disabled = %s WHERE id = %s", (disabled, user_id))
            detail: dict[str, Any] = {}
            if disabled:
                cur.execute("DELETE FROM auth.app_session WHERE user_id = %s", (user_id,))
                detail["sessions_ended"] = cur.rowcount
                cur.execute("UPDATE auth.api_token SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                            (user_id,))
                detail["tokens_revoked"] = cur.rowcount
            auth.log_event(cur, who, "user.disabled" if disabled else "user.enabled", label, detail or None, ip)
        return _user(cur, user_id)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, request: Request, who: auth.Admin):
    if user_id == int(who["id"]):
        raise HTTPException(403, {"detail": OWN_PASSWORD, "code": "forbidden"})
    temp = _temp_password()
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT name FROM auth.app_user WHERE id = %s FOR UPDATE", (user_id,))
        r = cur.fetchone()
        if r is None:
            raise HTTPException(404, NO_USER)
        cur.execute("UPDATE auth.app_user SET password_hash = %s, password_changed_at = now() WHERE id = %s",
                    (auth.hash_password(temp), user_id))
        cur.execute("DELETE FROM auth.app_session WHERE user_id = %s", (user_id,))
        ended = cur.rowcount
        cur.execute("UPDATE auth.api_token SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
                    (user_id,))
        revoked = cur.rowcount
        auth.log_event(cur, who, "password.reset", auth.account_label(r[0], user_id),
                       {"sessions_ended": ended, "tokens_revoked": revoked}, _ip(request))
    return JSONResponse({"temp_password": temp}, headers=NO_STORE)


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, request: Request, who: auth.Admin):
    if user_id == int(who["id"]):
        raise HTTPException(403, {"detail": OWN_DELETE, "code": "forbidden"})
    with connect() as c, c.transaction(), c.cursor() as cur:
        only_admin = leaves_no_admin(cur, user_id)
        cur.execute("SELECT name, role FROM auth.app_user WHERE id = %s FOR UPDATE", (user_id,))
        r = cur.fetchone()
        if r is None:
            raise HTTPException(404, NO_USER)
        if only_admin:
            raise HTTPException(409, {"detail": LAST_ADMIN, "code": "last_admin"})
        cur.execute("DELETE FROM auth.app_user WHERE id = %s", (user_id,))
        auth.log_event(cur, who, "user.deleted", auth.account_label(r[0], user_id), {"role": r[1]}, _ip(request))
    return Response(status_code=204)


# ---------------------------------------------------------------- sessions
@router.get("/sessions")
def sessions(request: Request, _who: auth.Admin):
    mine = auth.session_hash(request)
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT s.token_hash, s.user_id, u.name, coalesce(u.role, s.role), s.created_at, s.last_seen_at,
                              s.expires_at, s.ip, s.user_agent
                       FROM auth.app_session s LEFT JOIN auth.app_user u ON u.id = s.user_id
                       WHERE s.expires_at > now()
                       ORDER BY coalesce(s.last_seen_at, s.created_at) DESC LIMIT %s""", (SESSIONS_MAX,))
        rows = cur.fetchall()
    return [{"id": session_id(r[0]), "user_id": r[1],
             "user_label": auth.account_label(r[2], r[1]) if r[1] is not None else "Guest", "role": r[3],
             "created_at": iso(r[4]), "last_seen_at": iso(r[5]), "expires_at": iso(r[6]), "ip": r[7],
             "user_agent": r[8], "current": mine is not None and bytes(r[0]) == bytes(mine)} for r in rows]


@router.delete("/sessions/{sid}", status_code=204)
def end_session(sid: str, request: Request, who: auth.Admin):
    key = session_key(sid)
    with connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("""DELETE FROM auth.app_session s WHERE substring(s.token_hash FROM 1 FOR %s) = %s
                       RETURNING s.user_id, (SELECT name FROM auth.app_user u WHERE u.id = s.user_id)""",
                    (len(key), key))
        gone = cur.fetchall()
        if not gone:
            raise HTTPException(404, "That session is not signed in any more.")
        for uid, name in gone:
            auth.log_event(cur, who, "session.revoked",
                           auth.account_label(name, uid) if uid is not None else "Guest", {"session": sid},
                           _ip(request))
    return Response(status_code=204)


# ---------------------------------------------------------------- site settings (api/settings.py, A-AUTH-09)
@router.get("/settings")
def get_settings(_who: auth.Admin):
    return settings.describe(fresh=True)


@router.put("/settings")
def put_settings(request: Request, who: auth.Admin, body: Annotated[Any, Body()] = None):
    if not isinstance(body, dict):
        raise HTTPException(422, "Send the settings to change as a JSON object.")
    try:
        return settings.set_many(body, who, _ip(request))
    except settings.SettingError as e:
        raise HTTPException(422, str(e)) from e


# ---------------------------------------------------------------- the event log (A-AUTH-11)
def _like_prefix(action: str) -> str:
    """LIKE pattern for the actions that start with `action` and a dot (sign_in -> sign_in.ok, sign_in.failed)."""
    return action.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"


@router.get("/events")
def events(_who: auth.Admin,
           action: Annotated[str | None, Query(max_length=80, description="an action, or its first part "
                                                                         "(sign_in matches sign_in.ok and .failed)")]
           = None,
           q: Annotated[str | None, Query(max_length=200, description="text in the account, target, address or "
                                                                     "detail")] = None,
           limit: Annotated[int, Query(ge=1, le=EVENTS_MAX)] = 50,
           offset: Annotated[int, Query(ge=0, le=10_000_000)] = 0,
           exclude: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=80)]] | None,
                              Query(max_length=EXCLUDE_MAX,
                                                      description="actions to leave out, each a whole action or its "
                                                                  "first part (repeat for more than one)")] = None):
    where, args = [], []
    if action:
        where.append("(action = %s OR action LIKE %s)")
        args += [action, _like_prefix(action)]
    for x in exclude or []:
        where.append("NOT (action = %s OR action LIKE %s)")
        args += [x, _like_prefix(x)]
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(actor_label ILIKE %s OR target ILIKE %s OR ip ILIKE %s OR detail::text ILIKE %s)")
        args += [like] * 4
    w = (" WHERE " + " AND ".join(where)) if where else ""
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT count(*) FROM auth.event" + w, args)
        total = cur.fetchone()[0]
        cur.execute("SELECT id, at, actor_label, action, target, detail, ip FROM auth.event" + w
                    + " ORDER BY at DESC, id DESC LIMIT %s OFFSET %s", (*args, limit, offset))
        rows = [{"id": r[0], "at": iso(r[1]), "actor_label": r[2], "action": r[3], "target": r[4], "detail": r[5],
                 "ip": r[6]} for r in cur.fetchall()]
    return {"total": total, "rows": rows, "actions": list(auth.ACTIONS)}


# ---------------------------------------------------------------- the database (PostgreSQL's own catalogue)
_MIGRATION_MARKERS = {                     # the object each migration creates; present = applied (A-AUTH-15)
    "001_explorer.sql": "SELECT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' "
                        "AND tablename = 'submission')",
    "002_auth.sql": "SELECT to_regclass('auth.app_session') IS NOT NULL",
    "003_settings.sql": "SELECT to_regclass('auth.event') IS NOT NULL",
    "004_upgrade.sql": "SELECT to_regprocedure('auth.prune_old_rows(integer)') IS NOT NULL",
    "005_reader_functions.sql": "SELECT to_regclass('auth.reader_open_functions') IS NOT NULL",
}


def reader_open_functions(cur) -> list[str] | None:
    """Server functions the read-only login can still run that 005_reader_functions.sql closes (empty = closed;
    None = the migration is not applied). A managed database may refuse those REVOKEs: this shows it."""
    cur.execute("SELECT to_regclass('auth.reader_open_functions') IS NOT NULL")
    if not cur.fetchone()[0]:
        return None
    cur.execute("SELECT signature FROM auth.reader_open_functions ORDER BY 1")
    return [r[0] for r in cur.fetchall()]


def _engine_cache() -> dict:
    from api import dbexplorer, service
    from api.routers import meta
    return {"model_loaded": service._model.cache_info().currsize > 0,
            "scenario_systems": service._system.cache_info().currsize,
            "explorer_catalog": bool(dbexplorer._cache),
            "showcase_cached": meta._showcase_cache is not None,
            "gap_ranking_rebuilding": service.gaps_rebuilding()}


@router.get("/database")
def database(_who: auth.Admin):
    from db.connect import READER_ROLE
    from db.migrate import MIGRATIONS
    with connect() as c, c.cursor() as cur:
        cur.execute("SELECT current_setting('server_version'), pg_database_size(current_database()), "
                    "current_setting('max_connections')::int")
        version, size, max_conn = cur.fetchone()
        cur.execute("""SELECT n.nspname, cl.relname, CASE WHEN cl.reltuples < 0 THEN NULL ELSE cl.reltuples::bigint END,
                              pg_total_relation_size(cl.oid)
                       FROM pg_class cl JOIN pg_namespace n ON n.oid = cl.relnamespace
                       WHERE cl.relkind IN ('r', 'p', 'm')
                         AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
                         AND n.nspname NOT LIKE 'pg_temp%' AND n.nspname NOT LIKE 'pg_toast_temp%'
                       ORDER BY pg_total_relation_size(cl.oid) DESC, n.nspname, cl.relname""")
        tables = [{"schema": r[0], "name": r[1], "rows_estimate": r[2], "size_bytes": r[3]} for r in cur.fetchall()]
        for t in tables:                   # never analysed (reltuples -1): count it, so the page never shows a gap
            if t["rows_estimate"] is None:
                cur.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(t["schema"], t["name"])))
                t["rows_estimate"] = cur.fetchone()[0]
        cur.execute("""SELECT count(*), count(*) FILTER (WHERE state = 'active'),
                              count(*) FILTER (WHERE usename = %s)
                       FROM pg_stat_activity WHERE datname = current_database()""", (READER_ROLE,))
        total, active, readers = cur.fetchone()
        applied = []
        for f in sorted(MIGRATIONS.glob("*.sql")):
            check = _MIGRATION_MARKERS.get(f.name)
            if check is None:
                continue
            cur.execute(check)
            if cur.fetchone()[0]:
                applied.append(f.name)
        cur.execute("""SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = %s)""", (READER_ROLE,))
        if cur.fetchone()[0]:
            cur.execute("SELECT has_schema_privilege(%s, 'public', 'USAGE'), "
                        "coalesce(has_schema_privilege(%s, 'auth', 'USAGE'), false)", (READER_ROLE, READER_ROLE))
            pub, auth_schema = cur.fetchone()
        else:
            pub, auth_schema = False, False
        open_functions = reader_open_functions(cur)
    from api.routers.meta import release
    rel = release()
    return {"postgres_version": version, "database_size_bytes": size, "tables": tables,
            "connections": {"total": total, "active": active, "explorer": readers, "max": max_conn},
            "migrations_applied": applied,
            "reader_logins": {"public": bool(pub), "auth": bool(auth_schema), "open_functions": open_functions},
            "release": {"version": rel.get("version"), "doi": rel.get("doi"), "data_hash": rel.get("data_hash")},
            "engine_cache": _engine_cache()}


# ---------------------------------------------------------------- maintenance (each safe to repeat)
@router.post("/maintenance/{action}")
def maintenance(action: str, request: Request, who: auth.Admin):
    if action not in MAINTENANCE:
        raise HTTPException(404, f"There is no maintenance action called {action[:40]!r}.")
    detail: dict[str, Any] = {"action": action}
    if action == "refresh-engine":
        from api import service
        from ingestion.contribute import refresh_engine
        refresh_engine()                            # the same caches a release clears
        text = "The calculation engine will read the data again on its next calculation."
        gaps = service.rebuild_gaps()               # in its own process: minutes of work (A-G-08)
        detail["gap_ranking"] = gaps
        if gaps == "started":
            text += " The data-gap ranking is being rebuilt in the background; this takes a few minutes."
        elif gaps == "running":
            text += " The data-gap ranking is already being rebuilt."
    elif action == "clear-showcase":
        from api.routers.meta import clear_showcase
        clear_showcase()
        text = "The landing page will be built afresh on its next visit."
    elif action == "prune-log":
        with connect() as c, c.cursor() as cur:
            cur.execute("SELECT sessions_removed, events_removed FROM auth.prune_old_rows(%s)", (LOG_KEEP_DAYS,))
            sessions_gone, events_gone = cur.fetchone()
        detail.update(removed=events_gone, sessions_removed=sessions_gone, days=LOG_KEEP_DAYS)
        text = (f"Removed {events_gone} log {'entry' if events_gone == 1 else 'entries'} older than {LOG_KEEP_DAYS} "
                f"days and {sessions_gone} expired session{'' if sessions_gone == 1 else 's'}.")
    elif action == "update-statistics":
        with connect() as c, c.transaction(), c.cursor() as cur:
            # longer than the login's own 30 s (A-DB-09); LOCAL, so the pooled connection goes back unchanged
            cur.execute("SET LOCAL statement_timeout = '10min'")
            cur.execute("ANALYZE")
        text = "The database's statistics are up to date. The row counts on this page are fresh."
    else:
        with connect() as c, c.cursor() as cur:
            cur.execute("DELETE FROM auth.app_session WHERE expires_at <= now()")
            detail["removed"] = n = cur.rowcount
        text = f"Removed {n} expired session{'' if n == 1 else 's'}."
    with connect() as c:
        auth.log_event(c, who, "maintenance", MAINTENANCE[action], detail, _ip(request))
    return {"done": True, "detail": text}


# ---------------------------------------------------------------- full table downloads
def _cell(v: Any) -> Any:
    from api.dbexplorer import _csv_cell
    if isinstance(v, Decimal):
        return str(v)                      # every digit, as stored
    return "" if v is None else _csv_cell(v)


def _filename(table: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", table)[:100] or "table"


@router.get("/export/{table}.csv")
def export_table(table: str, request: Request, who: auth.Admin):
    """One table of schema public as CSV, every column, through the read-write login (A-AUTH-15)."""
    with connect() as c, c.cursor() as cur:
        cur.execute("""SELECT cl.oid FROM pg_class cl JOIN pg_namespace n ON n.oid = cl.relnamespace
                       WHERE n.nspname = 'public' AND cl.relname = %s AND cl.relkind IN ('r', 'p')""", (table,))
        r = cur.fetchone()
        if r is None:
            raise HTTPException(404, "There is no table with that name.")
        oid = r[0]
        cur.execute("""SELECT attname FROM pg_attribute WHERE attrelid = %s AND attnum > 0 AND NOT attisdropped
                       ORDER BY attnum""", (oid,))
        cols = [x[0] for x in cur.fetchall()]
        cur.execute("""SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid
                           AND a.attnum = ANY(i.indkey)
                       WHERE i.indrelid = %s AND i.indisprimary ORDER BY array_position(i.indkey::int2[], a.attnum)""",
                    (oid,))
        pk = [x[0] for x in cur.fetchall()]
        ident = sql.Identifier("public", table)
        cur.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM {} OFFSET %s)").format(ident), (EXPORT_MAX_ROWS,))
        truncated = bool(cur.fetchone()[0])
        auth.log_event(c, who, "data.exported", f"public.{table}", {"table": table, "truncated": truncated},
                       _ip(request))
    query = sql.SQL("SELECT {} FROM {}{} LIMIT %s").format(
        sql.SQL(", ").join(sql.Identifier(x) for x in cols), ident,
        sql.SQL(" ORDER BY ") + sql.SQL(", ").join(sql.Identifier(x) for x in pk) if pk else sql.SQL(""))

    def stream():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(cols)
        with connect(autocommit=False) as conn, conn.cursor(name="admin_export") as cur:
            cur.itersize = 2000
            cur.execute(query, (EXPORT_MAX_ROWS,))
            for i, row in enumerate(cur, 1):
                w.writerow([_cell(v) for v in row])
                if i % 2000 == 0:
                    yield buf.getvalue()
                    buf.seek(0)
                    buf.truncate()
            conn.rollback()
        yield buf.getvalue()

    return StreamingResponse(stream(), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{_filename(table)}.csv"',
                                      "X-Truncated": "true" if truncated else "false",
                                      "X-Rows-Max": str(EXPORT_MAX_ROWS), **NO_STORE})
