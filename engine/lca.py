"""Matrix LCA (PDF §4.3): s = A^-1 f, g = B s, h = C g  [Heijungs & Suh 2002].

This module is the reference implementation the CI tests check against hand calculations.
`engine/bw.py` wraps the same matrices as Brightway 2.5 datapackages for bw2calc;
both must give identical results (tested).

Conventions
- One column per process; each process has exactly one reference product (allocation is
  resolved before data enters the DB, PDF §4.1). A[j, j] = reference amount.
- A technosphere input of process j supplied by process i: A[i, j] -= amount.
- B[e, j] = amount of elementary flow e per process j (emissions and resources positive).
- C[k, e] = characterisation factor of flow e for impact category k.

Monte Carlo (PDF §4.4): every non-reference exchange is lognormal with median = amount and
sigma_ln from its pedigree. Random draws are keyed by (seed, exchange id), so two alternatives
that share an exchange get the same draw: common random numbers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla


class ModelError(ValueError):
    pass


@dataclass
class Exchange:
    id: int
    process_id: str
    flow_id: str
    direction: str            # 'input' | 'output'
    amount: float
    kind: str                 # 'technosphere' | 'elementary'
    provider_process_id: str | None = None
    sigma_ln: float = 0.0     # ln(gsd)


@dataclass
class Process:
    id: str
    reference_flow: str
    reference_amount: float = 1.0
    is_synthetic: bool = False
    state_code: str = "IN"
    gapfill_level: int = 1
    year: int | None = None


@dataclass
class System:
    processes: list[Process]
    exchanges: list[Exchange]
    cfs: dict[str, dict[str, float]] = field(default_factory=dict)  # category -> flow -> CF

    def __post_init__(self) -> None:
        self.p_index = {p.id: j for j, p in enumerate(self.processes)}
        if len(self.p_index) != len(self.processes):
            raise ModelError("duplicate process id")
        bio_flows = sorted({e.flow_id for e in self.exchanges if e.kind == "elementary"})
        self.e_index = {f: i for i, f in enumerate(bio_flows)}
        self.categories = sorted(self.cfs)
        self._resolve_providers()
        self._tech = [e for e in self.exchanges if e.kind == "technosphere"]
        self._bio = [e for e in self.exchanges if e.kind == "elementary"]

    # ------------------------------------------------------------------ build
    def _resolve_providers(self) -> None:
        producers: dict[str, list[str]] = {}
        for p in self.processes:
            producers.setdefault(p.reference_flow, []).append(p.id)
        for e in self.exchanges:
            if e.kind != "technosphere":
                continue
            if e.direction == "output":
                ref = self.processes[self.p_index[e.process_id]].reference_flow
                if e.flow_id != ref:
                    raise ModelError(f"process {e.process_id}: co-product {e.flow_id} not allowed (allocate first)")
                continue
            if e.provider_process_id is None:
                cands = producers.get(e.flow_id, [])
                if len(cands) > 1:   # several suppliers: PDF §5 gap-filling order (integration/gapfill.py)
                    from integration.gapfill import select_provider
                    me = self.processes[self.p_index[e.process_id]]
                    pick = select_provider([self.processes[self.p_index[c]] for c in cands], me.state_code, me.year)
                    cands = [pick.id] if pick else []
                if len(cands) != 1:
                    raise ModelError(
                        f"exchange {e.id}: {len(cands)} providers for {e.flow_id}; set provider_process_id")
                e.provider_process_id = cands[0]
            if e.provider_process_id not in self.p_index:
                raise ModelError(f"exchange {e.id}: provider {e.provider_process_id} not in system")

    def matrices(self, tech_amounts: np.ndarray | None = None, bio_amounts: np.ndarray | None = None):
        n, m = len(self.processes), len(self.e_index)
        rows, cols, vals = [], [], []
        for p in self.processes:
            j = self.p_index[p.id]
            rows.append(j); cols.append(j); vals.append(p.reference_amount)
        ta = tech_amounts if tech_amounts is not None else np.array([e.amount for e in self._tech])
        for e, a in zip(self._tech, ta):
            if e.direction == "output":
                continue  # reference output already on the diagonal
            rows.append(self.p_index[e.provider_process_id]); cols.append(self.p_index[e.process_id]); vals.append(-a)
        A = sp.csc_matrix((vals, (rows, cols)), shape=(n, n))

        ba = bio_amounts if bio_amounts is not None else np.array([e.amount for e in self._bio])
        B = sp.csc_matrix(
            (ba, ([self.e_index[e.flow_id] for e in self._bio], [self.p_index[e.process_id] for e in self._bio])),
            shape=(m, n))

        C = np.zeros((len(self.categories), m))
        for k, cat in enumerate(self.categories):
            for f, v in self.cfs[cat].items():
                if f in self.e_index:
                    C[k, self.e_index[f]] = v
        return A, B, C

    def demand_vector(self, demand: dict[str, float]) -> np.ndarray:
        f = np.zeros(len(self.processes))
        for pid, amt in demand.items():
            if pid not in self.p_index:
                raise ModelError(f"demand for unknown process {pid}")
            f[self.p_index[pid]] = amt
        return f

    # ------------------------------------------------------------------ solve
    def solve(self, demand: dict[str, float]) -> Result:
        A, B, C = self.matrices()
        f = self.demand_vector(demand)
        s = spla.spsolve(A, f) if A.shape[0] > 1 else np.array([f[0] / A[0, 0]])
        s = np.atleast_1d(s)
        g = B @ s
        h = C @ g
        contrib = (C @ B.toarray()) * s  # categories x processes: process contributions (hotspots)
        return Result(self, s, g, h, contrib)

    # ------------------------------------------------------------------ uncertainty
    def _draws(self, exchanges: list[Exchange], n: int, seed: int) -> np.ndarray:
        out = np.empty((len(exchanges), n))
        for i, e in enumerate(exchanges):
            if e.sigma_ln <= 0 or (e.kind == "technosphere" and e.direction == "output"):
                out[i] = e.amount
                continue
            z = np.random.default_rng([seed, e.id]).standard_normal(n)
            out[i] = e.amount * np.exp(e.sigma_ln * z)  # median = amount; sign preserved
        return out

    def monte_carlo(self, demand: dict[str, float], category: str, n: int = 1000, seed: int = 42) -> np.ndarray:
        k = self.categories.index(category)
        f = self.demand_vector(demand)
        T = self._draws(self._tech, n, seed)
        Bd = self._draws(self._bio, n, seed)
        out = np.empty(n)
        for r in range(n):
            A, B, C = self.matrices(T[:, r], Bd[:, r])
            s = spla.spsolve(A, f) if A.shape[0] > 1 else np.array([f[0] / A[0, 0]])
            out[r] = (C[k] @ (B @ np.atleast_1d(s)))
        return out


@dataclass
class Result:
    system: System
    supply: np.ndarray
    inventory: np.ndarray
    scores: np.ndarray
    contributions: np.ndarray

    def score(self, category: str) -> float:
        return float(self.scores[self.system.categories.index(category)])

    def hotspots(self, category: str, top: int = 10) -> list[tuple[str, float]]:
        row = self.contributions[self.system.categories.index(category)]
        order = np.argsort(-np.abs(row))[:top]
        return [(self.system.processes[j].id, float(row[j])) for j in order if row[j] != 0]


def summarise(samples: np.ndarray, unit: str) -> dict:
    """Distribution object as defined in contracts/api/openapi.yaml."""
    return {
        "median": float(np.median(samples)),
        "mean": float(np.mean(samples)),
        "p5": float(np.percentile(samples, 5)),
        "p95": float(np.percentile(samples, 95)),
        "unit": unit,
        "n": int(samples.size),
    }
