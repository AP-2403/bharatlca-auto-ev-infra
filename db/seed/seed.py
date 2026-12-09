"""Seed reference data: impact categories, characterisation factors, grid scenarios.

    python -m db.seed.seed            # seed into $DATABASE_URL
    python -m db.seed.seed --reset    # drop + recreate schema first (dev only)
    python -m db.seed.seed --reset --sample   # also load the synthetic Day 1 toy system
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import psycopg

from db.connect import connect, reset_schema

HERE = Path(__file__).resolve().parent
SOURCES_CSV = HERE.parents[1] / "data" / "sources.csv"

IMPACT_CATEGORIES = [
    ("gwp100", "IPCC AR6 GWP100", "Climate change, GWP100 (total)", "kg CO2e"),
]

GRID_SCENARIOS = [
    ("slow", "Slow decarbonisation: CEA/NEP trajectory with delayed RE additions"),
    ("planned", "Planned: CEA National Electricity Plan trajectory"),
    ("accelerated", "Accelerated: faster RE build-out and coal retirement"),
]


def seed_reference(conn: psycopg.Connection) -> int:
    """Insert categories, scenarios and the CFs whose flows exist. Returns number of CFs."""
    n = 0
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO impact_category (id, method, name, unit) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            IMPACT_CATEGORIES)
        cur.executemany(
            "INSERT INTO grid_scenario (id, description) VALUES (%s,%s) ON CONFLICT DO NOTHING", GRID_SCENARIOS)
        cur.execute("SELECT id FROM flow WHERE kind = 'elementary'")
        flows = {r[0] for r in cur.fetchall()}
        with (HERE / "cf_ipcc_ar6_gwp100.csv").open() as fh:
            for row in csv.DictReader(fh):
                if row["flow_id"] in flows:
                    cur.execute(
                        """INSERT INTO cf (impact_category_id, flow_id, value) VALUES (%s,%s,%s)
                           ON CONFLICT (impact_category_id, flow_id) DO UPDATE SET value = EXCLUDED.value""",
                        (row["impact_category_id"], row["flow_id"], float(row["value"])))
                    n += 1
    return n


def seed_sources(conn: psycopg.Connection, path: Path = SOURCES_CSV) -> int:
    """Register every 'loaded' source of data/sources.csv (the controlled register checked by scripts/check_sources.py)."""
    n = 0
    with conn.transaction(), conn.cursor() as cur, path.open() as fh:
        for r in csv.DictReader(fh):
            if r["status"] != "loaded":
                continue
            from scripts.build_documents import primary
            cur.execute(
                """INSERT INTO source (id, title, publisher, url, tier, licence, sha256, notes)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                (r["id"], r["title"], r["publisher"], r["url"] or None, int(r["tier"]), r["licence"],
                 primary().get(r["id"]), r["notes"]))
            n += cur.rowcount
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--cs-a", action="store_true", help="load the CS-A process templates and vehicle BOMs (data/templates)")
    a = ap.parse_args()
    with connect() as conn:
        if a.reset:
            reset_schema(conn)
        if a.sample:
            from ingestion.templates_loader import load_process_template
            out = load_process_template(conn, json.loads((HERE / "sample_synthetic.json").read_text()))
            print(f"sample: {len(out['processes'])} processes, {out['exchanges']} exchanges")
        if a.cs_a:                                   # same order as tests/test_catalogue.py
            from ingestion.templates_loader import load_bom_template, load_process_template
            from validation import cs_a_production as csp
            n_p = n_e = 0
            for t in csp.templates():
                out = load_process_template(conn, t)
                n_p, n_e = n_p + len(out["processes"]), n_e + out["exchanges"]
            print(f"CS-A templates: {n_p} processes, {n_e} exchanges")
        print(f"reference data: {seed_reference(conn)} characterisation factors, {seed_sources(conn)} sources")
        if a.cs_a:
            for v in csp.vehicles():
                load_bom_template(conn, v)
            print(f"CS-A vehicles: {len(csp.vehicles())} BOMs")
            from ingestion import signoffs
            so = signoffs.apply(conn)                # human sign-offs kept in data/signoffs.csv (A-PV-02)
            print(f"sign-offs re-applied: {sum(n for *_, n in so['applied'])} values of {len(so['applied'])} sources"
                  + (f"; changed since sign-off, approve again: {', '.join(so['stale'])}" if so["stale"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
