"""Load a new hosted PostgreSQL database (Neon) with the same data as the local and offline seed (docs/deploy.md).

    DATABASE_URL='postgresql://<owner>:<password>@<endpoint>.<region>.aws.neon.tech/<db>?sslmode=require' \
    BHARATLCA_READER_PASSWORD='<a new long random password>' \
        python -m scripts.neon_load [--reset] [--sample]

DATABASE_URL is the database owner on the DIRECT endpoint (the host without "-pooler"): creating the schema and the
read-only login needs one session from start to end, which a transaction-mode pooler does not give.

Steps, all reused from the code the local database is built with:
  1. db/schema.sql, then db/migrations (db.connect.reset_schema -> db.migrate.apply): tables, the read-only login
     bharatlca_reader with BHARATLCA_READER_PASSWORD, its grants, the search index, the auth schema (002_auth),
     and the help text, indexes and rules of 004_upgrade. The `python -m db.migrate` after the seed ends with ANALYZE,
     so the planner and the admin Database page have row counts from the start.
  2. The seed of the offline image (scripts/offline_start.py): python -m db.seed.seed --reset --cs-a, i.e. the CS-A
     process templates and vehicle BOMs, reference data, sources and the human sign-offs of data/signoffs.csv.
     --sample adds the synthetic sample processes as well (python -m db.seed.seed --sample), as the local test
     setup does; the offline demo and the public site leave them out.
  3. Checks: row counts as the owner, and a test sign-in as the reader (it must see the data and must not see the
     auth or vault schemas).
  4. Prints the shape of DATABASE_READER_URL and DATABASE_URL to set on the host; never a password.

The script refuses a database that already holds vehicles or confidential supplier entries unless --reset is given,
because the reset drops schema public (the data, contributions, reviews and the audit log) and schema vault (the
confidential supplier entries, N8). Accounts in schema auth are kept by a reset.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from db.connect import READER_ROLE, is_local, is_pooled

COUNTS = ("process", "exchange", "flow", "provenance", "source", "vehicle", "bom_item", "cf", "grid_scenario")


def _host(conninfo: str) -> str:
    return str(conninfo_to_dict(conninfo).get("host") or "localhost")


def pooled_host(host: str) -> str:
    """Neon's pooled host: '-pooler' after the endpoint id (ep-abc-123.ap-southeast-1.aws.neon.tech ->
    ep-abc-123-pooler.ap-southeast-1.aws.neon.tech). Other hosts are returned unchanged."""
    first, dot, rest = host.partition(".")
    if host.endswith(".neon.tech") and first.startswith("ep-") and not first.endswith("-pooler"):
        return f"{first}-pooler{dot}{rest}"
    return host


def masked(conninfo: str, user: str | None = None, host: str | None = None) -> str:
    """The connection string with the password replaced by a placeholder (for printing)."""
    d = conninfo_to_dict(conninfo)
    user = user or d.get("user") or "<user>"
    host = host or d.get("host") or "localhost"
    port = f":{d['port']}" if d.get("port") else ""
    query = "&".join(f"{k}={d[k]}" for k in ("sslmode", "channel_binding") if d.get(k))
    return f"postgresql://{user}:<{user.upper()}_PASSWORD>@{host}{port}/{d.get('dbname', '<db>')}" \
           + (f"?{query}" if query else "")


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Create and load the hosted database (docs/deploy.md)")
    ap.add_argument("--reset", action="store_true", help="allow wiping a database that already holds data")
    ap.add_argument("--sample", action="store_true", help="also load the synthetic sample processes")
    a = ap.parse_args(argv)

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("set DATABASE_URL to the owner login on the direct (non-pooled) endpoint", file=sys.stderr)
        return 2
    host = _host(url)
    if is_pooled(url):
        print(f"{host} is a pooled endpoint: use the direct one (without '-pooler') to create the schema",
              file=sys.stderr)
        return 2
    password = os.environ.get("BHARATLCA_READER_PASSWORD")
    if not password and not is_local(host):
        print("set BHARATLCA_READER_PASSWORD: the password the read-only login will get", file=sys.stderr)
        return 2
    if password and len(password) < 16:
        print("BHARATLCA_READER_PASSWORD is shorter than 16 characters; use a long random one", file=sys.stderr)
        return 2

    with psycopg.connect(url, autocommit=True, connect_timeout=15) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_user, version()")
        who, version = cur.fetchone()
        print(f"connected to {host} as {who}: {version.split(',')[0]}")
        held = []
        for table, what in (("public.vehicle", "vehicles"), ("vault.entry", "confidential supplier entries")):
            cur.execute("SELECT to_regclass(%s) IS NOT NULL", (table,))
            if cur.fetchone()[0]:
                cur.execute(f"SELECT count(*) FROM {table}")                 # fixed table names above
                n = cur.fetchone()[0]
                if n:
                    held.append(f"{n} {what}")
        if held and not a.reset:
            print(f"this database already holds {' and '.join(held)}; run again with --reset to wipe schemas public "
                  "and vault (the data, contributions, reviews, audit log and confidential supplier entries) and "
                  "load it afresh (accounts in schema auth are kept)", file=sys.stderr)
            return 3

    # Steps 1 and 2: the same commands as the offline image's first start (scripts/offline_start.py). The seed's
    # --reset runs db/schema.sql and every migration, which creates the reader with BHARATLCA_READER_PASSWORD.
    env = {**os.environ, "DATABASE_URL": url}
    seed = [sys.executable, "-m", "db.seed.seed", "--reset", "--cs-a"] + (["--sample"] if a.sample else [])
    print("loading: " + " ".join(seed[1:]), flush=True)
    subprocess.run(seed, check=True, env=env)
    subprocess.run([sys.executable, "-m", "db.migrate"], check=True, env=env)

    # Step 3: checks.
    with psycopg.connect(url, autocommit=True) as conn, conn.cursor() as cur:
        counts = {}
        for t in COUNTS:
            cur.execute(f"SELECT count(*) FROM {t}")                     # fixed table names above
            counts[t] = cur.fetchone()[0]
        print("rows: " + ", ".join(f"{t} {n}" for t, n in counts.items()))
        from api.admin import reader_open_functions
        still_open = reader_open_functions(cur)
        if still_open:                       # a managed database may refuse 005_reader_functions.sql's REVOKEs
            print("warning: the read-only login can still run " + ", ".join(still_open) + ": one explorer visitor "
                  "could see or stop another's queries (db/migrations/005_reader_functions.sql)", file=sys.stderr)
    reader = conninfo_to_dict(url)
    reader.update(user=READER_ROLE, password=password or None)
    if not password:                                                    # local database: development password
        from db.connect import DEV_READER_PASSWORD
        reader["password"] = DEV_READER_PASSWORD
    with psycopg.connect(make_conninfo("", **reader), autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM vehicle")
        seen = cur.fetchone()[0]
        cur.execute("SELECT nspname, has_schema_privilege(current_user, oid, 'USAGE') FROM pg_namespace "
                    "WHERE nspname IN ('auth', 'vault')")
        usage = dict(cur.fetchall())
        auth_ok, vault_ok = usage.get("auth", False), usage.get("vault", False)
        cur.execute("SELECT current_setting('default_transaction_read_only')")
        ro = cur.fetchone()[0]
    print(f"reader check: sees {seen} vehicles; auth schema {'VISIBLE' if auth_ok else 'hidden'}; "
          f"vault schema {'VISIBLE' if vault_ok else 'hidden'}; read-only by default: {ro}")
    if seen != counts["vehicle"] or auth_ok or vault_ok or ro != "on":
        print("the read-only login is not set up as expected; see db/migrations/001_explorer.sql", file=sys.stderr)
        return 1

    # Step 4: what to set on the host. Passwords are never printed.
    print("\nSet these on the API host (docs/deploy.md, step 4):")
    print(f"  DATABASE_URL         = {masked(url, host=pooled_host(host))}")
    print(f"  DATABASE_READER_URL  = {masked(url, user=READER_ROLE, host=pooled_host(host))}")
    if pooled_host(host) != host:
        print("  (both use the pooled host, with '-pooler'; this script used the direct one)")
    print("Next: create the first admin with the same DATABASE_URL and BHARATLCA_READER_PASSWORD (docs/deploy.md, "
          "step 3):\n  docker compose exec -T -e DATABASE_URL -e BHARATLCA_READER_PASSWORD api "
          "python -m api.auth create-admin --email ... --name ...")
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
