"""Recycled content (Round 1 PDF §3 Scenarios "recycled content"; §4.3 "battery recovery and recycled content at
regulatory minimums"; contract Scenario.recycled_content: share 0-1, null = regulatory minimum).

Two parts:

  Traction battery   share r of the battery's dry weight comes from recycled material (BWMR 2022 rule 4(14) as
                     amended 2024: EV batteries 5 % in 2027-28, 10 % 2028-29, 15 % 2029-30, 20 % from 2030-31;
                     ingestion/etl/eol_n7.ev_recycled_content). Share = max(minimum for the purchase year, r).
                     Recycled material carries the hydrometallurgical recycling burden instead of virgin production
                     (GREET / EverBatt data already used by the CS-B end of life, ingestion/etl/greet_battery):

                         Delta = - f x r x m_cells x sum_p (y_p / Y) (E_v,p - B / Y)

                     m_cells cell mass (A-B-09: graphite / graphite yield), y_p recovered kg of product p per kg
                     cells, Y = sum_p y_p, B recycling GHG per kg cells (allocated to the products by mass),
                     E_v,p virgin GHG per kg of p (graphite: the catalogue process; sulfates, Li2CO3: GREET).
                     f = 1 with the cut-off end of life; f = A = 0.2 with the Circular Footprint Formula, whose
                     material input term (1 - R1) E_v + R1 (A E_rec + (1 - A) E_v Qs/Qp) with Qs/Qp = 1 gives
                     E_v - R1 A (E_v - E_rec): the recycled-content benefit is shared with the supplying life cycle.

  Steel, aluminium   India sets no recycled-content minimum for vehicle metals, so null keeps the inventories as
                     built; with r the secondary share of crude steel (scrap EAF vs BF-BOF) and of aluminium ingot
                     for wrought and cast aluminium is raised to max(as built, r).

  The slider is therefore "at least r recycled": r = 0 equals the default, and a higher r never raises a result
  through a lower recycled share than the inventory or the regulation already gives (A-N7-19).

Assumptions register:
  A-N7-15  "Dry weight" of the battery is taken as its cell mass (the critical-material carrier); recycled products
           (sulfates, Li2CO3, graphite) count by their own mass, in the mix the hydrometallurgical route recovers.
  A-N7-16  One slider sets both the battery share and the steel/aluminium share (the contract has one field); the
           battery term is deterministic (not sampled), like the cell-origin shift (A-B-06).
  A-N7-17  Strong-hybrid NMC-622 packs use the NMC-811 recycling data (GREET has hydrometallurgical yields for LFP
           and NMC-811 only); BWMR counts hybrid traction batteries as EV batteries.
  A-N7-18  Metal shares start from the inventory's own primary/secondary split (aluminium wrought 0.80 / 0.20, cast
           0.20 / 0.80 by GREET; automotive steel 100 % BF-BOF, A-M-03), with the same per-exchange uncertainty;
           cut-off for scrap (no burden), as the catalogue's secondary routes (A-M-08).
  A-N7-19  The slider is a floor (max with the regulatory minimum and the as-built share), so it cannot model a
           battery below the BWMR minimum or less recycled metal than today; those counterfactuals are out of scope
           for a policy-facing view.
"""
from __future__ import annotations

import copy

from engine.lca import Exchange, System
from engine.vehicle import producers

CFF_A = 0.2
CHEM_OF = {"cathode-lfp": "LFP", "cathode-nmc811": "NMC811", "cathode-nmc622": "NMC811"}       # A-N7-17
# consumer process -> (input flow, primary provider, secondary provider)
METALS = {
    "steel-automotive-in-2023": ("steel-crude", "steel-crude-bf-bof-in-2023", "steel-crude-scrap-eaf-in-2023"),
    "aluminium-wrought-in-2023": ("aluminium-primary-ingot", "aluminium-primary-in-2023", "aluminium-secondary-in-2023"),
    "aluminium-cast-in-2023": ("aluminium-primary-ingot", "aluminium-primary-in-2023", "aluminium-secondary-in-2023"),
}


def _check(r: float) -> float:
    r = float(r)
    if not 0.0 <= r <= 1.0:
        raise ValueError("recycled_content must be between 0 and 1")
    return r


def battery_share(scenario: dict) -> float:
    """The battery's recycled share: the scenario's value, else the BWMR minimum for the purchase year."""
    from ingestion.etl import eol_n7
    floor = eol_n7.ev_recycled_content(int(scenario["purchase_year"]))
    r = scenario.get("recycled_content")
    return floor if r is None else max(floor, _check(r))


def with_metals(system: System, r: float) -> System:
    """A copy of the system whose steel and aluminium inputs are a share r secondary (A-N7-18). New exchanges get new
    ids after the existing ones, so every existing exchange keeps its random draws (common random numbers)."""
    r = _check(r)
    ex = [copy.copy(e) for e in system.exchanges]
    next_id = max(e.id for e in ex) + 1
    added = []
    for pid, (flow, prim, sec) in METALS.items():
        if pid not in system.p_index:
            continue
        mine = [e for e in ex if e.process_id == pid and e.kind == "technosphere" and e.direction == "input"
                and e.provider_process_id in (prim, sec)]
        if not mine:
            continue
        total = sum(e.amount for e in mine)
        p_ex = next((e for e in mine if e.provider_process_id == prim), None)
        s_ex = next((e for e in mine if e.provider_process_id == sec), None)
        if p_ex is None:
            raise ValueError(f"{pid}: no primary input to rescale")
        share = max(r, (s_ex.amount / total) if s_ex is not None else 0.0)        # floor (A-N7-19)
        p_ex.amount = (1 - share) * total
        if s_ex is not None:
            s_ex.amount = share * total
        else:
            added.append(Exchange(next_id, pid, sec_flow(system, sec, flow), "input", share * total, "technosphere",
                                  provider_process_id=sec, sigma_ln=p_ex.sigma_ln))
            next_id += 1
    procs = [copy.copy(p) for p in system.processes]
    return System(procs, ex + added, system.cfs)


def sec_flow(system: System, provider: str, default: str) -> str:
    return system.processes[system.p_index[provider]].reference_flow if provider in system.p_index else default


def battery_delta(system: System, bom: list[dict], share: float, eol_mode: str = "cutoff",
                  category: str = "gwp100") -> float:
    """kg CO2e per traction battery for a recycled share (negative = saving). 0 without a traction battery."""
    from ingestion.etl import greet_battery
    pack = [ln for ln in bom if ln.get("component") == "battery-pack"]
    cathode = next((ln["material_flow_id"] for ln in pack if ln["material_flow_id"] in CHEM_OF), None)
    graphite = sum(ln["mass_kg"] for ln in pack if ln["material_flow_id"] == "graphite")
    if not share or cathode is None or not graphite:
        return 0.0
    rec = greet_battery.recycling()
    chem = CHEM_OF[cathode]
    y = rec[chem]["yield"]
    Y = sum(y.values())
    m_cells = graphite / y["graphite"]
    e_rec = rec[chem]["burden_kg_per_kg_cells"] / Y
    ev = dict(rec["virgin"])
    ev["graphite"] = system.solve({producers(system)["graphite"]: 1.0}).score(category)
    f = 1.0 if eol_mode == "cutoff" else CFF_A
    return -f * share * m_cells * sum(y[p] / Y * (ev[p] - e_rec) for p in y if y[p])
