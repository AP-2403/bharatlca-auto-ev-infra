"""Database explorer: browse, filter, search, query, chart and follow links on every table of the data store.

Routes (all under /db, all read-only; mounted on the API in api/main.py):

    GET  /db/info                         limits of this API (page size, query time, row caps)
    GET  /db/tables                       every table the reader may see, with row counts
    GET  /db/tables/{table}               columns, keys, rules and links of one table
    GET  /db/tables/{table}/rows          rows: filter, search, sort, page; CSV or JSON download
    GET  /db/tables/{table}/rows/{pk}     one record with its links, what refers to it, and its history
    GET  /db/tables/{table}/profile       per-column summary: filled, distinct, range, most frequent values
    GET  /db/schema                       all tables and the links between them
    GET  /db/search                       one text search across all tables (substring, all-words, fuzzy)
    GET  /db/stats                        grouped counts and sums for charts
    GET  /db/graph                        records linked to one record, as nodes and edges
    GET  /db/activity                     the audit log
    GET  /db/query/examples               ready-made queries for the console
    POST /db/query                        run one read-only SQL query

Nothing here is written per table: the table list, columns, keys and links are read from PostgreSQL's catalogue
through the read-only login, so a new table appears as soon as db/migrations grants it.

Every route connects as `bharatlca_reader` (db/connect.py `reader_connect`, created by db/migrate.py), never as the
API's own login. What the public may see is therefore decided by PostgreSQL grants and row rules in
db/migrations/001_explorer.sql, not by checks in this file, and it is the same for browsing as for free SQL.

Assumptions register:
  A-DB-01  The explorer and the query console use a separate read-only database login. It may SELECT the tables of
           schema public; it has no write, CREATE, temporary-table, sequence or large-object rights and cannot see
           schema vault (N8 supplier entries). If that login is not configured the explorer answers 503: it never
           falls back to the read-write login.
  A-DB-02  A contributed dataset (table submission) and its audit-log rows are public only once a reviewer has
           approved it (status approved or released); pending and rejected submissions are not shown. N3 review
           items are public while pending, because they are values read from public reports and are shown as
           unreviewed.
  A-DB-03  Query console limits: one statement, SELECT only (it runs as a cursor in a read-only transaction),
           5 s per statement, at most 1,000 rows returned, 20,000 characters of SQL, 20,000 characters per cell.
           Browsing returns at most 500 rows per page and 10,000 rows per download. Not limited here: the
           number of requests per visitor (a deploy-time setting), and the size of one cell before it is cut,
           which PostgreSQL caps at 1 GB; the login's connection limit of 30 bounds how many such queries can run
           at once.
  A-DB-04  Search ranks a substring match first (1.0), then rows that contain every word of the query (0.9), then
           fuzzy matches by trigram word similarity of at least 0.5 (pg_trgm), which is what tolerates spelling
           mistakes; fuzzy matching needs at least 4 characters. Only text and JSON columns are searched, and
           not the columns that merely hold a link to another record (that record is found in its own table).
  A-DB-05  A record's history is the audit-log rows whose object_id names it. The log's object types are older
           than this explorer and do not always equal a table name: 'submission' rows of the ETL template loads
           list process ids, and 'bom' rows name the vehicle. Those two are mapped here (AUDIT_TABLES).
  A-DB-06  Charts that group dates by day, week, month, quarter or year count in India time (Asia/Kolkata,
           UTC+05:30), not UTC: an entry made at 00:30 in India on 1 April counts on 1 April and in April. Moments
           (timestamptz) are converted to India time before they are rounded, and the bucket comes back as its
           start in India time with the offset written out (2026-04-01T00:00:00+05:30). Plain dates and
           timestamps without a zone are calendar values and are rounded as they are. Weeks start on Monday
           (ISO). Only the grouping uses India time: filters on dates are read as before.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from psycopg import sql

from db import connect as dbc

router = APIRouter(prefix="/db", tags=["database"])

# ---------------------------------------------------------------- limits (A-DB-03)
PAGE_DEFAULT, PAGE_MAX, EXPORT_MAX = 50, 500, 10_000
QUERY_MAX_ROWS, QUERY_MAX_CHARS, CELL_MAX = 1_000, 20_000, 20_000
QUERY_TIMEOUT_S = 5                 # the reader login's statement_timeout (db/migrate.py READER_SETTINGS)
WATCHDOG_S = 12                     # client-side cancel, should the server-side stop ever fail
SEARCH_MIN_CHARS, SEARCH_FUZZY_MIN_CHARS, SEARCH_MIN_SIMILARITY = 2, 4, 0.5      # A-DB-04
SEARCH_PER_TABLE_MAX = 50
STATS_MAX_GROUPS = 1_000
STATS_TIME_ZONE = "Asia/Kolkata"    # A-DB-06: date buckets are days, months ... in India time
_IST = timezone(timedelta(hours=5, minutes=30), "IST")      # Asia/Kolkata has kept this offset since 1945
GRAPH_MAX_NODES = 300
CATALOG_TTL_S = 30
PK_SEP = "|"                        # joins the parts of a composite primary key in a URL (table cf)

TABLE_DESCRIPTIONS = {
    "process": "Unit processes: making a material, a part, a fuel or a vehicle, for one place, year and route",
    "exchange": "Inputs and outputs of each process, each with its source and five data-quality scores",
    "flow": "What moves between processes or to nature: materials, energy, emissions",
    "provenance": "Where a value came from: source, page, quoted text, how it was read, who approved it",
    "source": "Documents and datasets the values are taken from, with publisher, tier and licence",
    "vehicle": "Reference vehicles of the case studies",
    "bom": "Bill of materials of a vehicle (one version per row)",
    "bom_item": "Materials in a bill of materials, by component, in kg",
    "exchange_candidate": "Conflicting values from different sources for one exchange, kept side by side",
    "impact_category": "Impact assessment categories (for example GWP100)",
    "cf": "Characterisation factors: impact per unit of a flow",
    "grid_scenario": "Named electricity-grid scenarios (slow, planned, accelerated)",
    "release": "Published versions of the database, with data hash and DOI",
    "submission": "Contributed datasets that a reviewer has approved",
    "review_item": "Values read from company reports by the AI pipeline, waiting for or after human review",
    "audit_log": "Change history: who did what to which record, and when",
}
# audit_log.object_type -> tables whose primary key appears in object_id (A-DB-05); default: the same name
AUDIT_TABLES = {"submission": ("submission", "process"), "bom": ("vehicle",)}
LABEL_COLUMNS = ("name", "title", "description")

_SCHEMA_SQL = Path(__file__).resolve().parents[1] / "db" / "schema.sql"
_NOT_COLUMNS = {"CHECK", "PRIMARY", "FOREIGN", "CONSTRAINT", "UNIQUE", "CREATE", "REFERENCES"}


def _schema_comments() -> dict[tuple[str, str], str]:
    """Column notes, taken from the `-- comment` after each column in db/schema.sql (one place to maintain)."""
    out: dict[tuple[str, str], str] = {}
    try:
        lines = _SCHEMA_SQL.read_text().splitlines()
    except OSError:
        return out
    table = last = None
    indent = 0
    for line in lines:
        m = re.match(r"CREATE TABLE (\w+)", line)
        if m:
            table, last = m[1], None
            continue
        if table is None:
            continue
        if line.startswith(")"):
            table = last = None
            continue
        m = re.match(r"(\s+)(\w+)\s+[A-Z]", line)
        if m and m[2] not in _NOT_COLUMNS:
            last, indent = (table, m[2]), len(m[1])
            c = re.search(r"--\s*(.+)$", line)
            if c:
                out[last] = c[1].strip()
        elif last and (c := re.match(r"(\s+)--\s*(.+)$", line)) and len(c[1]) > indent:
            out[last] = (out.get(last, "") + " " + c[2].strip()).strip()      # a note continued on deeper-indented lines
        else:
            last = None
    return out


COLUMN_NOTES = _schema_comments()


# ---------------------------------------------------------------- connection and errors
def reader() -> psycopg.Connection:
    """A connection as the read-only login. Tests replace this to point at the test database."""
    return dbc.reader_connect(connect_timeout=10)


class _Session:
    """One request = one connection = one read-only transaction (a consistent snapshot for count and rows)."""

    def __enter__(self) -> psycopg.Connection:
        try:
            self.conn = reader()
        except RuntimeError as e:                               # not configured (A-DB-01)
            raise HTTPException(503, str(e)) from e
        except psycopg.OperationalError as e:
            # never echo the driver's message: it names the database host and the login
            if "too many connections" in str(e):
                raise HTTPException(503, "the database is busy; try again in a moment") from e
            raise HTTPException(503, "the read-only database login cannot connect; on a new database, apply "
                                     "the migrations with `python -m db.migrate`") from e
        self.conn.read_only = True
        return self.conn

    def __exit__(self, et, ev, tb) -> bool:
        try:
            self.conn.rollback()
        except psycopg.Error:
            pass
        self.conn.close()
        if et is not None and issubclass(et, psycopg.Error):
            raise _pg_error(ev) from ev
        return False


# SQLSTATE classes that mean "the request was wrong", not "the server is broken"
_CLIENT_CLASSES = {"22", "23", "25", "42", "0A", "2B", "3F", "54"}


def _pg_message(e: psycopg.Error) -> str:
    if isinstance(e, psycopg.errors.QueryCanceled):
        return f"stopped: the query ran longer than {QUERY_TIMEOUT_S} seconds"
    return (e.diag.message_primary if e.diag and e.diag.message_primary else str(e).strip().splitlines()[0]
            if str(e).strip() else type(e).__name__)


def _pg_status(e: psycopg.Error) -> int:
    if isinstance(e, psycopg.errors.QueryCanceled):
        return 400
    state = e.sqlstate or ""
    if state[:2] in _CLIENT_CLASSES:
        return 400
    if state[:2] in {"08", "53", "57"} or isinstance(e, psycopg.OperationalError):
        return 503
    return 500


def _pg_error(e: psycopg.Error) -> HTTPException:
    return HTTPException(_pg_status(e), _pg_message(e))


def _jsonable(v: Any, cell_max: int | None = None) -> Any:
    """A value JSON can carry and JavaScript can read without loss: no NaN, no integers above 2**53."""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, int):
        return v if abs(v) <= 2 ** 53 else str(v)
    if isinstance(v, float):
        return v if math.isfinite(v) else "NaN" if math.isnan(v) else "Infinity" if v > 0 else "-Infinity"
    if isinstance(v, str):
        return v if cell_max is None or len(v) <= cell_max else v[:cell_max] + "…"
    if isinstance(v, Decimal):
        if not v.is_finite():
            return str(v)
        if v == v.to_integral_value():
            return int(v) if abs(v) <= 2 ** 53 else str(v)
        f = float(v)                       # aggregates (avg, round) come back as numeric: a float is what a chart needs
        return f if math.isfinite(f) else str(v)
    if isinstance(v, (datetime, date, dtime)):
        return v.isoformat()
    if isinstance(v, timedelta):
        return str(v)
    if isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        return "\\x" + (b.hex() if cell_max is None or len(b) * 2 <= cell_max else b[:cell_max // 2].hex() + "…")
    if isinstance(v, dict):
        return {str(k): _jsonable(x, cell_max) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [_jsonable(x, cell_max) for x in v]
    return _jsonable(str(v), cell_max)


# ---------------------------------------------------------------- catalogue (what tables exist, read from PostgreSQL)
_cache: dict[str, Any] = {}
_cache_lock = threading.Lock()


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _catalog(conn: psycopg.Connection) -> dict[str, dict]:
    """{table: {name, kind, description, columns, primary_key, label_column, foreign_keys, referenced_by, checks,
    unique, indexes}} for every table of schema public the current login may SELECT. Cached for CATALOG_TTL_S."""
    key = f"{conn.info.host}:{conn.info.port}/{conn.info.dbname}/{conn.info.user}"
    with _cache_lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CATALOG_TTL_S:
            return hit[1]
    cat = _load_catalog(conn)
    with _cache_lock:
        _cache[key] = (time.monotonic(), cat)
    return cat


def _load_catalog(conn: psycopg.Connection) -> dict[str, dict]:
    kinds = {"r": "table", "p": "table", "v": "view", "m": "view"}
    with conn.cursor() as cur:
        cur.execute("""SELECT c.oid, c.relname, c.relkind, obj_description(c.oid, 'pg_class')
                       FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                       WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm')
                         AND has_table_privilege(c.oid, 'SELECT') ORDER BY c.relname""")
        by_oid = {oid: {"name": name, "kind": kinds[kind], "description": TABLE_DESCRIPTIONS.get(name) or comment,
                        "columns": [], "primary_key": [], "label_column": None, "foreign_keys": [],
                        "referenced_by": [], "checks": [], "unique": [], "indexes": []}
                  for oid, name, kind, comment in cur.fetchall()}
        oids = list(by_oid)
        cur.execute("""SELECT a.attrelid, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
                              pg_get_expr(d.adbin, d.adrelid), t.typcategory, col_description(a.attrelid, a.attnum)
                       FROM pg_attribute a JOIN pg_type t ON t.oid = a.atttypid
                       LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                       WHERE a.attrelid = ANY(%s) AND a.attnum > 0 AND NOT a.attisdropped
                         AND has_column_privilege(a.attrelid, a.attnum, 'SELECT')
                       ORDER BY a.attrelid, a.attnum""", (oids,))
        attname: dict[tuple[int, int], str] = {}
        for oid, num, name, typ, notnull, default, cat, comment in cur.fetchall():
            t = by_oid[oid]
            attname[(oid, num)] = name
            t["columns"].append({"name": name, "type": typ, "nullable": not notnull, "default": default,
                                 "category": _CATEGORY.get(cat, "json" if typ in ("json", "jsonb") else "other"),
                                 "description": COLUMN_NOTES.get((t["name"], name)) or comment})
        cur.execute("""SELECT conrelid, conname, contype, conkey, confrelid, confkey, pg_get_constraintdef(oid)
                       FROM pg_constraint WHERE conrelid = ANY(%s) AND contype IN ('p', 'f', 'c', 'u')
                       ORDER BY conrelid, conname""", (oids,))
        for oid, name, typ, keys, foid, fkeys, definition in cur.fetchall():
            t = by_oid[oid]
            cols = [attname.get((oid, k)) for k in keys or []]
            if None in cols:                                    # a column the reader may not see
                continue
            if typ == "p":
                t["primary_key"] = cols
            elif typ == "u":
                t["unique"].append(cols)
            elif typ == "c":
                t["checks"].append({"name": name, "definition": definition})
            elif foid in by_oid:
                rcols = [attname.get((foid, k)) for k in fkeys or []]
                if None in rcols:
                    continue
                fk = {"name": name, "columns": cols, "table": by_oid[foid]["name"], "ref_columns": rcols}
                t["foreign_keys"].append(fk)
                by_oid[foid]["referenced_by"].append({"name": name, "table": t["name"], "columns": cols,
                                                      "ref_columns": rcols})
        cur.execute("""SELECT i.indrelid, c.relname, i.indisunique, i.indisprimary, pg_get_indexdef(i.indexrelid)
                       FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid
                       WHERE i.indrelid = ANY(%s) ORDER BY c.relname""", (oids,))
        for oid, name, unique, primary, definition in cur.fetchall():
            by_oid[oid]["indexes"].append({"name": name, "unique": unique, "primary": primary,
                                           "definition": definition})
    for t in by_oid.values():
        names = {c["name"]: c for c in t["columns"]}
        t["label_column"] = next((n for n in LABEL_COLUMNS if n in names and names[n]["category"] == "text"), None)
        t["referenced_by"].sort(key=lambda r: (r["table"], r["columns"]))
    return {t["name"]: t for t in by_oid.values()}


_CATEGORY = {"N": "number", "S": "text", "B": "boolean", "D": "datetime", "A": "array", "E": "text"}


def _table(cat: dict[str, dict], name: str) -> dict:
    t = cat.get(name)
    if not t:
        raise HTTPException(404, f"no table {name!r}")
    return t


def _column(t: dict, name: str) -> dict:
    for c in t["columns"]:
        if c["name"] == name:
            return c
    raise HTTPException(400, f"table {t['name']} has no column {name!r}")


def _ident(name: str) -> sql.Identifier:
    return sql.Identifier(name)


def _typed(col: dict, array: bool = False) -> sql.Composable:
    """A placeholder cast to the column's own type, so '2023' compares as a number with a number column.
    The type name comes from the catalogue (format_type), never from the request."""
    return sql.SQL("%s::" + col["type"] + ("[]" if array else ""))


def _pk_str(t: dict, row: dict) -> str | None:
    return PK_SEP.join(str(row[c]) for c in t["primary_key"]) if t["primary_key"] else None


def _pk_where(t: dict, pk: str) -> tuple[sql.Composable, list]:
    if not t["primary_key"]:
        raise HTTPException(404, f"table {t['name']} has no primary key, so its rows have no address")
    parts = pk.split(PK_SEP) if len(t["primary_key"]) > 1 else [pk]
    if len(parts) != len(t["primary_key"]):
        raise HTTPException(404, f"{t['name']} is addressed by {len(t['primary_key'])} values joined with {PK_SEP!r}")
    conds = [sql.SQL("{} = {}").format(_ident(c), _typed(_column(t, c))) for c in t["primary_key"]]
    return sql.SQL(" AND ").join(conds), parts


def _label(t: dict, row: dict) -> str | None:
    v = row.get(t["label_column"]) if t["label_column"] else None
    return v if isinstance(v, str) else None


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# ---------------------------------------------------------------- filters
_COMPARE = {"eq": "IS NOT DISTINCT FROM", "ne": "IS DISTINCT FROM", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
FILTER_OPS = [*_COMPARE, "contains", "starts", "in", "null", "notnull"]


def _where(t: dict, filters: list[str], q: str | None) -> tuple[sql.Composable, list]:
    """WHERE clause from `filter=column:op:value` items (ANDed) and the free-text `q` (substring in any column)."""
    conds: list[sql.Composable] = []
    params: list[Any] = []
    for f in filters:
        col_name, _, rest = f.partition(":")
        op, _, value = rest.partition(":")
        if not col_name or not op:
            raise HTTPException(400, f"filter {f!r} is not column:op:value")
        col = _column(t, col_name)
        ident = _ident(col_name)
        if op in _COMPARE:
            conds.append(sql.SQL("{} {} {}").format(ident, sql.SQL(_COMPARE[op]), _typed(col)))
            params.append(value)
        elif op == "contains":
            conds.append(sql.SQL("{}::text ILIKE %s").format(ident))
            params.append(_like(value))
        elif op == "starts":
            conds.append(sql.SQL("{}::text ILIKE %s").format(ident))
            params.append(_like(value)[1:])
        elif op == "in":
            try:
                vals = json.loads(value) if value.lstrip().startswith("[") else value.split(",")
            except ValueError as e:
                raise HTTPException(400, f"filter {f!r}: the list is not valid JSON") from e
            if not isinstance(vals, list) or not vals:
                raise HTTPException(400, f"filter {f!r}: 'in' needs a list of values")
            conds.append(sql.SQL("{} = ANY({})").format(ident, _typed(col, array=True)))
            params.append([None if v is None else v if isinstance(v, str) else json.dumps(v) for v in vals])
        elif op == "null":
            conds.append(sql.SQL("{} IS NULL").format(ident))
        elif op == "notnull":
            conds.append(sql.SQL("{} IS NOT NULL").format(ident))
        else:
            raise HTTPException(400, f"filter {f!r}: unknown operator {op!r}; use one of {', '.join(FILTER_OPS)}")
    if q and q.strip():
        text = sql.SQL("concat_ws(' ', {})").format(
            sql.SQL(", ").join(sql.SQL("{}::text").format(_ident(c["name"])) for c in t["columns"]))
        conds.append(sql.SQL("{} ILIKE %s").format(text))
        params.append(_like(q.strip()))
    return (sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conds) if conds else sql.SQL("")), params


def _order(t: dict, sort: str | None) -> sql.Composable:
    keys: list[sql.Composable] = []
    used = set()
    for item in (sort or "").split(","):
        item = item.strip()
        if not item:
            continue
        desc, name = item.startswith("-"), item.lstrip("+-")
        _column(t, name)
        if name in used:
            continue
        used.add(name)
        keys.append(sql.SQL("{} {}").format(_ident(name), sql.SQL("DESC NULLS LAST" if desc else "ASC NULLS LAST")))
    keys += [_ident(c) for c in t["primary_key"] if c not in used]          # stable paging
    return sql.SQL(" ORDER BY ") + sql.SQL(", ").join(keys) if keys else sql.SQL("")


def _fetch_dicts(cur: psycopg.Cursor) -> list[dict]:
    names = [d.name for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


# ---------------------------------------------------------------- info, tables, schema
@router.get("/info")
def info():
    return {"page": {"default": PAGE_DEFAULT, "max": PAGE_MAX, "export_max": EXPORT_MAX},
            "query": {"timeout_s": QUERY_TIMEOUT_S, "max_rows": QUERY_MAX_ROWS, "max_chars": QUERY_MAX_CHARS,
                      "max_cell_chars": CELL_MAX, "read_only": True},
            "search": {"min_chars": SEARCH_MIN_CHARS, "fuzzy_min_chars": SEARCH_FUZZY_MIN_CHARS,
                       "min_similarity": SEARCH_MIN_SIMILARITY},
            "filter_ops": FILTER_OPS, "pk_separator": PK_SEP,
            "stats": {"measures": list(_MEASURES), "buckets": list(_BUCKETS), "max_groups": STATS_MAX_GROUPS},
            "graph": {"max_nodes": GRAPH_MAX_NODES}}


def _counts(conn: psycopg.Connection, cat: dict[str, dict]) -> dict[str, int]:
    if not cat:
        return {}
    q = sql.SQL(" UNION ALL ").join(
        sql.SQL("SELECT {}, count(*) FROM {}").format(sql.Literal(n), _ident(n)) for n in cat)
    with conn.cursor() as cur:
        cur.execute(q)
        return dict(cur.fetchall())


def _summary(t: dict, rows: int) -> dict:
    return {"name": t["name"], "kind": t["kind"], "description": t["description"], "rows": rows,
            "columns": len(t["columns"]), "primary_key": t["primary_key"], "label_column": t["label_column"],
            "links_out": sorted({f["table"] for f in t["foreign_keys"]}),
            "links_in": sorted({r["table"] for r in t["referenced_by"]})}


@router.get("/tables")
def tables():
    with _Session() as conn:
        cat = _catalog(conn)
        counts = _counts(conn, cat)
    return [_summary(t, counts.get(n, 0)) for n, t in cat.items()]


@router.get("/tables/{table}")
def table_schema(table: str):
    with _Session() as conn:
        t = _table(_catalog(conn), table)
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(_ident(table)))
            n = cur.fetchone()[0]
    return {**t, "rows": n}


@router.get("/schema")
def schema():
    with _Session() as conn:
        cat = _catalog(conn)
        counts = _counts(conn, cat)
    rel = [{"name": f["name"], "from_table": t["name"], "from_columns": f["columns"], "to_table": f["table"],
            "to_columns": f["ref_columns"]} for t in cat.values() for f in t["foreign_keys"]]
    return {"tables": [{**t, "rows": counts.get(n, 0)} for n, t in cat.items()], "relations": rel}


# ---------------------------------------------------------------- rows
def _csv_cell(v: Any) -> Any:
    v = _jsonable(v)
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v                     # a spreadsheet must not run a cell as a formula
    return v


FilterParam = Annotated[list[str] | None, Query(description="column:op:value, repeatable; ops: " + ", ".join(FILTER_OPS))]


@router.get("/tables/{table}/rows")
def rows(table: str,
         limit: Annotated[int | None, Query(ge=1, le=EXPORT_MAX)] = None,
         offset: Annotated[int, Query(ge=0)] = 0,
         sort: Annotated[str | None, Query(description="columns, comma separated; prefix - for descending")] = None,
         q: Annotated[str | None, Query(max_length=200, description="text anywhere in the row")] = None,
         filter: FilterParam = None,
         columns: Annotated[str | None, Query(description="columns to return, comma separated")] = None,
         format: Literal["json", "csv"] = "json",
         download: bool = False):
    export = download or format == "csv"
    cap = EXPORT_MAX if export else PAGE_MAX
    limit = min(limit or (EXPORT_MAX if export else PAGE_DEFAULT), cap)
    with _Session() as conn:
        t = _table(_catalog(conn), table)
        want = (list(dict.fromkeys(c.strip() for c in columns.split(",") if c.strip())) if columns
                else [c["name"] for c in t["columns"]])
        for c in want:
            _column(t, c)
        if not want:
            raise HTTPException(400, "columns is empty")
        fetch = list(dict.fromkeys(want + t["primary_key"]))
        where, params = _where(t, filter or [], q)
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(_ident(table)) + where, params)
            total = cur.fetchone()[0]
            cur.execute(sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(map(_ident, fetch)), _ident(table))
                        + where + _order(t, sort) + sql.SQL(" LIMIT %s OFFSET %s"), [*params, limit, offset])
            data = _fetch_dicts(cur)
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(want)
        w.writerows([_csv_cell(r[c]) for c in want] for r in data)
        return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{table}.csv"',
                                 "X-Total-Count": str(total)})
    body = {"table": table, "total": total, "limit": limit, "offset": offset, "columns": want,
            "primary_key": t["primary_key"], "label_column": t["label_column"],
            "rows": [{"_pk": _pk_str(t, r), **{c: _jsonable(r[c]) for c in want}} for r in data]}
    if download:
        return JSONResponse(body, headers={"Content-Disposition": f'attachment; filename="{table}.json"'})
    return body


def _history(conn: psycopg.Connection, cat: dict[str, dict], table: str, pk: str, limit: int = 50) -> list[dict]:
    if "audit_log" not in cat:
        return []
    types = [ot for ot in {table, *AUDIT_TABLES} if table in AUDIT_TABLES.get(ot, (ot,))]
    with conn.cursor() as cur:
        cur.execute("""SELECT id, actor, action, object_type, object_id, before, after, at FROM audit_log
                       WHERE object_type = ANY(%s) AND %s = ANY(string_to_array(object_id, ','))
                       ORDER BY at DESC, id DESC LIMIT %s""", (types, pk, limit))
        return [{k: _jsonable(v) for k, v in r.items()} for r in _fetch_dicts(cur)]


@router.get("/tables/{table}/rows/{pk:path}")
def record(table: str, pk: str, related: Annotated[int, Query(ge=0, le=100)] = 10):
    with _Session() as conn:
        cat = _catalog(conn)
        t = _table(cat, table)
        where, params = _pk_where(t, pk)
        with conn.cursor() as cur:
            try:
                cur.execute(sql.SQL("SELECT * FROM {} WHERE ").format(_ident(table)) + where, params)
            except psycopg.errors.DataError as e:               # 'abc' for a numeric key: there is no such record
                raise HTTPException(404, f"no {table} {pk!r}") from e
            found = _fetch_dicts(cur)
            if not found:
                raise HTTPException(404, f"no {table} {pk!r}")
            row = found[0]
            links = []
            for fk in t["foreign_keys"]:
                vals = [row[c] for c in fk["columns"]]
                if any(v is None for v in vals):
                    continue
                target = cat[fk["table"]]
                cur.execute(sql.SQL("SELECT * FROM {} WHERE ").format(_ident(fk["table"])) + sql.SQL(" AND ").join(
                    sql.SQL("{} = %s").format(_ident(c)) for c in fk["ref_columns"]) + sql.SQL(" LIMIT 1"), vals)
                hit = _fetch_dicts(cur)
                links.append({"columns": fk["columns"], "table": fk["table"],
                              "pk": _pk_str(target, hit[0]) if hit else None,
                              "label": _label(target, hit[0]) if hit else None})
            referenced_by = []
            for ref in t["referenced_by"]:
                vals = [row[c] for c in ref["ref_columns"]]
                src = cat[ref["table"]]
                cond = sql.SQL(" AND ").join(sql.SQL("{} = %s").format(_ident(c)) for c in ref["columns"])
                cur.execute(sql.SQL("SELECT count(*) FROM {} WHERE ").format(_ident(ref["table"])) + cond, vals)
                n = cur.fetchone()[0]
                if not n:
                    continue
                cur.execute(sql.SQL("SELECT * FROM {} WHERE ").format(_ident(ref["table"])) + cond
                            + _order(src, None) + sql.SQL(" LIMIT %s"), [*vals, related])
                referenced_by.append({"table": ref["table"], "columns": ref["columns"], "count": n,
                                      "rows": [{"pk": _pk_str(src, r), "label": _label(src, r)}
                                               for r in _fetch_dicts(cur)]})
        history = _history(conn, cat, table, pk)
    return {"table": table, "pk": _pk_str(t, row), "label": _label(t, row),
            "record": {k: _jsonable(v) for k, v in row.items()}, "links": links, "referenced_by": referenced_by,
            "history": history}


@router.get("/tables/{table}/profile")
def profile(table: str, top: Annotated[int, Query(ge=1, le=25)] = 8):
    """Per column: how many rows have a value, how many different values, the range, and the most frequent values."""
    with _Session() as conn:
        t = _table(_catalog(conn), table)
        parts: list[sql.Composable] = [sql.SQL("count(*)")]
        plan: list[tuple[str, str]] = []
        for c in t["columns"]:
            ident = _ident(c["name"])
            parts.append(sql.SQL("count({})").format(ident))
            plan.append((c["name"], "filled"))
            if c["type"] != "json":                             # json (not jsonb) has no equality
                parts.append(sql.SQL("count(DISTINCT {})").format(ident))
                plan.append((c["name"], "distinct"))
            if c["category"] in ("number", "datetime"):
                parts += [sql.SQL("min({})").format(ident), sql.SQL("max({})").format(ident)]
                plan += [(c["name"], "min"), (c["name"], "max")]
            if c["category"] == "number":
                parts.append(sql.SQL("avg({})").format(ident))
                plan.append((c["name"], "mean"))
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT {} FROM {}").format(sql.SQL(", ").join(parts), _ident(table)))
            res = cur.fetchone()
            total, out = res[0], {c["name"]: {"name": c["name"], "type": c["type"], "category": c["category"]}
                                  for c in t["columns"]}
            for (name, what), v in zip(plan, res[1:]):
                out[name][what] = _jsonable(v)
            for c in t["columns"]:
                if c["type"] == "json":
                    continue
                ident = _ident(c["name"])
                cur.execute(sql.SQL("SELECT {c}, count(*) FROM {t} WHERE {c} IS NOT NULL GROUP BY 1 "
                                    "ORDER BY 2 DESC, 1 LIMIT %s").format(c=ident, t=_ident(table)), (top,))
                out[c["name"]]["top"] = [{"value": _jsonable(v, 200), "count": n} for v, n in cur.fetchall()]
    return {"table": table, "rows": total, "columns": list(out.values())}


# ---------------------------------------------------------------- search (A-DB-04)
@router.get("/search")
def search(q: Annotated[str, Query(min_length=SEARCH_MIN_CHARS, max_length=200)],
           tables: Annotated[str | None, Query(description="limit to these tables, comma separated")] = None,
           limit: Annotated[int, Query(ge=1, le=SEARCH_PER_TABLE_MAX, description="results per table")] = 8,
           fuzzy: bool = True):
    q = q.strip()
    if len(q) < SEARCH_MIN_CHARS:
        raise HTTPException(400, f"search needs at least {SEARCH_MIN_CHARS} characters")
    words = [w for w in q.split() if w]
    fuzzy = fuzzy and len(q) >= SEARCH_FUZZY_MIN_CHARS
    args = {"q": q, "pat": _like(q), "pats": [_like(w) for w in words], "words": words,
            "min": SEARCH_MIN_SIMILARITY, "cap": 2000}
    groups = []
    with _Session() as conn:
        cat = _catalog(conn)
        names = [n.strip() for n in tables.split(",") if n.strip()] if tables else list(cat)
        for n in names:
            t = _table(cat, n)
            # a link column repeats the id of another record; that record's own table is where it is found
            linked = {c for fk in t["foreign_keys"] for c in fk["columns"]} - set(t["primary_key"])
            cols = [c for c in t["columns"] if c["category"] in ("text", "json") and c["name"] not in linked]
            if not cols:
                continue
            values = sql.SQL(", ").join(sql.SQL("({}, {}::text)").format(sql.Literal(c["name"]), _ident(c["name"]))
                                        for c in cols)
            rowtext = sql.SQL("concat_ws(' ', {})").format(
                sql.SQL(", ").join(sql.SQL("{}::text").format(_ident(c["name"])) for c in cols))
            allwords = sql.SQL("({rt} ILIKE ALL(%(pats)s::text[]) AND v.val ILIKE ANY(%(pats)s::text[]))").format(rt=rowtext)
            sim = sql.SQL("word_similarity(%(q)s::text, v.val)" if fuzzy else "0")
            select = [_ident(c) for c in t["primary_key"]] or [sql.SQL("NULL")]
            label = _ident(t["label_column"]) if t["label_column"] else sql.SQL("NULL")
            query = sql.SQL(
                """SELECT {label} AS _label, v.col AS _col,
                          substr(v.val, GREATEST(COALESCE(
                              NULLIF(strpos(lower(v.val), lower(%(q)s::text)), 0),
                              (SELECT min(p) FROM unnest(%(words)s::text[]) AS w,
                                      LATERAL strpos(lower(v.val), lower(w)) AS p WHERE p > 0), 1) - 60, 1), 200) AS _snip,
                          CASE WHEN v.val ILIKE %(pat)s THEN 1.0 WHEN {allwords} THEN 0.9 ELSE {sim} END AS _score,
                          {pk}
                   FROM {t} AS t CROSS JOIN LATERAL (VALUES {values}) AS v(col, val)
                   WHERE v.val IS NOT NULL AND (v.val ILIKE %(pat)s OR {allwords} OR {sim} >= %(min)s)
                   ORDER BY _score DESC LIMIT %(cap)s""").format(
                label=label, allwords=allwords, sim=sim, pk=sql.SQL(", ").join(select), t=_ident(n), values=values)
            with conn.cursor() as cur:
                cur.execute(query, args)
                found = cur.fetchall()
            hits: dict[Any, dict] = {}
            for lab, col, snip, score, *pkv in found:
                key = tuple(pkv)
                h = hits.setdefault(key, {"pk": PK_SEP.join(map(str, pkv)) if t["primary_key"] else None,
                                          "label": lab if isinstance(lab, str) else None, "score": 0.0, "matches": []})
                h["score"] = max(h["score"], round(float(score), 3))
                h["matches"].append({"column": col, "snippet": snip, "score": round(float(score), 3)})
            if not hits:
                continue
            ranked = sorted(hits.values(), key=lambda h: (-h["score"], str(h["label"] or h["pk"])))
            groups.append({"table": n, "hits": len(ranked), "truncated": len(found) >= args["cap"],
                           "results": ranked[:limit]})
    groups.sort(key=lambda g: (-g["results"][0]["score"], -g["hits"], g["table"]))
    return {"q": q, "fuzzy": fuzzy, "total": sum(g["hits"] for g in groups), "groups": groups}


# ---------------------------------------------------------------- stats (charts)
_MEASURES = {"count": "count(*)", "count_distinct": "count(DISTINCT {})", "sum": "sum({})", "avg": "avg({})",
             "min": "min({})", "max": "max({})"}
_BUCKETS = ("day", "week", "month", "quarter", "year")


@router.get("/stats")
def stats(table: str,
          group_by: Annotated[str, Query(description="one or two columns, comma separated")],
          measure: Literal["count", "count_distinct", "sum", "avg", "min", "max"] = "count",
          column: Annotated[str | None, Query(description="the column the measure is taken of")] = None,
          bucket: Annotated[Literal["day", "week", "month", "quarter", "year"] | None,
                            Query(description="round date columns of group_by to this")] = None,
          q: Annotated[str | None, Query(max_length=200)] = None,
          filter: FilterParam = None,
          order: Literal["value", "key"] = "value",
          limit: Annotated[int, Query(ge=1, le=STATS_MAX_GROUPS)] = 50):
    with _Session() as conn:
        t = _table(_catalog(conn), table)
        groups = [g.strip() for g in group_by.split(",") if g.strip()]
        if not 1 <= len(groups) <= 2:
            raise HTTPException(400, "group_by takes one or two columns")
        exprs = []
        in_ist: set[int] = set()            # key positions that are moments rounded in India time (A-DB-06)
        for i, g in enumerate(groups):
            c = _column(t, g)
            if c["type"] == "json":
                raise HTTPException(400, f"cannot group by the json column {g!r}")
            exprs.append(_bucketed(c, bucket) if bucket else _ident(g))
            if bucket and _is_moment(c):
                in_ist.add(i)
        if measure == "count":
            agg = sql.SQL("count(*)")
        else:
            if not column:
                raise HTTPException(400, f"measure {measure} needs column")
            mc = _column(t, column)
            if measure in ("sum", "avg") and mc["category"] != "number":
                raise HTTPException(400, f"{measure} needs a number column; {column} is {mc['type']}")
            agg = sql.SQL(_MEASURES[measure]).format(_ident(column))
        where, params = _where(t, filter or [], q)
        keys = sql.SQL(", ").join(exprs)
        nums = sql.SQL(", ").join(sql.SQL(str(i + 1)) for i in range(len(exprs)))
        by = (sql.SQL("{} DESC NULLS LAST, ").format(sql.SQL(str(len(exprs) + 1))) if order == "value"
              else sql.SQL("")) + nums
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT count(*) FROM (SELECT 1 FROM {} {} GROUP BY {}) s").format(
                _ident(table), where, keys), params)
            n_groups = cur.fetchone()[0]
            cur.execute(sql.SQL("SELECT {}, {} FROM {} {} GROUP BY {} ORDER BY {} LIMIT %s").format(
                keys, agg, _ident(table), where, nums, by), [*params, limit])
            data = cur.fetchall()
    return {"table": table, "group_by": groups, "measure": measure, "column": column, "bucket": bucket,
            "groups": n_groups, "truncated": n_groups > len(data),
            "rows": [{"keys": [_jsonable(k.replace(tzinfo=_IST) if i in in_ist and isinstance(k, datetime) else k, 200)
                               for i, k in enumerate(r[:-1])], "value": _jsonable(r[-1])} for r in data]}


def _is_moment(c: dict) -> bool:
    """timestamptz, with or without a precision: timestamp(3) with time zone"""
    return re.fullmatch(r"timestamp(\(\d\))? with time zone", c["type"]) is not None


def _bucketed(c: dict, bucket: str) -> sql.Composable:
    """A date column rounded to `bucket` (A-DB-06). A moment is first read as the wall-clock time in India, so the
    result is that day's (month's ...) start in India time, without a zone; the caller labels it +05:30. A plain
    date or timestamp is rounded as it is. Columns that are not dates are grouped by their own value."""
    ident = _ident(c["name"])
    if _is_moment(c):
        return sql.SQL("date_trunc({}, {} AT TIME ZONE {})").format(sql.Literal(bucket), ident,
                                                                     sql.Literal(STATS_TIME_ZONE))
    if c["type"] == "date" or re.fullmatch(r"timestamp(\(\d\))? without time zone", c["type"]):
        return sql.SQL("date_trunc({}, {}::timestamp)").format(sql.Literal(bucket), ident)
    return ident


# ---------------------------------------------------------------- graph (linked records)
def _node_id(table: str, pk: str) -> str:
    return f"{table}/{pk}"


@router.get("/graph")
def graph(table: str, pk: str,
          depth: Annotated[int, Query(ge=1, le=3)] = 1,
          fanout: Annotated[int, Query(ge=1, le=100, description="rows shown per incoming link")] = 20):
    """Records reachable from one record by following links in both directions. An edge points from the record
    that holds the reference to the record it refers to. Single-column links only (every link in this schema)."""
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}
    data: dict[str, dict] = {}
    truncated = False

    def add(t: dict, row: dict, level: int) -> str | None:
        nonlocal truncated
        nid = _node_id(t["name"], _pk_str(t, row) or "")
        if nid in nodes:
            return nid
        if len(nodes) >= GRAPH_MAX_NODES:
            truncated = True
            return None
        nodes[nid] = {"id": nid, "table": t["name"], "pk": _pk_str(t, row), "label": _label(t, row),
                      "depth": level, "expanded": False, "more": {}}
        data[nid] = row
        return nid

    with _Session() as conn:
        cat = _catalog(conn)
        t0 = _table(cat, table)
        where, params = _pk_where(t0, pk)
        with conn.cursor() as cur:
            try:
                cur.execute(sql.SQL("SELECT * FROM {} WHERE ").format(_ident(table)) + where, params)
            except psycopg.errors.DataError as e:
                raise HTTPException(404, f"no {table} {pk!r}") from e
            start = _fetch_dicts(cur)
            if not start:
                raise HTTPException(404, f"no {table} {pk!r}")
            frontier = [add(t0, start[0], 0)]
            for level in range(1, depth + 1):
                nxt: list[str] = []
                by_table: dict[str, list[str]] = {}
                for nid in frontier:
                    by_table.setdefault(nodes[nid]["table"], []).append(nid)
                    nodes[nid]["expanded"] = True
                for tname, nids in by_table.items():
                    t = cat[tname]
                    for fk in t["foreign_keys"]:                       # this record -> the record it names
                        if len(fk["columns"]) != 1 or not cat[fk["table"]]["primary_key"]:
                            continue
                        col, rcol, target = fk["columns"][0], fk["ref_columns"][0], cat[fk["table"]]
                        want = {data[n][col] for n in nids if data[n][col] is not None}
                        if not want:
                            continue
                        cur.execute(sql.SQL("SELECT * FROM {} WHERE {} = ANY(%s)").format(
                            _ident(fk["table"]), _ident(rcol)), (list(want),))
                        got = {r[rcol]: r for r in _fetch_dicts(cur)}
                        for n in nids:
                            r = got.get(data[n][col])
                            if r is None:
                                continue
                            known = _node_id(target["name"], _pk_str(target, r) or "") in nodes
                            tid = add(target, r, level)
                            if tid:
                                edges[(n, tid, col)] = {"source": n, "target": tid, "column": col}
                                if not known:
                                    nxt.append(tid)
                    for ref in t["referenced_by"]:                     # records that name this record
                        src = cat[ref["table"]]
                        if len(ref["columns"]) != 1 or not src["primary_key"]:
                            continue
                        col, rcol = ref["columns"][0], ref["ref_columns"][0]
                        want = {data[n][rcol]: n for n in nids if data[n][rcol] is not None}
                        if not want:
                            continue
                        order = sql.SQL(", ").join(map(_ident, src["primary_key"]))
                        cur.execute(sql.SQL(
                            """SELECT * FROM (SELECT x.*, row_number() OVER (PARTITION BY {c} ORDER BY {o}) AS _rn,
                                                     count(*) OVER (PARTITION BY {c}) AS _n
                                              FROM {t} AS x WHERE {c} = ANY(%s)) s WHERE _rn <= %s""").format(
                            c=_ident(col), o=order, t=_ident(ref["table"])), (list(want), fanout))
                        for r in _fetch_dicts(cur):
                            n = want[r[col]]
                            total = r.pop("_n")
                            r.pop("_rn")
                            if total > fanout:
                                nodes[n]["more"][f"{ref['table']}.{col}"] = total - fanout
                            known = _node_id(src["name"], _pk_str(src, r) or "") in nodes
                            sid = add(src, r, level)
                            if sid:
                                edges[(sid, n, col)] = {"source": sid, "target": n, "column": col}
                                if not known:
                                    nxt.append(sid)
                frontier = nxt
                if not frontier:
                    break
    return {"root": _node_id(table, _pk_str(t0, start[0]) or ""), "depth": depth, "fanout": fanout,
            "truncated": truncated, "nodes": list(nodes.values()), "edges": list(edges.values())}


# ---------------------------------------------------------------- activity (audit log)
@router.get("/activity")
def activity(limit: Annotated[int, Query(ge=1, le=PAGE_MAX)] = PAGE_DEFAULT,
             offset: Annotated[int, Query(ge=0)] = 0,
             object_type: str | None = None, object_id: str | None = None, actor: str | None = None,
             action: str | None = None):
    with _Session() as conn:
        cat = _catalog(conn)
        if "audit_log" not in cat:
            return {"total": 0, "limit": limit, "offset": offset, "entries": []}
        conds, params = [], []
        for col, val in (("object_type", object_type), ("actor", actor), ("action", action)):
            if val:
                conds.append(sql.SQL("{} = %s").format(_ident(col)))
                params.append(val)
        if object_id:
            conds.append(sql.SQL("%s = ANY(string_to_array(object_id, ','))"))
            params.append(object_id)
        where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conds) if conds else sql.SQL("")
        with conn.cursor() as cur:
            cur.execute(sql.SQL("SELECT count(*) FROM audit_log") + where, params)
            total = cur.fetchone()[0]
            cur.execute(sql.SQL("SELECT id, actor, action, object_type, object_id, before, after, at FROM audit_log")
                        + where + sql.SQL(" ORDER BY at DESC, id DESC LIMIT %s OFFSET %s"), [*params, limit, offset])
            entries = _fetch_dicts(cur)
            # which records an entry is about: ids in object_id that exist in the mapped tables (A-DB-05)
            wanted: dict[str, set[str]] = {}
            for e in entries:
                for tn in AUDIT_TABLES.get(e["object_type"], (e["object_type"],)):
                    if tn in cat and len(cat[tn]["primary_key"]) == 1:
                        wanted.setdefault(tn, set()).update(i for i in e["object_id"].split(",") if i)
            exists: dict[str, dict[str, str | None]] = {}
            for tn, ids in wanted.items():
                t = cat[tn]
                pkc = t["primary_key"][0]
                lab = _ident(t["label_column"]) if t["label_column"] else sql.SQL("NULL")
                cur.execute(sql.SQL("SELECT {pk}::text, {lab} FROM {t} WHERE {pk}::text = ANY(%s)").format(
                    pk=_ident(pkc), lab=lab, t=_ident(tn)), (list(ids),))
                exists[tn] = dict(cur.fetchall())
    out = []
    for e in entries:
        targets = [{"table": tn, "pk": i, "label": exists[tn][i]}
                   for tn in AUDIT_TABLES.get(e["object_type"], (e["object_type"],)) if tn in exists
                   for i in e["object_id"].split(",") if i in exists[tn]]
        out.append({**{k: _jsonable(v) for k, v in e.items()}, "targets": targets})
    return {"total": total, "limit": limit, "offset": offset, "entries": out}


# ---------------------------------------------------------------- query console (A-DB-03)
EXAMPLES = [
    {"id": "quality-by-process", "title": "Processes by data quality",
     "description": "Mean of the five data-quality scores of each process's exchanges (1 best, 5 worst).",
     "sql": """SELECT p.id, p.name, count(e.id) AS exchanges,
       round(avg((e.dqi_reliability + e.dqi_completeness + e.dqi_temporal
                  + e.dqi_geographic + e.dqi_technological) / 5.0), 2) AS mean_score
FROM process p
JOIN exchange e ON e.process_id = p.id
GROUP BY p.id, p.name
ORDER BY mean_score DESC, p.id"""},
    {"id": "values-per-source", "title": "Values per source",
     "description": "How many exchange values rest on each source document, and how many are signed off.",
     "sql": """SELECT s.id, s.publisher, s.tier, count(e.id) AS exchange_values,
       count(e.id) FILTER (WHERE pv.approver IS NOT NULL) AS signed_off
FROM source s
JOIN provenance pv ON pv.source_id = s.id
JOIN exchange e ON e.provenance_id = pv.id
GROUP BY s.id, s.publisher, s.tier
ORDER BY exchange_values DESC, s.id"""},
    {"id": "bom-by-component", "title": "Vehicle bill of materials",
     "description": "Mass of each component of each vehicle, in kg.",
     "sql": """SELECT v.name AS vehicle, i.component, round(sum(i.mass_kg)::numeric, 1) AS mass_kg
FROM vehicle v
JOIN bom b ON b.vehicle_id = v.id
JOIN bom_item i ON i.bom_id = b.id
GROUP BY v.name, i.component
ORDER BY v.name, mass_kg DESC"""},
    {"id": "gapfill-levels", "title": "How Indian is the data?",
     "description": "Processes by gap-fill level: 1 Indian value for the place and year ... 4 international proxy.",
     "sql": """SELECT gapfill_level, count(*) AS processes,
       string_agg(id, ', ' ORDER BY id) AS process_ids
FROM process
GROUP BY gapfill_level
ORDER BY gapfill_level"""},
    {"id": "how-values-got-in", "title": "How each value got in",
     "description": "Provenance records by the way the value was read, with the share a person has approved.",
     "sql": """SELECT extractor, count(*) AS records,
       count(approver) AS approved,
       round(100.0 * count(approver) / count(*), 1) AS approved_pct
FROM provenance
GROUP BY extractor
ORDER BY records DESC"""},
    {"id": "synthetic", "title": "Synthetic records",
     "description": "Processes and vehicles tagged as synthetic (placeholder data, never a headline result).",
     "sql": """SELECT 'process' AS kind, id, name FROM process WHERE is_synthetic
UNION ALL
SELECT 'vehicle', id, name FROM vehicle WHERE is_synthetic
ORDER BY kind, id"""},
    {"id": "ai-review-queue", "title": "AI-extracted values and their review",
     "description": "Values the AI pipeline read from company reports, by review status.",
     "sql": """SELECT status, count(*) AS items, count(DISTINCT source_id) AS sources
FROM review_item
GROUP BY status
ORDER BY items DESC"""},
    {"id": "gwp-factors", "title": "Climate factors",
     "description": "Characterisation factors: kg CO2e per unit of each emission.",
     "sql": """SELECT c.impact_category_id, f.name AS flow, f.unit, c.value
FROM cf c
JOIN flow f ON f.id = c.flow_id
ORDER BY c.impact_category_id, c.value DESC"""},
    {"id": "supply-chain", "title": "What a process is made from",
     "description": "Inputs of primary aluminium with the process that supplies each one.",
     "sql": """SELECT f.name AS input, e.amount, f.unit, sp.name AS supplied_by
FROM exchange e
JOIN flow f ON f.id = e.flow_id
LEFT JOIN process sp ON sp.id = e.provider_process_id
WHERE e.process_id = 'aluminium-primary-in-2023' AND e.direction = 'input'
ORDER BY e.amount DESC"""},
]

_DECLARE = "DECLARE bq NO SCROLL CURSOR FOR "
_LEADING = re.compile(r"\A(?:\s+|--[^\n]*(?:\n|\Z)|/\*.*?\*/)*", re.DOTALL)
_ALLOWED_FIRST = ("select", "with", "values", "table", "(")


@router.get("/query/examples")
def query_examples():
    return EXAMPLES


def _line_col(text: str, pos: int) -> tuple[int, int]:
    before = text[:pos]
    return before.count("\n") + 1, pos - (before.rfind("\n") + 1) + 1


def _query_error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": message, **{k: v for k, v in extra.items() if v is not None}}, status_code=status)


@router.post("/query")
def query(body: Annotated[dict, Body()]):
    """Run one read-only SQL query. Body: {"sql": "...", "limit": 1000}.

    The statement is opened as a cursor (`DECLARE ... CURSOR FOR <sql>`) through the extended protocol, which
    PostgreSQL accepts only for a single SELECT, VALUES or TABLE statement, inside a read-only transaction, as the
    read-only login. Each of the three alone refuses a write; the login's grants also decide what can be read.
    The same holds with and without a connection pooler; the transaction is always rolled back, so a setting
    changed inside the query (set_config) does not outlast the request."""
    text = body.get("sql")
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(422, "sql is required")
    limit = body.get("limit", QUERY_MAX_ROWS)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise HTTPException(422, "limit must be a positive whole number")
    limit = min(limit, QUERY_MAX_ROWS)
    lead = len(text) - len(text.lstrip())              # error positions are reported in the text as submitted
    submitted, text = text, text.strip().rstrip(";").rstrip()
    if len(text) > QUERY_MAX_CHARS:
        raise HTTPException(400, f"the query is longer than {QUERY_MAX_CHARS} characters")
    if "\x00" in text:
        raise HTTPException(400, "the query contains a NUL character")
    first = text[_LEADING.match(text).end():].lower()
    if not first.startswith(_ALLOWED_FIRST):
        return _query_error(400, "only SELECT queries run here (SELECT, WITH, VALUES or TABLE): "
                                 "the console is read-only")
    t0 = time.perf_counter()
    try:
        with _Session() as conn:
            watchdog = threading.Timer(WATCHDOG_S, conn.cancel_safe)
            watchdog.daemon = True
            watchdog.start()
            try:
                with conn.cursor() as cur:
                    # binary=True makes psycopg use the extended protocol (PQsendQueryParams), which PostgreSQL
                    # accepts for exactly one statement, whatever the prepare setting: `prepare=True` alone is
                    # ignored behind a pooler (prepare_threshold=None, A-DEP-04), and the simple protocol would run
                    # `SELECT 1; COMMIT; BEGIN READ WRITE; ...`. prepare=False keeps both paths identical (an
                    # unnamed statement, nothing left on a pooler's shared server connection). DECLARE returns no
                    # rows, so the binary result format changes nothing; the FETCH below returns text. The newline
                    # keeps a trailing `-- comment` of the query from swallowing anything.
                    cur.execute(_DECLARE + text + "\n", prepare=False, binary=True)
                    cur.execute(f"FETCH FORWARD {limit + 1} FROM bq")
                    cols = [{"name": d.name, "type": _type_name(conn, d.type_code)} for d in cur.description]
                    data = cur.fetchall()
            finally:
                watchdog.cancel()
    except HTTPException as e:
        cause = e.__cause__
        if not isinstance(cause, psycopg.Error):
            raise
        pos = None
        if cause.diag and cause.diag.statement_position:
            p = int(cause.diag.statement_position) - 1 - len(_DECLARE)
            # "at end of input" is reported one past the newline added after the query: point at the end of the text
            pos = min(p, len(text)) + lead if 0 <= p <= len(text) + 1 else None
        line, col = _line_col(submitted, pos) if pos is not None else (None, None)
        return _query_error(e.status_code, e.detail, hint=cause.diag.message_hint if cause.diag else None,
                            sqlstate=cause.sqlstate, position=pos, line=line, column=col)
    truncated = len(data) > limit
    return {"columns": cols, "rows": [[_jsonable(v, CELL_MAX) for v in r] for r in data[:limit]],
            "row_count": min(len(data), limit), "truncated": truncated, "limit": limit,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)}


def _type_name(conn: psycopg.Connection, oid: int) -> str:
    t = conn.adapters.types.get(oid)
    return t.name if t else f"oid {oid}"
