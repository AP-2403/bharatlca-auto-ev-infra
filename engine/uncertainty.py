"""Monte Carlo for the vehicle life cycle (Round 1 PDF §4.4).

    "Pedigree scores are converted to log-normal uncertainty [17] and propagated by Monte Carlo (n >= 1000) with
     common random numbers across alternatives. Results are reported per grid scenario as median, 90% interval and
     P(A < B). [...] Grid trajectories are treated as scenarios, not sampled."

How
- Background LCI: every exchange is lognormal (median = amount, sigma_ln from its pedigree, integration/pedigree.py),
  drawn with the key (seed, exchange id) as in engine/lca.py. Per run r we solve A_r^T q_r = B_r^T c once: q_r is the
  life-cycle GWP of one unit of every process, so any demand (production parts, maintenance, a battery) scores as
  q_r . f. One factorisation per run serves every stage and every alternative.
- Use phase: rho and the fuel pathway rows are sampled; the grid is not (PDF), see A-U-17.
- Common random numbers: a parameter has one key (exchange id, or a name such as 'rho' or 'fuel:petrol:wtt'), so
  two alternatives that share it get the same draw. P(A < B) is then the share of paired runs with A < B.

Assumptions register:
  A-U-15  Real-world factor rho ~ triangular(min, mode = default, max) over RHO_RANGE (A-U-02). One uniform draw
          drives all powertrains (comonotone): a driver/climate that raises one car's rho raises the others'. A
          user-set real_world_factor is held fixed.
  A-U-16  Fuel pathway rows (fuels/pathways.csv, g CO2e/MJ per pathway and component) are lognormal with the GSD of
          their pedigree (default basic uncertainty 1.05). The rows' low/high columns are scenario bounds (feedstock
          and boiler choices), already offered as scenario options, so they are not sampled on top. The blend and
          CNG equations are linear in the rows, so each run is the base value plus gradient x perturbation (checked
          against a direct recalculation in tests). Methane slip is held at its default (A-N2-05).
  A-U-17  The grid layer is not sampled (PDF §4.4: grid trajectories are scenarios). The BEV use stage therefore
          carries only rho uncertainty; the station-level grid factors have no pedigree record yet (N4 gap).
  A-U-18  Break-even km is summarised over the runs in which A crosses below B within the lifetime;
          p_breakeven_within_lifetime gives the share of such runs. Its Distribution.n is that number of runs.
  A-U-19  BOM masses, lab energy (type-approval values), lifetime and annual km are not sampled: they are declared
          or scenario inputs (lifetime is a scenario option).
"""
from __future__ import annotations

import zlib
from collections.abc import Callable
from functools import cache

import numpy as np
import pandas as pd
import scipy.sparse.linalg as spla

from engine.lca import System
from engine.lifecycle import RHO_RANGE, UseInputs, annual_use, battery_demand, maintenance_demand
from engine.memo import shared_cache
from engine.usephase import annual_km
from engine.vehicle import demand_by_component, producers

N_RUNS = 1000
SEED = 42
_PARAM = 0x5EED            # keeps named-parameter streams apart from the exchange-id streams of engine/lca.py
Q_CACHE = 6                # sampled intensity tables kept (system, category, n, seed): about 2.5 MB per 1000 runs


def _rng(seed: int, name: str) -> np.random.Generator:
    return np.random.default_rng([seed, _PARAM, zlib.crc32(name.encode())])


# ---------------------------------------------------------------------------------------------- background LCI
def intensities(system: System, category: str = "gwp100", n: int = N_RUNS, seed: int = SEED) -> np.ndarray:
    """(n, processes): sampled life-cycle score of one reference unit of each process. Cached per system/n/seed: the
    last Q_CACHE tables, computed once even when several requests ask at the same time (engine/memo.py)."""
    return _intensities(_Same(system), category, int(n), int(seed))


class _Same:
    """Cache key for an object by identity; holding it keeps the object alive, so its id cannot be reused."""
    __slots__ = ("obj",)

    def __init__(self, obj):
        self.obj = obj

    def __hash__(self) -> int:
        return id(self.obj)

    def __eq__(self, other) -> bool:
        return isinstance(other, _Same) and other.obj is self.obj


@shared_cache(maxsize=Q_CACHE)
def _intensities(ref: _Same, category: str, n: int, seed: int) -> np.ndarray:
    system = ref.obj
    k = system.categories.index(category)
    T = system._draws(system._tech, n, seed)
    Bd = system._draws(system._bio, n, seed)
    Q = np.empty((n, len(system.processes)))
    for r in range(n):
        A, B, C = system.matrices(T[:, r], Bd[:, r])
        Q[r] = np.atleast_1d(spla.splu(A.T.tocsc()).solve(np.asarray(B.T @ C[k]).ravel()))
    Q.flags.writeable = False             # shared by every request: nobody may change it in place
    return Q


def deterministic_intensities(system: System, category: str = "gwp100") -> np.ndarray:
    A, B, C = system.matrices()
    k = system.categories.index(category)
    return np.atleast_1d(spla.splu(A.T.tocsc()).solve(np.asarray(B.T @ C[k]).ravel()))


def demand_vector(system: System, demand: dict[str, float]) -> np.ndarray:
    return system.demand_vector(demand) if demand else np.zeros(len(system.processes))


# ---------------------------------------------------------------------------------------------- use phase
def triangular(u: np.ndarray, lo: float, mode: float, hi: float) -> np.ndarray:
    """Inverse CDF of the triangular distribution."""
    if not lo <= mode <= hi:
        raise ValueError("triangular needs lo <= mode <= hi")
    if hi == lo:
        return np.full_like(u, mode, dtype=float)
    fc = (mode - lo) / (hi - lo)
    return np.where(u < fc, lo + np.sqrt(u * (hi - lo) * (mode - lo)),
                    hi - np.sqrt((1 - u) * (hi - lo) * (hi - mode)))


def rho_samples(cls: str, mode: float, n: int = N_RUNS, seed: int = SEED, fixed: bool = False) -> np.ndarray:
    """A-U-15."""
    if fixed or n == 1:
        return np.full(n, mode)
    lo, hi = RHO_RANGE[cls]
    return triangular(_rng(seed, "rho").random(n), min(lo, mode), mode, max(hi, mode))


@cache
def _pathways() -> pd.DataFrame:
    from fuels.e20 import pathways
    return pathways()


@cache
def fuel_terms(ci: Callable[[pd.DataFrame], float]) -> tuple[float, list[tuple[str, float, float]]]:
    """ci(pathways) = base + sum_i a_i (m_i - 1) for row multipliers m_i (ci is linear in the rows, A-U-16).
    Returns (base, [(row key 'fuel:<pathway>:<component>', a_i = gradient x value, ln GSD_i)]) for rows that matter."""
    df = _pathways()
    base = ci(df)
    terms = []
    for i, r in enumerate(df.itertuples()):
        bumped = df.copy()
        bumped.iloc[i, bumped.columns.get_loc("value_g_per_mj")] = r.value_g_per_mj + 1.0
        g = ci(bumped) - base
        if g and r.value_g_per_mj:
            terms.append((f"fuel:{r.pathway}:{r.component}", g * r.value_g_per_mj, float(np.log(r.gsd))))
    return base, terms


def fuel_ci_samples(ci: Callable[[pd.DataFrame], float], n: int = N_RUNS, seed: int = SEED) -> np.ndarray:
    """A-U-16: samples of ci(pathways table) in its own units, each row lognormal with its pedigree GSD."""
    base, terms = fuel_terms(ci)
    out = np.full(n, base)
    if n == 1:
        return out
    for key, a, s in terms:
        out += a * (np.exp(s * _rng(seed, key).standard_normal(n)) - 1.0)
    return out


# ---------------------------------------------------------------------------------------------- life cycle
def life_cycle_mc(system: System, vehicle: dict, bom: list[dict], u: UseInputs, repl: dict, *,
                  rho_mode: float, rho_fixed: bool, fuel_ci: Callable[[pd.DataFrame], float] | None,
                  cls: str, n: int = N_RUNS, seed: int = SEED, n_battery_replacements: float = 0.0,
                  assembly_process: str | None = None, eol: float | np.ndarray = 0.0, category: str = "gwp100",
                  battery_shift: float = 0.0, refrigerant: float = 0.0,
                  distribution: float | np.ndarray = 0.0) -> dict:
    """Same stages as engine.lifecycle.life_cycle, as arrays of n runs, plus production by component and the
    cumulative curve per run. n = 1 reproduces the deterministic result exactly (tested)."""
    Q = deterministic_intensities(system, category)[None, :] if n == 1 else intensities(system, category, n, seed)
    prod = producers(system)
    parts = demand_by_component(vehicle, bom, prod, assembly_process)
    by_comp = {c: Q @ demand_vector(system, d) for c, d in parts.items()}
    if battery_shift:                                             # CS-B cell origin, per traction battery (A-B-06)
        by_comp["cells"] = by_comp.get("cells", np.zeros(Q.shape[0])) + battery_shift
    production = sum(by_comp.values())
    maint = Q @ demand_vector(system, maintenance_demand(bom, repl, u.lifetime_km, prod)) + refrigerant   # A-N7-12
    bd = battery_demand(system, vehicle, bom, assembly_process)
    batt = (n_battery_replacements * (Q @ demand_vector(system, bd) + battery_shift) if bd and n_battery_replacements
            else np.zeros(n))

    use_det = annual_use(vehicle, u)                              # (L,) at rho = u.rho, base fuel
    rho = rho_samples(cls, rho_mode, n, seed, rho_fixed)
    scale = rho / u.rho
    if fuel_ci is not None:
        ci = fuel_ci_samples(fuel_ci, n, seed)
        scale = scale * ci / fuel_ci(_pathways())
    use_y = scale[:, None] * use_det[None, :]                    # (n, L): use is linear in rho and fuel CI
    d = annual_km(u.lifetime_km, u.lifetime_years)
    per_km_extra = (maint + batt) / u.lifetime_km
    km = np.concatenate([[0.0], np.cumsum(d)])
    dist = np.broadcast_to(np.asarray(distribution, dtype=float), (n,)).copy()     # engine/logistics.py
    upfront = production + dist
    cum = np.concatenate([upfront[:, None], upfront[:, None] + np.cumsum(use_y + per_km_extra[:, None] * d, axis=1)],
                         axis=1)
    cum[:, -1] += eol
    stages = {"production": production, "distribution": dist, "use": use_y.sum(axis=1), "maintenance": maint,
              "battery_replacement": batt, "end_of_life": np.broadcast_to(np.asarray(eol, dtype=float), (n,)).copy()}
    return {"stages": stages, "by_component": by_comp, "total": sum(stages.values()), "km": km, "cumulative": cum}


def breakeven_runs(km: np.ndarray, cum_a: np.ndarray, cum_b: np.ndarray) -> np.ndarray:
    """Break-even km per paired run (NaN where A is not lower at end of life); vectorised engine.usephase.breakeven_km."""
    diff = cum_a - cum_b                                         # (n, L+1)
    out = np.full(diff.shape[0], np.nan)
    lower = diff[:, -1] < 0
    # last index i with diff[i-1] >= 0 (the final upward-to-below crossing); none -> lower over the whole life
    above = diff[:, :-1] >= 0
    any_above = above.any(axis=1)
    last = diff.shape[1] - 2 - np.argmax(above[:, ::-1], axis=1)   # index i-1 of the last non-negative point
    rows = np.where(lower & any_above)[0]
    i0 = last[rows]
    a, b = diff[rows, i0], diff[rows, i0 + 1]
    t = a / (a - b)
    out[rows] = km[i0] + t * (km[i0 + 1] - km[i0])
    out[lower & ~any_above] = 0.0
    return out
