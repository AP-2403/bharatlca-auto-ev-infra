"""CS-C body materials (Round 1 PDF, stretch case study): body-in-white of equal stiffness and crash performance in
mild steel by Indian route (with Green Steel Taxonomy bands), AHSS, primary vs recycled wrought aluminium and GFRP;
production emissions against the use-phase saving from the lighter car, for the four CS-A cars.

  m_option   = m_steel,BIW x r           r: substitution ratio, mass of the option that replaces 1 kg mild steel at
                                         equal stiffness and crash performance (Kelly et al. 2015 SI Table S4, DOE)
  production = m_option x EF_option      EF: cradle-to-gate kg CO2e/kg from the BharatLCA-Auto database
  use change = U x e x (m_option - m_steel,BIW) / m_kerb
                                         U: the car's life-cycle use-phase GHG (engine, CS-A scenario);
                                         e: elasticity of energy use to vehicle mass (GREET 2025, A-CSC-03)
  net change = production change + use change, against the BF-BOF mild-steel body (the CS-A baseline)
  breakeven  = production increase / use saving per km (km driven before a lighter body pays back)

Assumptions register:
  A-CSC-01  The body-in-white is the 'body' steel line of the CS-A bill of materials (GREET 2025 body system,
            A-V-05): 317 kg in the Dzire, 326 kg in the Tigor EV, 448 kg in the City e:HEV. All of it is
            replaced; the body's other materials (plastics, glass, trim) do not change.
  A-CSC-02  Substitution ratios are the DOE low-high ranges in Kelly et al. 2015 SI Table S4 (PDF p.5), uniform over
            the range, midpoint central: mild steel -> AHSS 0.70-0.90, -> wrought aluminium 0.40-0.70,
            -> GFRP 0.65-0.75. Rerouting mild steel (another Indian route) keeps the mass (ratio 1).
  A-CSC-03  Use-phase energy scales with vehicle mass by the elasticity implied by GREET 2025 lightweight vs
            conventional cars (GREET2 'Car' row 4 weights, 'Vehi_Inputs' row 154 fuel-economy ratios), powertrain
            resized: ICEV 0.70 (petrol, CNG), HEV 0.68, EV 0.68. Applied to the life-cycle average use-phase GHG
            per km, so a BEV on a decarbonising grid gets the lifetime-average grid, not each year's.
  A-CSC-04  AHSS has the same cradle-to-gate kg CO2e/kg as mild steel sheet of the same route (Kelly et al. Table
            S1 gives steel, HSS and AHSS equal GHG per kg).
  A-CSC-05  Steel by route: the automotive sheet process (BF-BOF crude, GREET finishing re-run with Indian
            electricity) with its crude-steel input taken from the other MoS 2024 route instead. The finishing
            stage is unchanged.
  A-CSC-06  Wrought aluminium "primary" and "recycled": the database's wrought-aluminium process with all its
            purchased ingot (0.67 kg per kg; the rest of the 1.39-1.55 kg ingot per kg is the forming stage's own
            remelted scrap, A-M-13) from Indian primary (coal-based smelting) or from Indian secondary (scrap)
            ingot; forming and remelting are unchanged. GFRP is GREET 2025 as published (US energy, not re-run; gap-filling level 4).
  A-CSC-07  Green Steel Taxonomy band (MoS, 23 Dec 2024, p.4: 5-star < 1.6, 4-star 1.6-2.0, 3-star 2.0-2.2 t
            CO2e/t finished steel, none above 2.2) is read from the route's crude-steel emissions per tonne of
            finished steel (crude x the sheet process's crude input per kg); the taxonomy also counts rolling, so
            the band is if anything one step too generous.

Run:  python -m validation.cs_c_body     -> docs/cs_c_body_materials.md
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "cs_c_body_materials.md"
STATES = {"IN-MH": "Maharashtra", "IN-KA": "Karnataka", "IN-UP": "Uttar Pradesh"}
CENTRAL_STATE = "IN-MH"
PURCHASE_YEAR = 2027
N_DRAWS = 2000
SEED = 42

STEEL_SHEET = "steel-automotive-in-2023"
ROUTES = {          # crude-steel process (MoS 2024 routes, data/templates/steel_routes_mos2024.json)
    "BF-BOF": "steel-crude-bf-bof-in-2023",
    "coal DRI-IF": "steel-crude-coal-dri-if-in-2023",
    "gas DRI-EAF": "steel-crude-gas-dri-eaf-in-2023",
    "syngas DRI-EAF": "steel-crude-syngas-dri-eaf-in-2023",
    "scrap EAF": "steel-crude-scrap-eaf-in-2023",
}
AL_WROUGHT = "aluminium-wrought-in-2023"
GFRP = "gfrp-greet-us-2023"
RATIO = {"mild steel": (1.0, 1.0), "AHSS": (0.70, 0.90), "wrought aluminium": (0.40, 0.70),
         "GFRP": (0.65, 0.75)}                                               # A-CSC-02, Kelly SI Table S4 (DOE)

# GREET 2025 (A-CSC-03): curb weight lb (conventional, lightweight), fuel-economy ratio lightweight/conventional
GREET_LW = {"ICEV": (3263.6, 2692.5, 1.1387), "HEV": (3516.9, 2838.8, 1.1504), "EV": (3833.0, 3170.2, 1.1330)}
PT_GREET = {"petrol-E20": "ICEV", "CNG": "ICEV", "diesel": "ICEV", "strong-hybrid": "HEV", "BEV": "EV"}
BANDS = [(1.6, "5-star"), (2.0, "4-star"), (2.2, "3-star")]                 # t CO2e / t finished steel (A-CSC-07)


def elasticity(cls: str) -> float:
    """Fractional change in energy use per fractional change in vehicle mass (GREET 2025 lightweight car)."""
    conv, light, fe = GREET_LW[cls]
    return (1 - 1 / fe) / (1 - light / conv)


def band(t_per_t: float) -> str:
    return next((name for lim, name in BANDS if t_per_t < lim), "not green (> 2.2)")


def _provider(system, process_id: str, flow_id: str) -> tuple[str, float]:
    """(provider process, amount per reference unit) of one technosphere input of a process."""
    hits = [e for e in system.exchanges if e.process_id == process_id and e.kind == "technosphere"
            and e.direction == "input" and e.flow_id == flow_id]
    if len(hits) != 1:
        raise ValueError(f"{process_id}: expected one {flow_id} input, found {len(hits)}")
    return hits[0].provider_process_id, hits[0].amount


def materials(system) -> dict:
    """kg CO2e per kg of each body option, and each steel route's taxonomy band (A-CSC-04..07)."""
    def gwp(pid: str) -> float:
        return float(system.solve({pid: 1.0}).score("gwp100"))
    sheet = gwp(STEEL_SHEET)
    crude_pid, crude_kg = _provider(system, STEEL_SHEET, "steel-crude")
    finishing = sheet - crude_kg * gwp(crude_pid)
    out: dict[str, dict] = {}
    for route, pid in ROUTES.items():
        c = gwp(pid)
        ef = finishing + crude_kg * c
        tfs = crude_kg * c
        out[f"mild steel, {route}"] = {"material": "mild steel", "route": route, "ef": ef, "t_per_tfs": tfs,
                                       "band": band(tfs)}
        if route in ("BF-BOF", "scrap EAF"):
            out[f"AHSS, {route}"] = {"material": "AHSS", "route": route, "ef": ef, "t_per_tfs": tfs, "band": band(tfs)}
    wr = gwp(AL_WROUGHT)
    prim_pid, prim_kg = _provider(system, AL_WROUGHT, "aluminium-primary-ingot")
    sec_pid, sec_kg = _provider(system, AL_WROUGHT, "aluminium-secondary-ingot")
    p, s = gwp(prim_pid), gwp(sec_pid)
    forming = wr - prim_kg * p - sec_kg * s
    ingot = prim_kg + sec_kg
    out["wrought aluminium, primary"] = {"material": "wrought aluminium", "route": "Indian primary ingot",
                                         "ef": forming + ingot * p}
    out["wrought aluminium, recycled"] = {"material": "wrought aluminium", "route": "Indian secondary ingot",
                                          "ef": forming + ingot * s}
    out["GFRP"] = {"material": "GFRP", "route": "GREET 2025 (US)", "ef": gwp(GFRP)}
    return out


def use_phase(vehicle_id: str, state: str) -> dict:
    """The CS-A car's deterministic life-cycle use-phase GHG (kg) and lifetime km in one state."""
    from api import service
    from engine import scenario as scn
    s = scn.resolve({"state": state, "purchase_year": PURCHASE_YEAR, "charging_profile": "home_night"})
    r = service._run(vehicle_id, s, 1)
    return {"use_kg": float(r["lc"]["stages"]["use"][0]), "total_kg": float(r["lc"]["total"][0]),
            "km": float(s["lifetime_km"])}


def evaluate(car: dict, use: dict, mats: dict, draws: int = N_DRAWS, seed: int = SEED) -> list[dict]:
    """Every body option for one car and state, with the substitution-ratio range as uniform draws."""
    rng = np.random.default_rng(seed)
    u01 = rng.random(draws)
    m0 = car["biw_kg"]
    e = elasticity(PT_GREET[car["powertrain"]])
    base = mats["mild steel, BF-BOF"]["ef"] * m0
    per_km = use["use_kg"] / use["km"]
    rows = []
    for name, m in mats.items():
        lo, hi = RATIO[m["material"]]
        r = lo + (hi - lo) * u01
        mass = m0 * r
        prod = mass * m["ef"] - base
        use_d = use["use_kg"] * e * (mass - m0) / car["kerb_kg"]
        net = prod + use_d
        c = (lo + hi) / 2
        mc, pc = m0 * c, m0 * c * m["ef"] - base
        uc = use["use_kg"] * e * (mc - m0) / car["kerb_kg"]
        sk = -per_km * e * (mc - m0) / car["kerb_kg"]                  # kg CO2e saved per km (> 0 when lighter)
        rows.append({"option": name, **m, "ratio": (lo, hi), "mass": mc, "dm": mc - m0, "prod": pc, "use": uc,
                     "net": pc + uc, "net_p5": float(np.percentile(net, 5)), "net_p95": float(np.percentile(net, 95)),
                     "p_lower": float(np.mean(net < 0)),
                     "breakeven_km": pc / sk if pc > 0 and sk > 0 else None,
                     "net_pct": (pc + uc) / use["total_kg"], "prod_draws_mean": float(prod.mean()),
                     "use_draws_mean": float(use_d.mean())})
    return rows


def cars() -> list[dict]:
    from api import service
    out = []
    for v in service.vehicles():
        d = service.vehicle(v["id"])
        biw = sum(b["mass_kg"] for b in d["bom"] if b["component"] == "body" and b["material"] == "steel")
        out.append({"id": d["id"], "name": d["name"], "powertrain": d["powertrain"], "kerb_kg": d["kerb_mass_kg"],
                    "biw_kg": biw})
    return out


def run(states: dict = STATES, draws: int = N_DRAWS) -> dict:
    from api import service
    system = service._model()[0]
    mats = materials(system)
    res = []
    for car in cars():
        for st in states:
            use = use_phase(car["id"], st)
            res.append({"car": car, "state": st, "use": use, "rows": evaluate(car, use, mats, draws)})
    return {"materials": mats, "results": res, "elasticity": {k: elasticity(k) for k in GREET_LW}}


def _km(x: float | None) -> str:
    return "–" if x is None else ("never in 15 years" if x > 150_000 else f"{x:,.0f} km")


def render(r: dict) -> str:
    m = r["materials"]
    L = ["# CS-C body materials: lighter body-in-white vs its production emissions", "",
         (f"Generated by `python -m validation.cs_c_body` on {dt.date.today():%d %B %Y} (Round 1 PDF, case study C). "
          "The CS-A cars' body-in-white is rebuilt for equal stiffness and crash performance in each material; "
          "production emissions are set against the use-phase saving from the lighter car. Assumptions "
          "A-CSC-01..07; substitution ratios from Kelly et al. 2015 (Argonne, ES&T) SI Table S4; mass effect from "
          "GREET 2025."), "",
         "## 1 Body materials", "",
         "| Option | kg CO2e/kg | Mass vs mild steel | Green Steel Taxonomy (t CO2e/t finished steel) |",
         "|---|---|---|---|"]
    for name, x in m.items():
        lo, hi = RATIO[x["material"]]
        ratio = "1" if lo == hi else f"{lo:.2f}-{hi:.2f}"
        tax = f"{x['band']} ({x['t_per_tfs']:.2f})" if "band" in x else "–"
        L.append(f"| {name} | {x['ef']:.2f} | {ratio} | {tax} |")
    e = r["elasticity"]
    L += ["", (f"Mass effect on use-phase energy (GREET 2025 lightweight vs conventional car, powertrain resized): "
               f"{e['ICEV']:.2f} for petrol and CNG, {e['HEV']:.2f} for the hybrid, {e['EV']:.2f} for the BEV "
               "(a 10% lighter car uses that many tenths of 10% less energy)."), ""]
    central = [x for x in r["results"] if x["state"] == CENTRAL_STATE]
    L += [f"## 2 Per car ({STATES[CENTRAL_STATE]}, {PURCHASE_YEAR} purchase, planned grid, 15 years / 1.5 lakh km)", "",
          ("Changes against the CS-A body (mild steel, BF-BOF). Negative = lower emissions. *Net* is the life-cycle "
           "change with its 5-95% range over the substitution-ratio range; *P(lower)* the share of draws below the "
           "baseline."), ""]
    for x in central:
        c = x["car"]
        L += [f"### {c['name']}", "",
              (f"Body-in-white {c['biw_kg']:.0f} kg of {c['kerb_kg']:.0f} kg kerb; life cycle "
               f"{x['use']['total_kg'] / 1000:.1f} t CO2e, of which use {x['use']['use_kg'] / 1000:.1f} t."), "",
              "| Option | Body kg | Production | Use phase | Net (5-95%) | Net % of life cycle | P(lower) | Pays back after |",
              "|---|---|---|---|---|---|---|---|"]
        for o in x["rows"]:
            L.append(f"| {o['option']} | {o['mass']:.0f} | {o['prod']:+,.0f} | {o['use']:+,.0f} | "
                     f"{o['net']:+,.0f} ({o['net_p5']:+,.0f} to {o['net_p95']:+,.0f}) | {o['net_pct']:+.1%} | "
                     f"{o['p_lower']:.0%} | {_km(o['breakeven_km'])} |")
        L.append("")
    L += ["## 3 By state (net life-cycle change, kg CO2e, central ratio)", "",
          "| Car | Option | " + " | ".join(STATES[s] for s in STATES) + " |", "|---|---|" + "---|" * len(STATES)]
    by = {(x["car"]["id"], x["state"]): {o["option"]: o for o in x["rows"]} for x in r["results"]}
    for c in {x["car"]["id"]: x["car"] for x in r["results"]}.values():
        for opt in ("AHSS, BF-BOF", "mild steel, scrap EAF", "wrought aluminium, primary",
                    "wrought aluminium, recycled", "GFRP"):
            L.append(f"| {c['name']} | {opt} | " + " | ".join(f"{by[(c['id'], s)][opt]['net']:+,.0f}" for s in STATES)
                     + " |")
    L += ["", "## 4 Reading", ""] + _reading(r) + ["", ("Limits: one body-in-white mass per car from GREET's body "
          "system (A-CSC-01); crash performance is carried only by the substitution ratio; GFRP is a US proxy; end of "
          "life of the body is not credited (cut-off, as CS-A)."), ""]
    return "\n".join(L)


def _reading(r: dict) -> list[str]:
    out = []
    central = {x["car"]["powertrain"]: {o["option"]: o for o in x["rows"]} for x in r["results"]
               if x["state"] == CENTRAL_STATE}
    m = r["materials"]
    bf, scrap = m["mild steel, BF-BOF"], m["mild steel, scrap EAF"]
    out.append(f"- Steel by route: scrap-EAF sheet is {scrap['ef']:.2f} kg CO2e/kg against BF-BOF {bf['ef']:.2f}; "
               f"BF-BOF crude steel ({bf['t_per_tfs']:.2f} t/t finished steel) is {bf['band']} under the Green "
               f"Steel Taxonomy, scrap EAF ({scrap['t_per_tfs']:.2f}) {scrap['band']}.")
    for pt, opts in central.items():
        best = min(opts.values(), key=lambda o: o["net"])
        grade, route = opts["AHSS, BF-BOF"]["net"], opts["mild steel, scrap EAF"]["net"]
        prim = opts["wrought aluminium, primary"]
        out.append(f"- {pt}: lowest life cycle with {best['option']} ({best['net']:+,.0f} kg CO2e, "
                   f"{best['net_pct']:+.1%}). Changing grade (AHSS, BF-BOF: {grade:+,.0f}) saves "
                   f"{'more' if grade < route else 'less'} than changing route (mild steel, scrap EAF: {route:+,.0f}); "
                   f"primary aluminium {prim['net']:+,.0f} (P(lower) {prim['p_lower']:.0%}), recycled "
                   f"{opts['wrought aluminium, recycled']['net']:+,.0f}.")
    return out


def main() -> int:
    r = run()
    OUT.write_text(render(r))
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
