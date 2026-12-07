"""CS-B battery pack, per kWh of capacity (Round 1 PDF §4.6):

    "Per kWh: LFP vs. NMC-811; imported cells vs. domestic assembly with imported materials vs. a 2030 fully
     domestic chain; recycling vs. second life."

    GHG/kWh = sum_m (kg_m per kWh) q_m  +  q_cells  +  Delta_origin   (+ EoL_option)

  kg_m per kWh   GREET2 'Car' EV pack composition of the chemistry x 1000 / pack Wh/kg (greet_car.pack)
  q              life-cycle GWP per unit of each process (the same LCI the vehicles use; Monte Carlo draws q)
  Delta_origin   electricity moved to India: E_step x (EF_IN,y - EF_GREET location)  (ingestion/etl/greet_battery)
  EoL_option     end of life of the pack (below)

Origins (contract Scenario.cell_origin):
  imported_cells                         cells made in China (GREET China grid), materials as GREET  [base]
  domestic_assembly_imported_materials   cell manufacturing in India on the production-year grid; materials imported
  domestic_2030                          cells, cathode synthesis and synthetic graphite in India on the 2030 grid

End of life (PDF §4.1: "End-of-life: cut-off by default, Circular Footprint Formula as an option"):
  cutoff        0 for every option: recycling burdens and credits belong to the next product (A-U-08)
  recycling     CFF material term, hydrometallurgical route (GREET / EverBatt):
                    (1 - A) [ m_cells x E_rec  -  sum_m m_cells y_m E_v,m ]
                E_rec recycling GHG per kg cells, y_m recovered kg per kg cells, E_v,m virgin production (graphite:
                the catalogue process q, sampled; sulfates and Li2CO3: GREET Other_Cathodes, fixed)
  second_life   the pack is repurposed for stationary storage and recycled after that:
                    recycling term  -  D x (cell-level GHG of a new LFP stationary pack per kWh)      (system expansion)

Assumptions register:
  A-B-04  Indian electricity for the chain = national consumption-mix factor of the grid scenario (grid layer
          'national_ef', station CO2) x the life-cycle multiplier m (A-U-03), so it is comparable with GREET's
          life-cycle US and China factors.
  A-B-05  'Domestic assembly' uses the grid of the production year (CS-B table: 2026, the CS-A base purchase year;
          vehicle runs: the purchase year); 'domestic 2030' the 2030 grid.
  A-B-06  The origin change is deterministic (no extra sampling); uncertainty comes from the LCI draws, shared by
          all chemistries and origins (common random numbers), so P(A < B) is a paired comparison.
  A-B-07  Pack housing, BMS, cooling and cabling follow GREET's composition for each chemistry; the chemistry changes
          the cathode, the cell and pack mass split and the energy density. 'other' (silicon, insulation) is cut off.
  A-B-10  Strong-hybrid packs keep the imported origin (GREET gives cell electricity for BEV cells only; the HEV
          pack is under 1 kWh).
  A-B-11  CFF A = 0.2 (PEF Annex C default for metals; to verify against the EU Batteries Regulation carbon-footprint
          rules), Qs/Qp = 1 (battery-grade products), R2 = 1 for the scenario 'recycled' (the collection share at
          EPR minimums is N7). Pack housing, copper and aluminium recycling are not credited here (vehicle EoL, N7).
  A-B-12  Second life displaces D = SOH_retire x L_2nd / L_new = 0.8 x 0.5 = 0.4 kWh of new stationary LFP cells
          per kWh retired; repurposing (testing, new enclosure) is not counted. SOH 0.8 is the usual EV retirement
          threshold; the life ratio 0.5 is a team assumption without an Indian source: a data gap (range 0.2-0.6 in
          the CS-B readout).
"""
from __future__ import annotations

from functools import cache

import numpy as np

from engine import uncertainty as unc
from engine.lca import System
from engine.vehicle import CUT_OFF, producers

CHEMS = ("LFP", "NMC811")
ORIGINS = ("imported_cells", "domestic_assembly_imported_materials", "domestic_2030")
EOL = ("cutoff", "recycling", "second_life")
ORIGIN_YEAR = {"domestic_assembly_imported_materials": 2026, "domestic_2030": 2030}       # A-B-05
CELL_FLOW = "li-ion-cells-bev"
GROUPS = {"cathode": ("cathode-",), "anode": ("graphite",), "electrolyte": ("electrolyte",),
          "cell manufacturing": (CELL_FLOW,)}
CELL_GROUPS = ("cathode", "anode", "electrolyte", "cell manufacturing")
CFF_A = 0.2                                                                                  # A-B-11
SOH_RETIRE, LIFE_RATIO = 0.8, 0.5                                                            # A-B-12


def group_of(flow: str) -> str:
    for g, prefixes in GROUPS.items():
        if flow.startswith(prefixes):
            return g
    return "housing, BMS and cooling"


@cache
def pack_kg_per_kwh(chem: str) -> dict[str, float]:
    """Any GREET chemistry with a catalogue cathode (CS-B uses CHEMS; NMC622 is GREET's default, for the benchmark)."""
    from ingestion.etl import greet_car
    if chem not in greet_car.CHEMS:
        raise ValueError(f"unknown chemistry {chem!r}")
    pk = greet_car.pack(chem, "EV")
    kg = 1000.0 / pk["wh_per_kg"]
    out: dict[str, float] = {}
    for flow, f in pk["composition"].items():
        if flow not in CUT_OFF and f:
            out[flow] = out.get(flow, 0.0) + kg * f
    return out


def flows_per_kwh(chem: str) -> dict[str, float]:
    """Product flows of 1 kWh of pack: materials (kg) + cells (kWh)."""
    return pack_kg_per_kwh(chem) | {CELL_FLOW: 1.0}


def demand_by_group(system: System, flows: dict[str, float]) -> dict[str, dict[str, float]]:
    """{group: {process: amount}}."""
    prod = producers(system)
    out: dict[str, dict[str, float]] = {}
    for flow, a in flows.items():
        d = out.setdefault(group_of(flow), {})
        d[prod[flow]] = d.get(prod[flow], 0.0) + a
    return out


def india_ef(year: int, grid_scenario: str = "planned") -> float:
    """A-B-04: kg CO2e/kWh, national mix x life-cycle multiplier."""
    from engine import scenario as scn
    g = scn.grid_table()
    s = g[(g["scenario"] == grid_scenario) & (g["year"] == year)]["national_ef"].unique()
    if len(s) != 1:
        raise ValueError(f"no unique national factor for {grid_scenario} {year}")
    return float(s[0]) * scn.grid_lc()


def origin_delta(flows: dict[str, float], origin: str, grid_scenario: str = "planned",
                 year: int | None = None) -> dict[str, float]:
    """{group: kg CO2e} added to the imported-cells result for these product flows. `year` overrides the
    domestic-assembly grid year (A-B-05); the 2030 chain always uses 2030."""
    if origin not in ORIGINS:
        raise ValueError(f"unknown cell_origin {origin!r}")
    if origin == "imported_cells" or not flows.get(CELL_FLOW):
        return {}
    from ingestion.etl import greet_battery
    e, gg = greet_battery.electricity(), greet_battery.greet_grid_kg_per_kwh()
    y = year if (year is not None and origin == "domestic_assembly_imported_materials") else ORIGIN_YEAR[origin]
    ef = india_ef(y, grid_scenario)
    step = lambda key, amount: amount * e[key]["kwh_per_unit"] * (ef - gg[e[key]["grid"]])
    out = {"cell manufacturing": step("cells", flows[CELL_FLOW])}
    if origin == "domestic_2030":
        for flow, a in flows.items():
            if flow.startswith("cathode-"):
                if flow not in e:
                    raise ValueError(f"no GREET cathode electricity for {flow}")
                out["cathode"] = out.get("cathode", 0.0) + step(flow, a)
        if flows.get("graphite"):
            out["anode"] = step("graphite", flows["graphite"])
    return out


def _Q(system: System, n: int, seed: int, category: str) -> np.ndarray:
    return unc.deterministic_intensities(system, category)[None, :] if n == 1 else unc.intensities(system, category, n, seed)


# ---------------------------------------------------------------------------------------------- end of life
def cell_kg_per_kwh(chem: str) -> float:
    """A-B-09: pack graphite / GREET graphite yield per kg cells."""
    from ingestion.etl import greet_battery
    return pack_kg_per_kwh(chem)["graphite"] / greet_battery.recycling()[chem]["yield"]["graphite"]


def eol_linear(system: System, chem: str) -> dict:
    """The CFF end-of-life terms as linear functions of the process intensities q (for Monte Carlo and Sobol):
        burden            = const_burden
        credit_materials  = -(const_virgin + q . f_graphite)
        credit_second_life = -D x q . f_new_lfp_cells
    """
    from ingestion.etl import greet_battery
    r = greet_battery.recycling()
    m, k = cell_kg_per_kwh(chem), 1 - CFF_A
    y = r[chem]["yield"]
    new = demand_by_group(system, flows_per_kwh("LFP"))
    f_new: dict[str, float] = {}
    for gr in CELL_GROUPS:
        for p, a in new[gr].items():
            f_new[p] = f_new.get(p, 0.0) + a
    return {"burden": k * m * r[chem]["burden_kg_per_kg_cells"],
            "virgin": k * m * sum(y[p] * r["virgin"][p] for p in y if p != "graphite"),
            "f_graphite": {producers(system)["graphite"]: k * m * y["graphite"]},
            "f_new": f_new}


def eol_per_kwh(system: System, chem: str, option: str, Q: np.ndarray, *, method: str = "cff",
                d: float = SOH_RETIRE * LIFE_RATIO) -> dict[str, np.ndarray]:
    """{'burden', 'credit_materials', 'credit_second_life', 'net'} in kg CO2e per kWh, arrays of len(Q)."""
    if option not in EOL:
        raise ValueError(f"end-of-life option must be one of {EOL}")
    if method not in ("cutoff", "cff"):
        raise ValueError("method must be 'cutoff' or 'cff'")
    z = np.zeros(Q.shape[0])
    if option == "cutoff" or method == "cutoff":
        return {"burden": z, "credit_materials": z, "credit_second_life": z, "net": z}
    lin = eol_linear(system, chem)
    burden = z + lin["burden"]
    credit = lin["virgin"] + Q @ unc.demand_vector(system, lin["f_graphite"])
    second = d * (Q @ unc.demand_vector(system, lin["f_new"])) if option == "second_life" else z
    return {"burden": burden, "credit_materials": -credit, "credit_second_life": -second,
            "net": burden - credit - second}


# ---------------------------------------------------------------------------------------------- per kWh
def pack_per_kwh(system: System, chem: str, origin: str = "imported_cells", eol: str = "cutoff", *,
                 method: str = "cff", n: int = unc.N_RUNS, seed: int = unc.SEED, grid_scenario: str = "planned",
                 category: str = "gwp100", d: float = SOH_RETIRE * LIFE_RATIO) -> dict:
    """{'production': (n,), 'by_group': {group: (n,)}, 'delta', 'eol': {...}, 'total': (n,), 'kg_per_kwh'}."""
    Q = _Q(system, n, seed, category)
    flows = flows_per_kwh(chem)
    delta = origin_delta(flows, origin, grid_scenario)
    by = {g: Q @ unc.demand_vector(system, d) + delta.get(g, 0.0) for g, d in demand_by_group(system, flows).items()}
    production = sum(by.values())
    e = eol_per_kwh(system, chem, eol, Q, method=method, d=d)
    return {"production": production, "by_group": by, "delta": delta, "eol": e, "total": production + e["net"],
            "kg_per_kwh": sum(pack_kg_per_kwh(chem).values()),
            "cell_kg_per_kwh": cell_kg_per_kwh(chem) if chem in CHEMS else None}


def compare_all(system: System, n: int = unc.N_RUNS, seed: int = unc.SEED, grid_scenario: str = "planned",
                method: str = "cff") -> dict:
    """All chemistry x origin x end-of-life cases on the same draws; P(LFP < NMC-811) per origin and EoL."""
    runs = {(c, o, e): pack_per_kwh(system, c, o, e, method=method, n=n, seed=seed, grid_scenario=grid_scenario)
            for c in CHEMS for o in ORIGINS for e in EOL}
    p = {(o, e): float(np.mean(runs[("LFP", o, e)]["total"] < runs[("NMC811", o, e)]["total"]))
         for o in ORIGINS for e in EOL}
    return {"runs": runs, "p_lfp_lower": p}


# ---------------------------------------------------------------------------------------------- vehicles
def vehicle_origin_shift(system: System, battery_demand: dict[str, float], origin: str, grid_scenario: str,
                         year: int) -> float:
    """kg CO2e added to one traction battery (process demand from engine.lifecycle.battery_demand)."""
    if origin == "imported_cells" or not battery_demand:
        return 0.0
    flow_of = {p: f for f, p in producers(system).items()}
    flows: dict[str, float] = {}
    for p, a in battery_demand.items():
        f = flow_of.get(p)
        if f:
            flows[f] = flows.get(f, 0.0) + a
    return float(sum(origin_delta(flows, origin, grid_scenario, year).values()))
