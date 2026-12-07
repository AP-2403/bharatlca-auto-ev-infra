"""Conflicting sources (Round 1 PDF §5, Integration): "Conflicting sources are kept side by side; the
higher-quality value is used and the spread feeds the uncertainty."

A process-template exchange may carry `candidates`: further values of the same exchange from other sources, each with
its own amount, unit, pedigree and provenance. resolve() pools the exchange's own value with its candidates and

  * selects the candidate with the best (lowest) mean pedigree score; ties go to the lower source tier, then to the
    value listed first (A-INT-01);
  * converts every candidate to the selected unit and adds the spread of their logarithms to the selected value's
    pedigree uncertainty: sigma_ln = sqrt(sigma_pedigree^2 + s_ln^2), with s_ln the sample standard deviation of
    ln|amount| (A-INT-02).

The loader stores every candidate in `exchange_candidate` with the selected one flagged, so the Provenance page shows
all of them; the engine (engine/from_templates.py, engine/from_db.py through `exchange.gsd`) uses the selected amount
and the widened uncertainty.

Assumptions register:
  A-INT-01  "Higher quality" = lower mean of the five pedigree scores; ties to the lower source tier (Tier 1 official
          Indian first), then to the order in the template.
  A-INT-02  The spread enters as an extra independent log-normal term; candidates of opposite sign or zero amount are
          rejected by the integration checks (a sign conflict is a modelling error, not data spread).
"""
from __future__ import annotations

import csv
import math
from functools import cache
from pathlib import Path

from integration import units
from integration.pedigree import DEFAULT_BASIC_UNCERTAINTY, Pedigree, sigma_ln

SOURCES = Path(__file__).resolve().parents[1] / "data" / "sources.csv"
FIELDS = ("amount", "unit", "pedigree", "provenance", "basic_uncertainty")


@cache
def _tiers() -> dict[str, int]:
    with SOURCES.open() as f:
        return {r["id"]: int(r["tier"]) for r in csv.DictReader(f)}


def dqi_mean(ped: dict) -> float:
    return sum(ped.values()) / len(ped)


def pool(ex: dict) -> list[dict]:
    """The exchange's own value followed by its candidates, each as {amount, unit, pedigree, provenance, ...}."""
    own = {k: ex[k] for k in FIELDS if k in ex}
    return [own, *({k: c[k] for k in FIELDS if k in c} for c in ex.get("candidates", []))]


def check(ex: dict, flow_unit: str | None = None) -> list[str]:
    """Problems with an exchange's candidates (empty list = fine)."""
    errs = []
    vals = pool(ex)
    for i, c in enumerate(vals):
        try:
            v = units.convert(c["amount"], c["unit"], vals[0]["unit"])
        except Exception as e:  # noqa: BLE001 - reported, not raised
            errs.append(f"candidate {i}: unit {c['unit']!r} not convertible to {vals[0]['unit']!r} ({e})")
            continue
        if len(vals) > 1 and (v == 0 or (v > 0) != (vals[0]["amount"] > 0)):
            errs.append(f"candidate {i}: amount {c['amount']} {c['unit']} is zero or of opposite sign (A-INT-02)")
    return errs


def resolve(ex: dict) -> dict:
    """The exchange with the selected candidate's value, `spread_sigma` and `candidates` flagged `selected`.
    An exchange without candidates is returned unchanged (spread_sigma 0)."""
    vals = pool(ex)
    if len(vals) == 1:
        return {**ex, "spread_sigma": 0.0}
    tiers = _tiers()
    best = min(range(len(vals)), key=lambda i: (dqi_mean(vals[i]["pedigree"]),
                                                 tiers.get(vals[i]["provenance"]["source_id"], 9), i))
    sel = vals[best]
    logs = [math.log(abs(units.convert(c["amount"], c["unit"], sel["unit"]))) for c in vals]
    mu = sum(logs) / len(logs)
    s = math.sqrt(sum((x - mu) ** 2 for x in logs) / (len(logs) - 1))
    out = {k: v for k, v in ex.items() if k not in FIELDS and k != "candidates"}
    out |= sel
    out["spread_sigma"] = s
    out["candidates"] = [{**c, "selected": i == best, "dqi_mean": dqi_mean(c["pedigree"])} for i, c in enumerate(vals)]
    return out


def exchange_sigma(ex: dict) -> float:
    """ln(GSD) of a (resolved) exchange: pedigree part combined with the candidate spread (A-INT-02)."""
    sp = sigma_ln(Pedigree(**ex["pedigree"]), ex.get("basic_uncertainty", DEFAULT_BASIC_UNCERTAINTY))
    return math.hypot(sp, ex.get("spread_sigma", 0.0))
