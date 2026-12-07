"""The engine's matrices as a Brightway 2.5 datapackage, solved by bw2calc (PDF §6: "Brightway 2.5 (bw2calc)").

engine/lca.py stays the reference implementation; this module is the independent cross-check the PDF names. It writes
the same A, B and C into a bw_processing datapackage (technosphere inputs as flipped positive values, the Brightway
convention) and lets bw2calc factorise and solve it.

  score(system, demand, category)              deterministic result, must equal engine/lca.py to 1e-9
  monte_carlo(system, demand, category, n)     bw2calc's own sampler (stats_arrays log-normal, median = amount,
                                               sigma = the exchange's sigma_ln), compared with the engine's
                                               Monte Carlo in distribution, not draw by draw (different RNGs)

Run:  python -m engine.bw     -> CS-A vehicle production, engine vs Brightway
"""
from __future__ import annotations

import math
import sys

import numpy as np

from engine.lca import System

FLOW_OFFSET = 10_000_000          # Brightway ids are integers: processes 1..n, flows FLOW_OFFSET + i


def _unc(amounts: np.ndarray, sigmas: np.ndarray, use: bool) -> np.ndarray:
    import bw_processing as bwp
    u = np.zeros(len(amounts), dtype=bwp.UNCERTAINTY_DTYPE)
    u["loc"], u["scale"], u["shape"], u["minimum"], u["maximum"] = amounts, np.nan, np.nan, np.nan, np.nan
    ln = use & (sigmas > 0) & (amounts != 0)
    u["uncertainty_type"][ln] = 2                              # stats_arrays LognormalUncertainty
    u["loc"][ln] = np.log(np.abs(amounts[ln]))
    u["scale"][ln] = sigmas[ln]
    u["negative"] = amounts < 0
    return u


def datapackage(system: System, category: str, distributions: bool = False):
    import bw_processing as bwp
    pid = {p.id: j + 1 for j, p in enumerate(system.processes)}
    idx, amt, sig, flip = [], [], [], []
    for p in system.processes:
        idx.append((pid[p.id], pid[p.id])); amt.append(p.reference_amount); sig.append(0.0); flip.append(False)
    for e in system._tech:
        if e.direction == "output":
            continue
        idx.append((pid[e.provider_process_id], pid[e.process_id])); amt.append(e.amount); sig.append(e.sigma_ln)
        flip.append(True)
    dp = bwp.create_datapackage(sum_intra_duplicates=True, sum_inter_duplicates=False)
    a = np.array(amt, dtype=float)
    dp.add_persistent_vector(matrix="technosphere_matrix", name="technosphere",
                             indices_array=np.array(idx, dtype=bwp.INDICES_DTYPE), data_array=a,
                             flip_array=np.array(flip), distributions_array=_unc(a, np.array(sig), distributions))
    b = np.array([e.amount for e in system._bio], dtype=float)
    dp.add_persistent_vector(
        matrix="biosphere_matrix", name="biosphere",
        indices_array=np.array([(FLOW_OFFSET + system.e_index[e.flow_id], pid[e.process_id]) for e in system._bio],
                               dtype=bwp.INDICES_DTYPE),
        data_array=b, distributions_array=_unc(b, np.array([e.sigma_ln for e in system._bio]), distributions))
    cf = [(FLOW_OFFSET + i, v) for f, i in system.e_index.items() if (v := system.cfs[category].get(f))]
    dp.add_persistent_vector(matrix="characterization_matrix", name="characterization", global_index=0,
                             indices_array=np.array([(k, 0) for k, _ in cf], dtype=bwp.INDICES_DTYPE),
                             data_array=np.array([v for _, v in cf], dtype=float))
    return dp, pid


def _lca(system: System, demand: dict[str, float], category: str, distributions: bool, seed: int | None = None):
    import bw2calc as bc
    dp, pid = datapackage(system, category, distributions)
    lca = bc.LCA({pid[k]: v for k, v in demand.items()}, data_objs=[dp],
                 calculation_config=bc.CalculationConfig(use_distributions=distributions, seed=seed))
    lca.lci()
    lca.lcia()
    return lca


def score(system: System, demand: dict[str, float], category: str) -> float:
    return float(_lca(system, demand, category, False).score)


def monte_carlo(system: System, demand: dict[str, float], category: str, n: int = 1000, seed: int = 42) -> np.ndarray:
    lca = _lca(system, demand, category, True, seed)
    out = np.empty(n)
    for r in range(n):
        next(lca)
        out[r] = lca.score
    return out


def cs_a_check() -> list[dict]:
    """Every CS-A vehicle's production total: engine vs bw2calc."""
    from engine.from_templates import system_from_templates
    from engine.vehicle import demand_by_component, producers
    from validation import cs_a_production as csp
    sysm = system_from_templates(csp.templates())
    cat = "gwp100"
    rows = []
    for v in csp.vehicles():
        asm, _ = csp.assembly_process(v["vehicle"]["id"], sysm.p_index)
        demand: dict[str, float] = {}
        for d in demand_by_component(v["vehicle"], v["bom"], producers(sysm), assembly_process=asm).values():
            for k, x in d.items():
                demand[k] = demand.get(k, 0.0) + x
        eng = sysm.solve(demand).score(cat)
        bw = score(sysm, demand, cat)
        rows.append({"vehicle": v["vehicle"]["id"], "engine": eng, "brightway": bw, "rel_diff": abs(bw - eng) / abs(eng)})
    return rows


def main(argv: list[str]) -> int:
    rows = cs_a_check()
    for r in rows:
        print(f"{r['vehicle']:<28} engine {r['engine']:>10.2f}  bw2calc {r['brightway']:>10.2f} kg CO2e  "
              f"rel diff {r['rel_diff']:.1e}")
    return 0 if all(r["rel_diff"] < 1e-9 for r in rows) and not any(math.isnan(r["brightway"]) for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
