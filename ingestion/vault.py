"""N8 (stretch): confidential supplier-data vault (Round 1 PDF Table 3: "a confidential supplier-data vault (publish
only aggregates of >= 5 contributors)"; §3: "confidential supplier data stays in a separate vault").

Suppliers submit one number per product: its cradle-to-gate GHG (kg CO2e per unit) or its electricity use (kWh per
unit), for a reference year. Entries live in the separate PostgreSQL schema `vault`, which no public route reads row by
row; contributors are stored only as a salted hash of their name. What leaves the vault is an aggregate per
(product, metric, unit, year), and only when

  * at least MIN_CONTRIBUTORS (5) distinct contributors reported it, and
  * no single contributor makes up more than DOMINANCE (60 %) of the summed value (A-N8-02).

A published aggregate gives n, the mean of the contributors' values and the coefficient of variation (no minimum,
maximum or percentiles, which could reveal a single company's value). It can be turned into an ordinary process
template and sent through the five-step Contribute flow (checks, data-quality score, reviewer, release), so vault data
reaches the engine only as a reviewed aggregate.

Assumptions register:
  A-N8-01  Each contributor's entries for the same product, metric and year are averaged first, so one company counts
           once; the published mean is the unweighted mean over contributors (no production volumes are collected).
  A-N8-02  Dominance rule (n, k) = (1, 60 %): the largest contributor may not exceed 60 % of the sum, a common
           statistical-disclosure rule for business data; with n >= 5 this blocks an aggregate that is one firm's value
           in disguise.
  A-N8-03  A GHG aggregate enters the LCI as a single 'co2-fossil-air' output of the stated kg CO2e (gas split
           unknown), gap-filling level 1 if the year is within 3 years of the template year, else 2; an electricity
           aggregate is converted at the national life-cycle grid factor of its year (A-B-04; historical to 2025,
           planned after; years outside the grid table take its nearest year) and recorded in the quoted span. Pedigree: reliability 2 (verified-by-nobody
           company data), completeness by n (5-9: 3, 10+: 2), temporal / geographic / technological 1 / 1 / 2.
  A-N8-04  Prototype security: the salt comes from BHARATLCA_VAULT_SALT, and the schema is separated by name only. A
           hosted vault needs its own database role with no SELECT grant to the API role, encryption at rest and
           signed contributor tokens (P1, ICAT pilot).
  A-N8-05  Published values are rounded (the mean to 3 significant figures, the coefficient of variation to 2), and
           only editors and admins may read the aggregates (GET /vault/aggregates). Comparing an exact mean before
           and after one more supplier joins would give that supplier's value (v = 6 x mean6 - 5 x mean5); rounding
           turns that into a wide range. It does not stop it entirely: the contributor is free text, so one editor
           can still enter made-up companies beside a real one. Tying each contributor to an account, and
           publishing only at fixed times or when n reaches a new band, are left for a hosted vault (A-N8-04).
"""
from __future__ import annotations

import hashlib
import os
import statistics
from typing import Any

import psycopg

MIN_CONTRIBUTORS = 5
DOMINANCE = 0.60
MEAN_DIGITS = 3                                   # significant figures of a published mean (A-N8-05)
METRICS = {"gwp100_kg_co2e": "kg CO2e", "electricity_kwh": "kWh"}
UNITS = {"kg", "t", "item", "kWh"}
SOURCE_ID = "bharatlca-supplier-vault"

DDL = """
CREATE SCHEMA IF NOT EXISTS vault;
CREATE TABLE IF NOT EXISTS vault.entry (
    id               BIGSERIAL PRIMARY KEY,
    contributor_hash TEXT NOT NULL,
    product          TEXT NOT NULL,          -- product flow id, e.g. 'steel', 'li-ion-cells-bev'
    product_unit     TEXT NOT NULL,          -- per kg / t / item / kWh of product
    metric           TEXT NOT NULL CHECK (metric IN ('gwp100_kg_co2e', 'electricity_kwh')),
    value            DOUBLE PRECISION NOT NULL CHECK (value > 0),
    year             SMALLINT NOT NULL CHECK (year BETWEEN 2010 AND 2060),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


class VaultError(ValueError):
    pass


def ensure(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(DDL)


def contributor_hash(name: str) -> str:
    salt = os.environ.get("BHARATLCA_VAULT_SALT", "dev-only-salt")
    n = " ".join(name.lower().split())
    if not n:
        raise VaultError("contributor name is required")
    return hashlib.sha256(f"{salt}:{n}".encode()).hexdigest()


def submit(conn: psycopg.Connection, contributor: str, product: str, product_unit: str, metric: str, value: float,
           year: int) -> dict:
    """Store one confidential value; returns only a receipt (no value echo)."""
    if metric not in METRICS:
        raise VaultError(f"metric must be one of {sorted(METRICS)}")
    if product_unit not in UNITS:
        raise VaultError(f"product_unit must be one of {sorted(UNITS)}")
    if not (isinstance(value, int | float) and value > 0):
        raise VaultError("value must be a positive number")
    from validation import cs_a_production as csp
    flows = {f["id"] for t in csp.templates() for f in t["flows"]}
    if product not in flows:
        raise VaultError(f"unknown product flow {product!r} (use a catalogue flow id)")
    ensure(conn)
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO vault.entry (contributor_hash, product, product_unit, metric, value, year)
                       VALUES (%s,%s,%s,%s,%s,%s) RETURNING id, created_at""",
                    (contributor_hash(contributor), product, product_unit, metric, float(value), int(year)))
        rid, at = cur.fetchone()
    return {"receipt": rid, "received_at": at.isoformat(), "product": product, "metric": metric, "year": int(year)}


def _sig(x: float, digits: int) -> float:
    """x to `digits` significant figures."""
    return float(f"{x:.{digits}g}")


def _groups(conn: psycopg.Connection) -> dict[tuple, dict[str, list[float]]]:
    ensure(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT product, metric, product_unit, year, contributor_hash, value FROM vault.entry")
        out: dict[tuple, dict[str, list[float]]] = {}
        for prod, metric, unit, year, h, v in cur.fetchall():
            out.setdefault((prod, metric, unit, int(year)), {}).setdefault(h, []).append(float(v))
    return out


def _aggregate(key: tuple, by: dict[str, list[float]]) -> dict[str, Any]:
    per = [statistics.fmean(v) for v in by.values()]                       # A-N8-01
    n, mean = len(per), statistics.fmean(per)
    dominance = max(per) / sum(per)
    ok = n >= MIN_CONTRIBUTORS and dominance <= DOMINANCE
    prod, metric, unit, year = key
    out = {"key": f"{prod}|{metric}|{unit}|{year}", "product": prod, "metric": metric, "product_unit": unit,
           "year": year, "n_contributors": n, "publishable": ok}
    if ok:                                                                  # rounded: A-N8-05
        out |= {"mean": _sig(mean, MEAN_DIGITS), "cv": _sig(statistics.stdev(per) / mean if n > 1 else 0.0, 2),
                "value_unit": f"{METRICS[metric]} per {unit}"}
    else:
        out["withheld"] = (f"fewer than {MIN_CONTRIBUTORS} contributors" if n < MIN_CONTRIBUTORS
                           else f"one contributor exceeds {DOMINANCE:.0%} of the total")
    return out


def aggregates(conn: psycopg.Connection) -> list[dict]:
    """Every group; values only for publishable ones (withheld groups show n and the reason)."""
    return sorted((_aggregate(k, v) for k, v in _groups(conn).items()), key=lambda a: a["key"])


def to_template(conn: psycopg.Connection, key: str) -> dict:
    """A process template (contracts/templates/process.schema.json) from one publishable aggregate (A-N8-03)."""
    agg = next((a for a in aggregates(conn) if a["key"] == key), None)
    if agg is None:
        raise LookupError(f"no vault aggregate {key!r}")
    if not agg["publishable"]:
        raise VaultError(f"aggregate {key!r} is withheld: {agg['withheld']}")
    from validation import cs_a_production as csp
    tpl_year = max(p["year"] for t in csp.templates() for p in t["processes"])
    n = agg["n_contributors"]
    ped = {"reliability": 2, "completeness": 3 if n < 10 else 2, "temporal": 1, "geographic": 1, "technological": 2}
    prov = {"source_id": SOURCE_ID, "table_ref": f"vault aggregate {key}",
            "quoted_span": f"mean of {n} contributors, CV {agg['cv']:.2f}"}
    if agg["metric"] == "gwp100_kg_co2e":
        amount = agg["mean"]
    else:                                   # A-N8-03: kWh x national life-cycle grid factor of the year
        from engine import scenario as scn
        from engine.battery import india_ef
        years = scn.grid_table()["year"]
        gy = min(max(agg["year"], int(years.min())), int(years.max()))
        ef = india_ef(gy, "historical" if gy <= int(years.min()) else "planned")
        amount = agg["mean"] * ef
        prov["quoted_span"] += f"; {agg['mean']:.4g} kWh x national grid {gy} {ef:.3f} kg CO2e/kWh (A-B-04)"
    ex = {"flow_id": "co2-fossil-air", "direction": "output", "amount": amount, "unit": "kg",
          "pedigree": ped, "provenance": prov}
    pid = f"{agg['product']}-vault-{agg['metric'].split('_')[0]}-in-{agg['year']}"
    return {
        "template_version": "1.0", "submitter": "vault",
        "sources": [{"id": SOURCE_ID, "title": "BharatLCA-Auto confidential supplier vault (aggregates of >= 5)",
                     "publisher": "BharatLCA-Auto contributors", "tier": 2, "licence": "CC-BY-4.0"}],
        "flows": [next(f for t in csp.templates() for f in t["flows"] if f["id"] == i)
                  for i in (agg["product"], "co2-fossil-air")],
        "processes": [{"id": pid, "name": f"{agg['product']}, Indian supplier average ({n} contributors), {agg['year']}",
                       "reference_flow_id": agg["product"], "reference_amount": 1, "reference_unit": agg["product_unit"],
                       "state_code": "IN", "year": agg["year"],
                       "tech_route": f"supplier vault aggregate (A-N8-03), {agg['metric']}",
                       "gapfill_level": 1 if abs(agg["year"] - tpl_year) <= 3 else 2, "exchanges": [ex]}],
    }
