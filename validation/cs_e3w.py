"""e-3W case (Round 1 PDF, stretch case study: "L5 e-3W vs CNG auto"): an electric L5M passenger three-wheeler against a
CNG auto-rickshaw, life cycle per vehicle-km and per passenger-km, in the CS-A states, paired Monte Carlo.

Vehicles (no per-material bill of materials of an Indian three-wheeler is public, so the BOMs are built by scaling):
  e-3W   Mahindra Treo (the L5M model WRI India profiles): kerb 387 kg, 48 V 7.37 kWh Li-ion
         (wri-e-auto-guidebook, Annexure A, PDF p.86); 0.08 kWh/km (itf-passenger-lca-india, PDF p.19)
  CNG    auto-rickshaw: 460 kg kerb (WRI Table 1, PDF p.28, the ICE auto), 29.5 km/kg (ITF, PDF p.19)
  use    shared/commercial three-wheeler: 8 years x 35 000 km = 280 000 km, one traction battery replacement, 2.0
         passengers (ITF, PDF p.19 and p.21)
Same engine, data layers and Monte Carlo as CS-A (api/service.py): state grid layer N1 for the e-3W (home night
charging), CNG pathway N2 (engine/scenario.cng_pathway), Indian material processes, BWMR recycled content, N7 end of
life (cut-off). Benchmark: ITF (2023) Indian three-wheeler results, Intended Policy Scenario (PDF p.26 and p.33):
CNG 128, BEV 75 g CO2e/vkm (36.0 and 21.0 t CO2e over 280 000 km).

Assumptions register:
  A-E3W-01  BOM by scaling, poor pedigree (gap-filling level 4): the e-3W glider = the CS-A BEV's (Tigor EV) non-pack
            BOM lines (body, chassis, e-drive, electronics, tyres, fluids, 12 V battery) scaled by one factor to
            387 kg minus the traction pack; the CNG auto = the CS-A CNG car's (Dzire CNG) BOM, CNG kit included,
            scaled to 460 kg. A three-wheeler has less glass and more steel per kg than a car; this is not modelled.
  A-E3W-02  Traction pack: LFP (typical of 48 V three-wheeler packs; neither Mahindra nor WRI states the chemistry),
            7.37 kWh / the GREET EV-150 LFP pack specific energy, as the CS-A BEV (A-V-10); cells imported (A-B-06).
  A-E3W-03  Energy use is ITF's on-road value, so the real-world factor is 1 (fixed): e-3W 0.08 kWh/km at the wall
            socket; CNG 29.5 km/kg = 0.0339 kg/km (ITF prints "29.5 kg/km", a unit typo: 29.5 kg per km would be
            ~700 times a car's use). WRI's 0.057 kWh/km for an L5M e-auto (an E-auto guidebook planning value) is a
            sensitivity: the use-phase electricity scales linearly.
  A-E3W-04  Vehicle assembly is the Indian OEM average per car (level 2, vehicle-assembly-in-avg) scaled by kerb
            mass against the CS-A car the BOM comes from (387/1180 and 460/1030). Three-wheeler makers' BRSR
            assembly data are not loaded.
  A-E3W-05  Lifetime 8 years / 280 000 km and one traction battery replacement (ITF, PDF p.19), not CS-A's 15 years /
            150 000 km and none (A-U-01, A-U-07); maintenance replacements (tyres, 12 V battery, fluids) are GREET's
            car counts scaled to 280 000 km (A-U-06).
  A-E3W-06  No air conditioning: no refrigerant leakage in use and none vented at end of life (A-N7-10..13 not
            applied). End-of-life processing energy per vehicle is scaled by kerb mass like assembly (A-E3W-04).
  A-E3W-07  Per passenger-km at ITF's average occupancy of 2.0 (PDF p.21). ITF's own per-pkm results (p.33) divide by
            1.7 (128 -> 75, 75 -> 44 g); both are shown.
  A-E3W-08  Charging at home at night (as A-U-11): WRI reports e-auto drivers charging overnight at home
            (120 km/day utilisation, a single charge a day).

Run:  python -m validation.cs_e3w     -> docs/cs_e3w.md (and data/templates/vehicles_e3w/*.json, the two BOMs)
"""
from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "cs_e3w.md"
TEMPLATE_DIR = ROOT / "data" / "templates" / "vehicles_e3w"
STATES = {"IN-KA": "Karnataka", "IN-MH": "Maharashtra", "IN-UP": "Uttar Pradesh"}       # as CS-A (A-U-10)
YEARS = (2026, 2030)
GRID_SCENARIOS = ("slow", "planned", "accelerated")
N_RUNS = 1000

LIFE_YEARS, KM_PER_YEAR = 8, 35_000.0                    # ITF p.19
LIFETIME_KM = LIFE_YEARS * KM_PER_YEAR
N_BATTERY_REPLACEMENTS = 1.0                             # ITF p.19
OCCUPANCY, OCCUPANCY_ITF_RESULTS = 2.0, 1.7              # ITF p.21; implied by ITF p.33 (A-E3W-07)
TREO_KERB, TREO_KWH = 387.0, 7.37                        # WRI Annexure A, p.86
CNG_KERB = 460.0                                         # WRI Table 1, p.28
BEV_KWH_PER_KM, BEV_KWH_PER_KM_WRI = 0.08, 0.057         # ITF p.19; WRI (A-E3W-03)
CNG_KM_PER_KG = 29.5                                     # ITF p.19 (A-E3W-03)
ITF = {"CNG": {"g_vkm": 128.0, "g_pkm": 75.0, "t_life": 36.0}, "BEV": {"g_vkm": 75.0, "g_pkm": 44.0, "t_life": 21.0},
       "BEV-net-zero": {"g_vkm": 70.0, "g_pkm": 41.0}}  # PDF p.26 and p.33 (Intended Policy Scenario)
SOURCE_CAR = {"e3w-treo-bev": "compact-tigor-bev", "e3w-auto-cng": "compact-dzire-cng"}
CHARGING = "home_night"                                  # A-E3W-08


def _prov(source_id: str, page: str, table_ref: str, span: str) -> dict:
    return {"source_id": source_id, "page": page, "table_ref": table_ref, "quoted_span": span[:500]}


def templates() -> dict[str, dict]:
    """The two vehicles, in the CS-A template schema (A-E3W-01/02)."""
    from ingestion.etl import greet, greet_car
    from validation import cs_a_production as csp
    cars = {v["vehicle"]["id"]: v for v in csp.vehicles()}
    out = {}

    # e-3W: Tigor EV non-pack lines scaled to (387 kg - pack), LFP pack of 7.37 kWh
    pk = greet_car.pack("LFP", "EV")
    pack_kg = TREO_KWH * 1000.0 / pk["wh_per_kg"]
    src = [ln for ln in cars[SOURCE_CAR["e3w-treo-bev"]]["bom"] if ln["component"] != "battery-pack"]
    s = (TREO_KERB - pack_kg) / sum(ln["mass_kg"] for ln in src)
    gl = _prov(greet.SOURCE_ID, "GREET2 'Car'", "CS-A BEV glider (Tigor EV) scaled (A-E3W-01)",
               f"Tigor EV non-pack BOM x {s:.4f} = {TREO_KERB - pack_kg:.1f} kg (387 kg kerb - {pack_kg:.1f} kg pack)")
    bom = [dict(ln, mass_kg=round(ln["mass_kg"] * s, 4), provenance=gl) for ln in src]
    pprov = _prov(greet.SOURCE_ID, "GREET2 'Car' rows 314-346", "Li-ion pack composition, LFP",
                  f"{TREO_KWH} kWh / {pk['wh_per_kg']:.1f} Wh/kg (GREET EV-150 LFP pack) = {pack_kg:.1f} kg (A-E3W-02)")
    bom += [{"component": "battery-pack", "material_flow_id": m, "mass_kg": round(pack_kg * f, 4),
             "origin": "imported" if m in ("cathode-lfp", "graphite", "electrolyte", "electronics-board") else "unknown",
             "provenance": pprov, "battery_id": "BPA-DRAFT:e3w-treo-bev"} for m, f in pk["composition"].items() if f > 0]
    out["e3w-treo-bev"] = {
        "template_version": "1.0", "submitter": "validation.cs_e3w",
        "vehicle": {"id": "e3w-treo-bev", "name": "Mahindra Treo (L5M e-3W, 7.37 kWh)", "segment": "L5M-3W",
                    "powertrain": "BEV", "kerb_mass_kg": TREO_KERB, "lab_energy": BEV_KWH_PER_KM,
                    "lab_energy_unit": "kWh/km", "lab_cycle": "on-road (ITF)", "battery_kwh": TREO_KWH,
                    "provenance": _prov("wri-e-auto-guidebook", "86", "Annexure A: Mahindra Treo",
                                        "Kerb Weight 387 kg ... Battery Type Lithium ion 48V Battery Size 7.37 kW"
                                        " | ITF p.19: EV energy efficiency 0.08 kWh/km")},
        "bom": bom}

    # CNG auto: Dzire CNG BOM (kit included) scaled to 460 kg
    src = cars[SOURCE_CAR["e3w-auto-cng"]]["bom"]
    s = CNG_KERB / sum(ln["mass_kg"] for ln in src)
    gl = _prov(greet.SOURCE_ID, "GREET2 'Car'", "CS-A CNG car (Dzire CNG) BOM scaled (A-E3W-01)",
               f"Dzire CNG BOM x {s:.4f} = 460 kg (WRI Table 1, ICE auto-rickshaw kerb)")
    out["e3w-auto-cng"] = {
        "template_version": "1.0", "submitter": "validation.cs_e3w",
        "vehicle": {"id": "e3w-auto-cng", "name": "CNG auto-rickshaw (L5M, 460 kg)", "segment": "L5M-3W",
                    "powertrain": "CNG", "kerb_mass_kg": CNG_KERB, "lab_energy": round(1.0 / CNG_KM_PER_KG, 6),
                    "lab_energy_unit": "kg/km", "lab_cycle": "on-road (ITF)",
                    "provenance": _prov("itf-passenger-lca-india", "19", "Modelling assumptions, three-wheeler",
                                        "Three-wheeler Shared Diesel/EV 8 35 000 7.5 1 Diesel: 20.2 kmpl 0.08 "
                                        "CNG: 29.5 kg/km | WRI Table 1 p.28: Vehicle curb weight 460 kg")},
        "bom": [dict(ln, mass_kg=round(ln["mass_kg"] * s, 4), provenance=gl) for ln in src]}
    return out


def scenario(state: str, year: int, grid_scenario: str) -> dict:
    from engine import scenario as scn
    return scn.resolve({"state": state, "purchase_year": year, "grid_scenario": grid_scenario,
                        "lifetime_years": LIFE_YEARS, "lifetime_km": LIFETIME_KM, "real_world_factor": 1.0,
                        "charging_profile": CHARGING})


def _assembly(system) -> str:
    return max(p for p in system.p_index if p.startswith("vehicle-assembly-in-avg-"))   # A-E3W-04


def run_one(system, t: dict, s: dict, n: int = N_RUNS, seed: int | None = None) -> dict:
    """Life cycle of one three-wheeler as arrays of n runs, as api.service._run with A-E3W-04..06."""
    from engine import battery, eol, recycled
    from engine import scenario as scn
    from engine import uncertainty as unc
    from engine.lifecycle import PT_CLASS, battery_demand
    from ingestion.etl import greet_car
    seed = unc.SEED if seed is None else seed
    veh, bom = t["vehicle"], t["bom"]
    from validation import cs_a_production as csp
    cars = {v["vehicle"]["id"]: v for v in csp.vehicles()}
    k = veh["kerb_mass_kg"] / cars[SOURCE_CAR[veh["id"]]]["vehicle"]["kerb_mass_kg"]            # A-E3W-04/06
    asm = _assembly(system)
    cls = PT_CLASS[veh["powertrain"]]
    u = scn.use_inputs(veh, s)
    repl = greet_car.replacements({"ICE": "ICEV", "HEV": "HEV", "BEV": "EV"}[cls])
    y0 = int(s["purchase_year"])
    shift = battery.vehicle_origin_shift(system, battery_demand(system, veh, bom, asm), s["cell_origin"],
                                         s["grid_scenario"], y0)
    shift += recycled.battery_delta(system, bom, recycled.battery_share(s), s["eol_mode"])
    terms = eol.terms(system, veh, bom, s["eol_mode"], y0 + LIFE_YEARS)
    terms.pop("refrigerant", None)                                                               # A-E3W-06
    c, d = terms["processing"]
    terms["processing"] = (c * k, {p: a * k for p, a in d.items()})
    Q = unc.deterministic_intensities(system)[None, :] if n == 1 else unc.intensities(system, "gwp100", n, seed)
    eol_v = eol.evaluate(system, terms, Q)
    lc = unc.life_cycle_mc(system, veh, bom, u, repl, rho_mode=u.rho, rho_fixed=True,
                           fuel_ci=scn.fuel_ci_fn(veh, s), cls=cls, n=n, seed=seed,
                           n_battery_replacements=N_BATTERY_REPLACEMENTS, assembly_process=asm,
                           battery_shift=shift, eol=eol_v["net"], refrigerant=0.0)
    extra = (k - 1.0) * lc["by_component"]["assembly"]                                          # A-E3W-04
    lc["by_component"]["assembly"] = lc["by_component"]["assembly"] + extra
    lc["stages"]["production"] = lc["stages"]["production"] + extra
    lc["total"] = lc["total"] + extra
    lc["cumulative"] = lc["cumulative"] + extra[:, None]
    return lc


def run(n_runs: int = N_RUNS, states=tuple(STATES), years=YEARS, grid_scenarios=GRID_SCENARIOS) -> dict:
    from engine.from_templates import system_from_templates
    from validation import cs_a_production as csp
    system = system_from_templates(csp.templates())
    ts = templates()
    rows, split = [], {}
    for st in states:
        for y in years:
            for gs in grid_scenarios:
                s = scenario(st, y, gs)
                lc = {vid: run_one(system, t, s, n_runs) for vid, t in ts.items()}
                b, c = lc["e3w-treo-bev"], lc["e3w-auto-cng"]
                g = {vid: x["total"] / LIFETIME_KM * 1000.0 for vid, x in lc.items()}
                red = 1.0 - g["e3w-treo-bev"] / g["e3w-auto-cng"]                                  # paired runs
                rows.append({"state": st, "year": y, "grid": gs,
                             "bev": _q(g["e3w-treo-bev"]), "cng": _q(g["e3w-auto-cng"]), "reduction": _q(red),
                             "p_bev_lower": float(np.mean(b["total"] < c["total"]))})
                if gs == "planned":
                    split[(st, y)] = {vid: {k: float(np.median(v)) / LIFETIME_KM * 1000.0
                                            for k, v in x["stages"].items()} for vid, x in lc.items()}
    # WRI energy sensitivity (A-E3W-03): Maharashtra, 2026, planned
    s = scenario("IN-MH", 2026, "planned")
    t = copy.deepcopy(ts["e3w-treo-bev"])
    t["vehicle"]["lab_energy"] = BEV_KWH_PER_KM_WRI
    wri = float(np.median(run_one(system, t, s, n_runs)["total"])) / LIFETIME_KM * 1000.0
    return {"rows": rows, "split": split, "wri_mh_2026": wri, "templates": ts}


def _q(x: np.ndarray) -> dict:
    return {"median": float(np.median(x)), "p5": float(np.percentile(x, 5)), "p95": float(np.percentile(x, 95))}


def _f(q: dict, nd: int = 0) -> str:
    return f"{q['median']:.{nd}f} ({q['p5']:.{nd}f}-{q['p95']:.{nd}f})"


def render(r: dict) -> str:
    L = ["# e-3W case: L5 electric three-wheeler vs CNG auto-rickshaw", "",
         (f"Generated by `python -m validation.cs_e3w` on {dt.date.today():%d %B %Y} (Round 1 PDF stretch case). "
          "Mahindra Treo (387 kg, 7.37 kWh LFP) against a CNG auto (460 kg), 8 years / 280 000 km, one battery "
          "replacement, same engine and data layers as CS-A. The bills of materials are scaled from the CS-A cars "
          "(no three-wheeler BOM is public), so production is a poor-pedigree estimate (A-E3W-01..08)."), "",
         "## 1 Life cycle per vehicle-km", "",
         ("g CO2e/km, median (5th-95th percentile) of paired Monte Carlo runs; *per pkm* at 2.0 passengers; "
          "*P(lower)*: share of runs in which the e-3W is lower."), "",
         "| State | Purchase | Grid | CNG auto | e-3W | e-3W per pkm | Reduction | P(e-3W lower) |",
         "|---|---|---|---|---|---|---|---|"]
    for x in r["rows"]:
        L.append(f"| {STATES[x['state']]} | {x['year']} | {x['grid']} | {_f(x['cng'])} | {_f(x['bev'])} | "
                 f"{x['bev']['median'] / OCCUPANCY:.0f} | {x['reduction']['median']:.0%} | {x['p_bev_lower']:.0%} |")
    L += ["", "## 2 Where the emissions come from (planned grid, median g CO2e/km)", "",
          "| State | Purchase | Vehicle | Production | Use | Maintenance | Battery replacement | End of life | Total |",
          "|---|---|---|---|---|---|---|---|---|"]
    for (st, y), d in r["split"].items():
        for vid, name in (("e3w-auto-cng", "CNG auto"), ("e3w-treo-bev", "e-3W")):
            s = d[vid]
            L.append(f"| {STATES[st]} | {y} | {name} | {s['production']:.1f} | {s['use']:.1f} | {s['maintenance']:.1f} | "
                     f"{s['battery_replacement']:.1f} | {s['end_of_life']:.1f} | {sum(s.values()):.1f} |")
    mh = next((x for x in r["rows"] if (x["state"], x["year"], x["grid"]) == ("IN-MH", 2026, "planned")),
              r["rows"][0])
    dev = lambda ours, itf: f"{ours / itf - 1:+.0%}"
    L += ["", "## 3 Benchmark: ITF (2023), Indian three-wheelers", "",
          ("ITF's Intended Policy Scenario (PDF p.26, p.33) against ours for Maharashtra (the national median grid), "
           "2026 purchase, planned grid. ITF's per-pkm values divide by 1.7 passengers, ours by 2.0 (A-E3W-07)."), "",
          "| | ITF g/vkm | Ours g/vkm | Difference | ITF g/pkm | Ours g/pkm (2.0) | Ours g/pkm (1.7) |",
          "|---|---|---|---|---|---|---|"]
    for key, name, q in (("CNG", "CNG auto", mh["cng"]), ("BEV", "e-3W", mh["bev"])):
        L.append(f"| {name} | {ITF[key]['g_vkm']:.0f} | {q['median']:.0f} | {dev(q['median'], ITF[key]['g_vkm'])} | "
                 f"{ITF[key]['g_pkm']:.0f} | {q['median'] / OCCUPANCY:.0f} | {q['median'] / OCCUPANCY_ITF_RESULTS:.0f} |")
    itf_red = 1 - ITF["BEV"]["g_vkm"] / ITF["CNG"]["g_vkm"]
    L += ["", (f"ITF's reduction from CNG to electric is {itf_red:.0%}; ours is {mh['reduction']['median']:.0%} "
               f"(Maharashtra, 2026, planned). With WRI's 0.057 kWh/km instead of ITF's 0.08 (A-E3W-03) the e-3W is "
               f"{r['wri_mh_2026']:.0f} g CO2e/km."), "",
          "## 4 Readout", ""]
    lo = min(x["reduction"]["median"] for x in r["rows"])
    hi = max(x["reduction"]["median"] for x in r["rows"])
    pmin = min(x["p_bev_lower"] for x in r["rows"])
    L += [(f"Across the three CS-A states, both purchase years and all three grid scenarios the e-3W is "
           f"{lo:.0%}-{hi:.0%} lower than the CNG auto per km, and lower in "
           + ("every paired run. " if pmin == 1.0 else f"at least {pmin:.0%} of paired runs. ") +
           "The three-wheeler's high mileage (280 000 km) makes the use phase dominate, so the result rests on "
           "the energy use per km, which is ITF's on-road value for both vehicles; production, scaled from car "
           "BOMs, is a small share."), ""]
    return "\n".join(L)


def main() -> int:
    r = run()
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    for vid, t in r["templates"].items():
        (TEMPLATE_DIR / f"{vid}.json").write_text(json.dumps(t, indent=2) + "\n")
    OUT.write_text(render(r) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)} and {TEMPLATE_DIR.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
