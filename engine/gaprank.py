"""N4 data-gap ranking, Round 1 PDF Eq. (2):

    Priority_i = S_T,i * ((DQI_i - 1) / 4) / kappa_i

  S_T,i   total Sobol index of parameter group i (engine/sensitivity.py)
  DQI_i   mean pedigree score, 1 = best ... 5 = worst
  kappa_i collection-cost class, 1 = public data ... 5 = measurement campaign

A screening heuristic, not a formal value-of-information estimate (PDF §4.4).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GapInput:
    parameter: str
    sobol_total: float
    dqi: float
    cost_class: int
    suggested_source: str = ""


def priority(sobol_total: float, dqi: float, cost_class: int) -> float:
    if not 1.0 <= dqi <= 5.0:
        raise ValueError("DQI must be in [1, 5]")
    if cost_class not in (1, 2, 3, 4, 5):
        raise ValueError("cost class must be 1..5")
    if sobol_total < 0:
        raise ValueError("Sobol total index must be >= 0")
    return sobol_total * ((dqi - 1.0) / 4.0) / cost_class


def rank(items: list[GapInput], top: int | None = None) -> list[dict]:
    """DataGap objects as defined in contracts/api/openapi.yaml, highest priority first."""
    scored = sorted(
        ({"parameter": g.parameter, "sobol_total": g.sobol_total, "dqi": g.dqi,
          "cost_class": g.cost_class, "priority": priority(g.sobol_total, g.dqi, g.cost_class),
          "suggested_source": g.suggested_source} for g in items),
        key=lambda d: d["priority"], reverse=True)
    for i, d in enumerate(scored, 1):
        d["rank"] = i
    return scored[:top] if top else scored
