"""Site settings an admin can change from the app: sign-in and access, console and rate limits, the site banner and
read-only maintenance.

Each setting has a fixed type, bounds or choices, a default, a label and a help text (SPECS below). Only keys that
an admin changed are stored, in auth.setting (db/migrations/003_settings.sql); everything else is its default.
Values are read through a cache of CACHE_S seconds per process (and per database), which `set_many` clears at once
in the process that made the change; other running copies of the API see a change within CACHE_S seconds.

    get(key)            the value in force
    get_all()           {key: value} for every setting
    describe()          the list the admin page shows: value, default, type, bounds or choices, label, help,
                        when and by whom it was last changed
    set_many(values, actor, ip)
                        check every value first, then store them all in one transaction (or none), and record one
                        auth.event 'setting.changed' {key, old, new} per value that changed. A value of None puts
                        the setting back to its default.

Routes: GET /site/banner (public: the landing page and sign-in page show it too, A-AUTH-07).

Assumptions:
  A-AUTH-09  Site settings are stored in the database (auth.setting) and override the defaults; a key that is not
             stored has its default. The defaults are the earlier fixed values (passwords of at least 8
             characters, account sessions of 14 days, guest sessions of 24 hours, console at most 1,000 rows and
             5 s), and for the three request limits the environment settings of api/ratelimit.py (A-DEP-01),
             written as requests per minute. Bounds: password 8 to 64 characters, account sessions 1 to 90 days,
             guest sessions 1 to 72 hours, console 10 to 1,000 rows (never above the console's own cap) and 1 to
             30 s, SQL console 1 to 600 queries a minute, other explorer requests 10 to 6,000 a minute,
             calculations 1 to 600 a minute; a self-registered or new Google account starts as user or editor,
             never admin. A stored value outside these bounds (written by hand into the table) is ignored and the
             default applies. Unknown keys are refused. When the settings cannot be read (no database, or the
             migration not yet applied) the defaults apply, and are retried after 5 s. Changes reach every
             running copy of the API within 30 s (the cache).
  A-AUTH-13  Read-only maintenance (site.read_only): while it is on, every route that adds or changes data
             (adding data, the supplier vault) answers 503 "The database is in read-only maintenance. Try again
             later." to everyone except admins, who can still approve, publish and change settings. Reading,
             signing in and signing out keep working; personal settings are left to each route (api/auth.py
             require_writable).
"""
from __future__ import annotations

import logging
import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import psycopg
from fastapi import APIRouter
from psycopg.types.json import Jsonb

from api.http import ts
from db import connect as dbc

log = logging.getLogger(__name__)

CACHE_S = 30.0                  # how long a process keeps the values it read
RETRY_S = 5.0                   # after a failed read the defaults are used this long
CONSOLE_ROWS_CAP = 1_000        # api/dbexplorer.py QUERY_MAX_ROWS: the setting can lower it, never raise it
BANNER_MAX = 280
READ_ONLY_TEXT = "The database is in read-only maintenance. Try again later."


class SettingError(ValueError):
    """A value or key that cannot be stored; the message is safe to show to the admin."""


@dataclass(frozen=True)
class Spec:
    key: str
    type: str                                   # bool | int | choice | banner
    label: str
    help: str
    group: str
    default: Any = None
    min: int | None = None
    max: int | None = None
    choices: tuple = ()
    env_default: Any = field(default=None, compare=False)       # a callable that reads the environment

    def default_value(self) -> Any:
        if self.env_default is not None:
            try:
                v = self.env_default()
            except (ValueError, TypeError):
                v = None
            if v is not None:
                return v
        return dict(self.default) if isinstance(self.default, dict) else self.default

    def public(self) -> dict:
        out: dict[str, Any] = {"key": self.key, "type": self.type, "label": self.label, "help": self.help,
                               "group": self.group, "default": self.default_value()}
        if self.type == "int":
            out["min"], out["max"] = self.min, self.max
        if self.choices:
            out["choices"] = list(self.choices)
        if self.type == "banner":
            out["max_length"] = BANNER_MAX
            out["choices"] = ["info", "warning"]
        return out


def _env_rate(bucket: str, lo: int, hi: int):
    """The environment's limit of one api/ratelimit.py budget, as requests per minute within the setting's bounds."""
    def read() -> int:
        from api import ratelimit as rl
        text = os.environ.get(rl.ENV[bucket], "").strip()
        n, s = rl.parse_rate(text) if text else rl.DEFAULTS[bucket]
        return max(lo, min(hi, round(n * 60 / s)))
    return read


SPECS: dict[str, Spec] = {s.key: s for s in (
    Spec("access.sign_up", "bool", "Allow new accounts",
         "Visitors can create their own account on the sign-in page. When off, only an admin can add accounts.",
         "access", default=True),
    Spec("access.guest", "bool", "Allow guest access",
         "Visitors can read the database without an account by choosing \"Continue as a guest\".",
         "access", default=True),
    Spec("access.default_role", "choice", "Role of new accounts",
         "What a newly created account may do: read only, or read and add data. Admin is never given this way.",
         "access", default="user", choices=("user", "editor")),
    Spec("access.password_min", "int", "Shortest password",
         "The fewest characters a new password may have.", "access", default=8, min=8, max=64),
    Spec("access.session_days", "int", "Stay signed in (days)",
         "How long an account stays signed in on one device before signing in again.",
         "access", default=14, min=1, max=90),
    Spec("access.guest_hours", "int", "Guest visit length (hours)",
         "How long a guest visit lasts before the guest is asked to sign in again.",
         "access", default=24, min=1, max=72),
    Spec("console.max_rows", "int", "Query console: most rows",
         "The most rows one query in the SQL console can return.", "limits",
         default=CONSOLE_ROWS_CAP, min=10, max=CONSOLE_ROWS_CAP),
    Spec("console.timeout_s", "int", "Query console: time limit (seconds)",
         "A query that runs longer than this is stopped.", "limits", default=5, min=1, max=30),
    Spec("limits.query_per_min", "int", "Queries per minute",
         "How many SQL console queries one address may run each minute.", "limits",
         default=30, min=1, max=600, env_default=_env_rate("query", 1, 600)),
    Spec("limits.db_per_min", "int", "Database requests per minute",
         "How many other database requests (browsing, search, charts, downloads) one address may make each minute.",
         "limits", default=300, min=10, max=6000, env_default=_env_rate("db", 10, 6000)),
    Spec("limits.calc_per_min", "int", "Calculations per minute",
         "How many calculations (assess, compare, map, battery, insights, data gaps) one address may run each "
         "minute.", "limits", default=30, min=1, max=600, env_default=_env_rate("engine", 1, 600)),
    Spec("site.banner", "banner", "Site banner",
         "A short message shown at the top of every page, for example planned maintenance.",
         "site", default={"on": False, "text": "", "tone": "info"}),
    Spec("site.read_only", "bool", "Read-only maintenance",
         "While on, nobody except admins can add or change data. Reading keeps working.", "site", default=False),
)}


# ---------------------------------------------------------------- checking values
def validate(key: str, value: Any) -> Any:
    """The value as it will be stored, or SettingError with a plain message."""
    spec = SPECS.get(key)
    if spec is None:
        raise SettingError(f"There is no setting called {key!r}.")
    if spec.type == "bool":
        if not isinstance(value, bool):
            raise SettingError(f"{spec.label}: choose on or off.")
        return value
    if spec.type == "int":
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            value = int(value)
        if isinstance(value, bool) or not isinstance(value, int) or not spec.min <= value <= spec.max:
            raise SettingError(f"{spec.label}: enter a whole number from {spec.min} to {spec.max}.")
        return value
    if spec.type == "choice":
        if value not in spec.choices:
            raise SettingError(f"{spec.label}: choose one of {', '.join(spec.choices)}.")
        return value
    if spec.type == "banner":
        if not isinstance(value, dict) or set(value) - {"on", "text", "tone"}:
            raise SettingError(f"{spec.label}: send on, text and tone.")
        out = {**spec.default, **value}
        if not isinstance(out["on"], bool):
            raise SettingError(f"{spec.label}: choose on or off.")
        if not isinstance(out["text"], str):
            raise SettingError(f"{spec.label}: the text must be words.")
        out["text"] = " ".join(out["text"].split())
        if len(out["text"]) > BANNER_MAX:
            raise SettingError(f"{spec.label}: keep the text to {BANNER_MAX} characters.")
        if out["on"] and not out["text"]:
            raise SettingError(f"{spec.label}: write the message to show, or switch the banner off.")
        if out["tone"] not in ("info", "warning"):
            raise SettingError(f"{spec.label}: the tone is info or warning.")
        return out
    raise SettingError(f"There is no setting called {key!r}.")        # pragma: no cover


# ---------------------------------------------------------------- reading, with a cache
_lock = threading.Lock()
_cache: dict[str, tuple[float, dict[str, Any], dict[str, dict]]] = {}      # url -> (until, values, stored rows)
_gen = 0          # bumped by invalidate(): a load that started before a save must not put its old values back


def invalidate() -> None:
    global _gen
    with _lock:
        _gen += 1
        _cache.clear()


def _load(url: str) -> tuple[float, dict[str, Any], dict[str, dict]]:
    values = {k: s.default_value() for k, s in SPECS.items()}
    rows: dict[str, dict] = {}
    try:
        with dbc.connect() as c, c.cursor() as cur:
            cur.execute("""SELECT s.key, s.value, s.updated_at, u.name, u.id FROM auth.setting s
                           LEFT JOIN auth.app_user u ON u.id = s.updated_by""")
            fetched = cur.fetchall()
    except psycopg.Error as e:
        log.warning("site settings could not be read, using the defaults: %s", type(e).__name__)
        return time.monotonic() + RETRY_S, values, rows
    for key, value, at, name, uid in fetched:
        if key not in SPECS:
            continue
        try:
            values[key] = validate(key, value)
        except SettingError:
            log.warning("stored setting %s is out of bounds; using its default", key)
            continue
        rows[key] = {"updated_at": ts(at),
                     "updated_by_label": f"{' '.join((name or '').split())[:60] or 'account'} (#{uid})" if uid else None}
    return time.monotonic() + CACHE_S, values, rows


def _entry(fresh: bool = False) -> tuple[float, dict[str, Any], dict[str, dict]]:
    url = dbc.url()
    with _lock:
        e = _cache.get(url)
        g = _gen
    if e is None or fresh or e[0] <= time.monotonic():
        e = _load(url)
        with _lock:
            if _gen == g:          # else a save came in while this was reading: keep the newer cache
                _cache[url] = e
    return e


def peek() -> dict[str, Any] | None:
    """The cached values if they are still fresh, else None: for code that must not wait on the database."""
    with _lock:
        e = _cache.get(dbc.url())
    return dict(e[1]) if e and e[0] > time.monotonic() else None


def overrides() -> dict[str, Any]:
    """Only the settings an admin stored: {key: value}. A key that is absent keeps its default (for the request
    limits: the environment's own N/S, A-DEP-01)."""
    _, values, rows = _entry()
    return {k: values[k] for k in rows}


def peek_overrides() -> dict[str, Any] | None:
    """overrides() from the cache if it is still fresh, else None (never waits on the database)."""
    with _lock:
        e = _cache.get(dbc.url())
    return {k: e[1][k] for k in e[2]} if e and e[0] > time.monotonic() else None


def get_all() -> dict[str, Any]:
    vals = _entry()[1]
    return {k: (dict(v) if isinstance(v, dict) else v) for k, v in vals.items()}


def get(key: str) -> Any:
    if key not in SPECS:
        raise KeyError(key)
    v = _entry()[1][key]
    return dict(v) if isinstance(v, dict) else v


def read_only() -> bool:
    return bool(get("site.read_only"))


def describe(fresh: bool = False) -> list[dict]:
    """Every setting for the admin page: [{key, value, default, type, min/max or choices, label, help, group,
    updated_at, updated_by_label}], in the order of SPECS."""
    _, values, rows = _entry(fresh)
    out = []
    for key, spec in SPECS.items():
        d = spec.public()
        d["value"] = values[key]
        d["updated_at"] = rows.get(key, {}).get("updated_at")
        d["updated_by_label"] = rows.get(key, {}).get("updated_by_label")
        out.append(d)
    return out


# ---------------------------------------------------------------- changing values
def set_many(values: dict, actor: dict | None, ip: str | None = None) -> list[dict]:
    """Check every value, then store them all in one transaction (A-AUTH-09). None resets a key to its default.
    Raises SettingError (nothing stored) when any key is unknown or any value is out of bounds."""
    if not isinstance(values, dict) or not values:
        raise SettingError("Send at least one setting to change.")
    checked: dict[str, Any] = {}
    for key, value in values.items():
        checked[key] = None if value is None and key in SPECS else validate(key, value)
    from api import auth
    uid = actor.get("id") if isinstance(actor, dict) and isinstance(actor.get("id"), int) \
        and not isinstance(actor.get("id"), bool) else None
    with dbc.connect() as c, c.transaction(), c.cursor() as cur:
        cur.execute("SELECT key, value FROM auth.setting WHERE key = ANY(%s) FOR UPDATE", (list(checked),))
        stored = dict(cur.fetchall())
        for key, new in checked.items():
            spec = SPECS[key]
            try:
                old = validate(key, stored[key]) if key in stored else spec.default_value()
            except SettingError:
                old = spec.default_value()
            if new is None:
                cur.execute("DELETE FROM auth.setting WHERE key = %s", (key,))
                new = spec.default_value()
            else:
                cur.execute("""INSERT INTO auth.setting (key, value, updated_by, updated_at)
                               VALUES (%s, %s, (SELECT id FROM auth.app_user WHERE id = %s), now())
                               ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value,
                                   updated_by = EXCLUDED.updated_by, updated_at = now()""",
                            (key, Jsonb(new), uid))
            if old != new:
                auth.log_event(cur, actor, "setting.changed", key, {"key": key, "old": old, "new": new}, ip)
    invalidate()
    return describe(fresh=True)


# ---------------------------------------------------------------- public route
router = APIRouter(tags=["site"])


@router.get("/site/banner")
def banner():
    """The site banner, for every page (public, A-AUTH-07): {on, text, tone}."""
    b = get("site.banner")
    return {"on": bool(b["on"] and b["text"]), "text": b["text"], "tone": b["tone"]}
