"""Global sensitivity and the N4 data-gap ranking for CS-A and CS-B (Round 1 PDF §4.4, Eq. 2).

    "After Morris screening, Sobol indices are computed on 20-50 grouped parameters [26, 27]. Grid trajectories are
     treated as scenarios, not sampled. Data gaps are then ranked as Priority_i = S_T,i (DQI_i - 1)/4 / kappa_i."

Parameters are exactly those the Monte Carlo varies (engine/uncertainty.py): every LCI exchange with a pedigree
(lognormal), the real-world factor rho (triangular, one shared draw) and the fuel pathway rows (lognormal). Each is
one SALib input on [0, 1] mapped through its inverse CDF, so Sobol and Monte Carlo describe the same model.

Assumptions register:
  A-G-01  Groups: one per LCI process ('lci:<process>', all its exchanges), 'use:rho', and one per fuel family
          ('fuel:petrol', 'fuel:ethanol' = all feedstock rows, 'fuel:cng'). A group is a unit of data collection:
          one new source replaces the whole process or fuel family.
  A-G-02  Collection-cost class kappa and the suggested source per group come from data/gap_cost_class.csv (first
          matching pattern): 1 public data already in the pipeline, 2 public but not yet extracted, 3 supplier or
          industry-association data on request, 4 commissioned study, 5 measurement campaign. Judgement, listed
          for review.
  A-G-03  Outputs: life-cycle kg CO2e of each of the four CS-A cars in the base case (Maharashtra, 2026, planned grid,
          home-night charging). S_T,i is the largest total index over the four outputs: a gap matters if it matters
          for any car.
  A-G-04  Morris screening (r = 20 trajectories, 4 levels, inputs on the 2.5-97.5 % quantiles) on all individual
          parameters; a group's score is its members' largest mu* / output std. Groups are kept in score order:
          all with score >= 1 %, at least 20 and at most 50 (PDF: 20-50). Dropped parameters are fixed at
          their median.
  A-G-05  Sobol total indices with Saltelli/Jansen sampling (SALib), N = 512, first and total order only. DQI of a
          group = mean pedigree of its exchanges (fuel: of its rows; rho: the pedigree in the cost-class table).
  A-G-06  The grid layer is a scenario, not a parameter (PDF), so it is not ranked here; its data quality is shown
          on the Data quality page instead.
  A-G-07  CS-B outputs: kg CO2e per kWh of LFP and NMC-811 packs, imported cells, each with the default cut-off end
          of life and with 'second life then recycling' (CFF), so the end-of-life data matter too. Parameters: the
          LCI exchanges plus the second-life displacement D (A-B-12), uniform on 0.2-0.6, group 'eol:second-life'.
          The origin shift is a scenario (grid), not sampled (A-B-06).
"""
from __future__ import annotations

import csv
import fnmatch
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import scipy.sparse.linalg as spla
from scipy.stats import norm

from engine import uncertainty as unc
from engine.gaprank import GapInput, rank
from engine.lifecycle import RHO_RANGE

COST_CSV = Path(__file__).resolve().parents[1] / "data" / "gap_cost_class.csv"
BASE = {"state": "IN-MH", "purchase_year": 2026, "grid_scenario": "planned", "charging_profile": "home_night"}
FUEL_FAMILY = {"petrol": "fuel:petrol", "cng_domestic": "fuel:cng", "cng_lng": "fuel:cng", "cng_cbg": "fuel:cng",
               "cng_fossil": "fuel:cng"}
MORRIS_R, MORRIS_LEVELS, SOBOL_N = 20, 4, 512
MIN_GROUPS, MAX_GROUPS, SCREEN = 20, 50, 0.01


def _family(pathway: str) -> str:
    return FUEL_FAMILY.get(pathway, "fuel:ethanol")


@dataclass
class Param:
    name: str
    group: str
    kind: str                 # 'tech' | 'bio' | 'rho' | 'fuel'
    index: int = -1           # position in system._tech / _bio
    sigma: float = 0.0


@dataclass
class Car:
    id: str
    f: np.ndarray             # production + maintenance demand vector
    use: float                # deterministic use-phase kg CO2e
    rho0: float
    cls: str
    fuel_base: float | None
    fuel_terms: list
    eol_c: float = 0.0        # constants: end of life (N7), A/C refrigerant use, logistics; q-linear EoL is in f


class CaseModel:
    """CS-A life-cycle totals as a vectorised function of SALib inputs in [0, 1]."""

    def __init__(self, scenario: dict | None = None):
        from api import service
        from engine import scenario as scn
        self.system = service._model()[0]
        sys_ = self.system
        s = scn.resolve(scenario or BASE)
        self.cars: list[Car] = []
        for vid in sorted(v["id"] for v in service.vehicles("CS-A")):          # CS-A only (not the e-3W case)
            run = service._run(vid, s, 1)
            lc, veh = run["lc"], run["veh"]
            prod_maint = dict(run["demand"])
            from engine.lifecycle import maintenance_demand
            from engine.vehicle import producers
            v = service._vehicle(vid)
            u = scn.use_inputs(veh, s)
            repl = service.greet_car.replacements(service.GREET_PT[service.PT_CLASS[veh["powertrain"]]])
            for p, a in maintenance_demand(v["bom"], repl, u.lifetime_km, producers(sys_)).items():
                prod_maint[p] = prod_maint.get(p, 0.0) + a
            ci = scn.fuel_ci_fn(veh, s)
            base, terms = unc.fuel_terms(ci) if ci else (None, [])
            from engine import eol, recycled
            ec, ev = eol.linear(sys_, eol.terms(sys_, veh, v["bom"], s["eol_mode"], service.eol_year(s)))
            self.cars.append(Car(vid, sys_.demand_vector(prod_maint) + ev, float(lc["stages"]["use"][0]), u.rho,
                                 service.PT_CLASS[veh["powertrain"]], base, terms,
                                 ec + eol.refrigerant_use(u.lifetime_years)        # constants: N7 + A/C (A-N7-12)
                                 + float(lc["stages"]["distribution"][0])          # logistics at its modes (A-L-07)
                                 + recycled.battery_delta(sys_, v["bom"], recycled.battery_share(s), s["eol_mode"])))
        ps = self._init_lci()
        ps.append(Param("use:rho", "use:rho", "rho"))
        seen = set()
        for c in self.cars:
            for key, _, sg in c.fuel_terms:
                if key not in seen and sg > 0:
                    seen.add(key)
                    ps.append(Param(key, _family(key.split(":")[1]), "fuel", sigma=sg))
        self.params = ps

    def _init_lci(self) -> list[Param]:
        """LCI exchange parameters and the index arrays of the fast solver (self.system must be set)."""
        sys_ = self.system
        ps: list[Param] = []
        for i, e in enumerate(sys_._tech):
            if e.sigma_ln > 0 and e.direction != "output":
                ps.append(Param(f"ex:{e.id}", f"lci:{e.process_id}", "tech", i, e.sigma_ln))
        for i, e in enumerate(sys_._bio):
            if e.sigma_ln > 0:
                ps.append(Param(f"ex:{e.id}", f"lci:{e.process_id}", "bio", i, e.sigma_ln))
        self.t0 = np.array([e.amount for e in sys_._tech])
        self.b0 = np.array([e.amount for e in sys_._bio])
        self.k = sys_.categories.index("gwp100")
        # index arrays: A = diag(reference amounts) - supplies; B^T c = per-process sum of bio amount x CF
        pi = sys_.p_index
        self._diag = np.array([p.reference_amount for p in sys_.processes])
        self._sup = np.array([e.direction != "output" for e in sys_._tech], dtype=bool)
        self._a_rows = np.array([pi[e.provider_process_id] for e in sys_._tech if e.direction != "output"], dtype=int)
        self._a_cols = np.array([pi[e.process_id] for e in sys_._tech if e.direction != "output"], dtype=int)
        cf = sys_.cfs.get("gwp100", {})
        self._b_proc = np.array([pi[e.process_id] for e in sys_._bio], dtype=int)
        self._b_cf = np.array([cf.get(e.flow_id, 0.0) for e in sys_._bio])
        return ps

    def intensities(self, t: np.ndarray, b: np.ndarray) -> np.ndarray:
        """q = A^-T B^T c for one draw (same result as System.matrices + solve, tested)."""
        import scipy.sparse as sp
        n = len(self._diag)
        rows = np.concatenate([np.arange(n), self._a_rows])
        cols = np.concatenate([np.arange(n), self._a_cols])
        A = sp.csc_matrix((np.concatenate([self._diag, -t[self._sup]]), (cols, rows)), shape=(n, n))   # A^T
        cb = np.bincount(self._b_proc, weights=b * self._b_cf, minlength=n)
        return np.atleast_1d(spla.splu(A).solve(cb))

    def lci_q(self, Z: np.ndarray) -> np.ndarray:
        """(samples, params) standard normals -> (samples, processes) intensities q."""
        idx = {p.name: j for j, p in enumerate(self.params)}
        tech = [(p.index, p.sigma, idx[p.name]) for p in self.params if p.kind == "tech"]
        bio = [(p.index, p.sigma, idx[p.name]) for p in self.params if p.kind == "bio"]
        ti, ts, tj = (np.array(x) for x in zip(*tech, strict=True)) if tech else ([],) * 3
        bi, bs, bj = (np.array(x) for x in zip(*bio, strict=True)) if bio else ([],) * 3
        out = np.empty((Z.shape[0], len(self._diag)))
        for r in range(Z.shape[0]):
            t, b = self.t0.copy(), self.b0.copy()
            if len(ti):
                t[ti] *= np.exp(ts * Z[r, tj])
            if len(bi):
                b[bi] *= np.exp(bs * Z[r, bj])
            out[r] = self.intensities(t, b)
        return out

    def evaluate(self, U: np.ndarray) -> np.ndarray:
        """(samples, params) in (0, 1) -> (samples, cars) kg CO2e."""
        U = np.clip(np.atleast_2d(U), 1e-9, 1 - 1e-9)
        Z = norm.ppf(U)
        F = np.stack([c.f for c in self.cars], axis=1)                  # (processes, cars)
        out = self.lci_q(Z) @ F
        idx = {p.name: j for j, p in enumerate(self.params)}
        jr = idx["use:rho"]
        for c_i, c in enumerate(self.cars):                             # use phase, vectorised over samples
            lo, hi = RHO_RANGE[c.cls]
            rho = unc.triangular(U[:, jr], min(lo, c.rho0), c.rho0, max(hi, c.rho0))
            scale = rho / c.rho0
            if c.fuel_base is not None:
                ci = np.full(U.shape[0], c.fuel_base)
                for key, a, sg in c.fuel_terms:
                    if key in idx:
                        ci += a * (np.exp(sg * Z[:, idx[key]]) - 1.0)
                scale = scale * ci / c.fuel_base
            out[:, c_i] += c.use * scale + c.eol_c
        return out


# ---------------------------------------------------------------------------------------------- screening and Sobol
def morris(model: CaseModel, r: int = MORRIS_R, seed: int = unc.SEED) -> dict[str, float]:
    """A-G-04: group score = max over members and cars of mu* / std(output)."""
    from SALib.analyze import morris as ma
    from SALib.sample import morris as ms
    names = [p.name for p in model.params]
    prob = {"num_vars": len(names), "names": names, "bounds": [[0.025, 0.975]] * len(names)}
    X = ms.sample(prob, r, num_levels=MORRIS_LEVELS, seed=seed)
    Y = model.evaluate(X)
    score: dict[str, float] = {}
    for c in range(Y.shape[1]):
        sd = Y[:, c].std() or 1.0
        mu = ma.analyze(prob, X, Y[:, c], num_levels=MORRIS_LEVELS, seed=seed)["mu_star"] / sd
        for p, m in zip(model.params, mu, strict=True):
            score[p.group] = max(score.get(p.group, 0.0), float(m))
    return score


def select_groups(score: dict[str, float]) -> list[str]:
    order = sorted(score, key=lambda g: -score[g])
    keep = [g for g in order if score[g] >= SCREEN]
    n = min(MAX_GROUPS, max(MIN_GROUPS, len(keep)), len(order))
    return order[:n]


def sobol(model: CaseModel, groups: list[str], n: int = SOBOL_N, seed: int = unc.SEED) -> dict[str, np.ndarray]:
    """A-G-05: {group: S_T per car}; parameters outside `groups` stay at their median."""
    from SALib.analyze import sobol as sa
    from SALib.sample import sobol as ss
    act = [j for j, p in enumerate(model.params) if p.group in groups]
    prob = {"num_vars": len(act), "names": [model.params[j].name for j in act], "bounds": [[0.0, 1.0]] * len(act),
            "groups": [model.params[j].group for j in act]}
    X = ss.sample(prob, n, calc_second_order=False, seed=seed)
    U = np.full((X.shape[0], len(model.params)), 0.5)
    U[:, act] = X
    Y = model.evaluate(U)
    out: dict[str, np.ndarray] = {}
    for c in range(Y.shape[1]):
        si = sa.analyze(prob, Y[:, c], calc_second_order=False, seed=seed)
        st = si.to_df()[0]["ST"]                                         # indexed by group name
        for g, v in st.items():
            out.setdefault(str(g), np.zeros(Y.shape[1]))[c] = max(float(v), 0.0)
    return out


# ---------------------------------------------------------------------------------------------- Eq. (2)
@cache
def cost_table() -> tuple[dict, ...]:
    with COST_CSV.open() as f:
        return tuple(csv.DictReader(f))


def cost_class(group: str) -> dict:
    for row in cost_table():
        if fnmatch.fnmatch(group, row["group_pattern"]):
            return row
    raise KeyError(f"no cost class for group {group!r} (data/gap_cost_class.csv)")


def group_dqi(model: CaseModel, group: str) -> float:
    if group.startswith("lci:"):
        from api import service
        d = service._model()[1][group[4:]]["dqi"]
        if d is None:
            raise ValueError(f"{group}: no pedigree")
        return float(d)
    if group.startswith("fuel:"):
        df = unc._pathways()
        rows = df[[_family(p) == group for p in df["pathway"]]]
        return float(rows["dqi"].mean())
    row = cost_class(group)
    return float(np.mean([int(row[k]) for k in ("rel", "comp", "temp", "geo", "tech")]))


@cache
def cs_a_gaps(seed: int = unc.SEED) -> dict:
    """Ranked DataGap list (contract) plus the screening and Sobol detail."""
    model = CaseModel()
    score = morris(model, seed=seed)
    groups = select_groups(score)
    st = sobol(model, groups, seed=seed)
    items = []
    for g in groups:
        row = cost_class(g)
        items.append(GapInput(g, float(st[g].max()), group_dqi(model, g), int(row["cost_class"]), row["suggested_source"]))
    return {"ranking": rank(items), "morris": score, "groups": groups,
            "sobol_by_car": {g: dict(zip([c.id for c in model.cars], v.tolist(), strict=True)) for g, v in st.items()},
            "n_params": len(model.params)}


# ---------------------------------------------------------------------------------------------- CS-B
D_RANGE = (0.2, 0.6)                                                                     # A-G-07, A-B-12


class BatteryModel(CaseModel):
    """CS-B per-kWh pack totals as a vectorised function of SALib inputs in [0, 1] (A-G-07)."""

    def __init__(self):
        from api import service
        from engine import battery as bat
        self.system = service._model()[0]
        sys_ = self.system
        self.outputs: list[tuple[str, np.ndarray, float, np.ndarray | None]] = []    # (id, f, const, f_new)
        for chem in bat.CHEMS:
            f = np.zeros(len(sys_.processes))
            for d in bat.demand_by_group(sys_, bat.flows_per_kwh(chem)).values():
                f += sys_.demand_vector(d)
            self.outputs.append((f"{chem} cut-off", f, 0.0, None))
            lin = bat.eol_linear(sys_, chem)
            self.outputs.append((f"{chem} second life", f - sys_.demand_vector(lin["f_graphite"]),
                                 lin["burden"] - lin["virgin"], sys_.demand_vector(lin["f_new"])))
        self.cars = []
        ps = self._init_lci()
        ps.append(Param("eol:second-life-D", "eol:second-life", "d"))
        self.params = ps

    @property
    def output_ids(self) -> list[str]:
        return [o[0] for o in self.outputs]

    def evaluate(self, U: np.ndarray) -> np.ndarray:
        U = np.clip(np.atleast_2d(U), 1e-9, 1 - 1e-9)
        Q = self.lci_q(norm.ppf(U))
        d = D_RANGE[0] + (D_RANGE[1] - D_RANGE[0]) * U[:, -1]
        out = np.empty((U.shape[0], len(self.outputs)))
        for j, (_, f, c, f_new) in enumerate(self.outputs):
            out[:, j] = Q @ f + c - (d * (Q @ f_new) if f_new is not None else 0.0)
        return out


@cache
def cs_b_gaps(seed: int = unc.SEED) -> dict:
    model = BatteryModel()
    score = morris(model, seed=seed)
    groups = select_groups(score)
    st = sobol(model, groups, seed=seed)
    items = []
    for g in groups:
        row = cost_class(g)
        items.append(GapInput(g, float(st[g].max()), group_dqi(model, g), int(row["cost_class"]), row["suggested_source"]))
    return {"ranking": rank(items), "morris": score, "groups": groups,
            "sobol_by_output": {g: dict(zip(model.output_ids, v.tolist(), strict=True)) for g, v in st.items()},
            "n_params": len(model.params)}
