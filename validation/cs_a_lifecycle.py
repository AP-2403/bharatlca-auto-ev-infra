"""CS-A life cycle (Round 1 PDF §4.6): petrol-E20 vs CNG vs strong hybrid vs BEV, in three contrasting states, for 2026
and 2030 purchases, grid scenarios side by side; g CO2e/km, break-even km, hotspots. Benchmark (PDF §4.5 item 2):
the ICCT India review (Anup & Suman 2025), which reports BEVs up to 38 % lower than petrol cars; deviations above
+/-15 % are explained, nothing is tuned.

Assumptions register (case study):
  A-U-10  Three contrasting states, chosen by rule until VAHAN registrations are loaded: the lowest, a median and
          a high consumption-based grid factor among large car markets with their own generation fleet:
          Karnataka (0.36 kg/kWh, FY 2025-26), Maharashtra (0.75, national median, largest car market),
          Uttar Pradesh (0.88). (Zero-factor hydro states and Bihar, 1.00, are small car markets.)
  A-U-11  Home night charging (22:00-06:00) is the default profile for private cars; solar-noon is a sensitivity.
  A-U-12  Purchase year y0 uses grid FY y0-(y0+1) onward for 15 years (grid/scenarios.py, A-N1-08/09).

Run:  python -m validation.cs_a_lifecycle   (ends with the >= 90 % probability policy readout)
"""
from __future__ import annotations

from engine import eol, logistics, recycled
from engine import scenario as scn
from engine.from_templates import system_from_templates
from engine.lifecycle import LIFETIME_KM, LIFETIME_YEARS, PT_CLASS, life_cycle
from engine.uncertainty import deterministic_intensities
from engine.usephase import breakeven_km
from ingestion.etl import eol_n7, greet_car
from validation import cs_a_production as csp

STATES = {"IN-KA": "Karnataka", "IN-MH": "Maharashtra", "IN-UP": "Uttar Pradesh"}       # A-U-10
PURCHASE_YEARS = (2026, 2030)
SCENARIOS = ("slow", "planned", "accelerated")
CHARGING = "home_night"                                                                    # A-U-11
GREET_PT = {"ICE": "ICEV", "HEV": "HEV", "BEV": "EV"}
# ICCT review Table 5 (sedans, g CO2e/km, min-max of 59 estimates) and Table 6 (BEV relative to ICE)
ICCT_SEDAN = {"ICE": (122.0, 285.0, 207.7), "HEV": (92.0, 241.9, 157.6), "BEV": (90.0, 325.0, 211.4)}
ICCT_HATCH = {"ICE": (213.0, 257.2, 235.1), "BEV": (131.5, 162.0, 146.8)}
ICCT_BEV_VS_ICE = {"sedan": (-0.262, 0.140), "hatchback": (-0.383, -0.370)}


def use_inputs(vehicle: dict, state: str, y0: int, scenario: str):
    return scn.use_inputs(vehicle, {"state": state, "purchase_year": y0, "grid_scenario": scenario,
                                    "charging_profile": CHARGING})


def run(states=tuple(STATES), years=PURCHASE_YEARS, scenarios=SCENARIOS, n_battery_replacements: float = 0.0) -> list[dict]:
    sysm = system_from_templates(csp.templates())
    prod = {r["id"]: r for r in csp.run()}
    q = deterministic_intensities(sysm)[None, :]
    out = []
    for v in csp.vehicles():
        veh, bom = v["vehicle"], v["bom"]
        p = prod[veh["id"]]
        repl = greet_car.replacements(GREET_PT[PT_CLASS[veh["powertrain"]]])
        dist = float(logistics.distribution(csp.OEM.get(veh["id"]), bom)["total"][0])        # imported cells (default)
        for st in states:
            for y0 in years:
                for sc in scenarios:
                    u = use_inputs(veh, st, y0, sc)
                    e = eol.evaluate(sysm, eol.terms(sysm, veh, bom, "cutoff", y0 + u.lifetime_years), q)["net"][0]
                    rc = recycled.battery_delta(sysm, bom, eol_n7.ev_recycled_content(y0))   # BWMR minimum, cut-off
                    r = life_cycle(sysm, veh, bom, p["total"] + rc, u, repl, n_battery_replacements, p["assembly_process"],
                                   eol=float(e), refrigerant=eol.refrigerant_use(u.lifetime_years), distribution=dist)                     # N7 cut-off default (engine/eol.py)
                    out.append({"id": veh["id"], "powertrain": veh["powertrain"], "state": st, "year": y0,
                                "scenario": sc, **r})
    return out


def breakevens(rows: list[dict]) -> list[dict]:
    """km after which the BEV stays below each alternative, per state / year / scenario."""
    key = {(r["id"], r["state"], r["year"], r["scenario"]): r for r in rows}
    out = []
    for (vid, st, y, sc), bev in key.items():
        if bev["powertrain"] != "BEV":
            continue
        for (oid, ost, oy, osc), o in key.items():
            if (ost, oy, osc) == (st, y, sc) and o["powertrain"] != "BEV":
                out.append({"state": st, "year": y, "scenario": sc, "vs": o["powertrain"],
                            "km": breakeven_km(bev["km"], bev["cumulative"], o["cumulative"]),
                            "rel": bev["total"] / o["total"] - 1})
    return out


def main() -> int:
    rows = run()
    e20, e20_ci = scn.e20_pathway()
    print(f"E20 {e20_ci:.1f} g/MJ (x_E {e20.bio_energy_share:.3f}); CNG {scn.cng_pathway()[1]:.1f} g/MJ "
          f"(LNG {scn._lng_share():.0%}); grid life-cycle x{scn.grid_lc():.3f}; lifetime {LIFETIME_KM:,.0f} km / {LIFETIME_YEARS} y; charging {CHARGING}")
    print(f"\n{'vehicle':22s} {'state':6s} {'year':4s} " + " ".join(f"{s:>11s}" for s in SCENARIOS) + "   g CO2e/km")
    for vid in sorted({r["id"] for r in rows}):
        for st in STATES:
            for y in PURCHASE_YEARS:
                vals = {r["scenario"]: r["g_per_km"] for r in rows if (r["id"], r["state"], r["year"]) == (vid, st, y)}
                print(f"{vid:22s} {st:6s} {y:4d} " + " ".join(f"{vals[s]:11.1f}" for s in SCENARIOS))
    print("\nstages, Maharashtra 2026 planned (kg CO2e):")
    for r in rows:
        if (r["state"], r["year"], r["scenario"]) == ("IN-MH", 2026, "planned"):
            print(f"  {r['id']:22s} " + ", ".join(f"{k} {v:,.0f}" for k, v in r["stages"].items() if v)
                  + f"  = {r['total']:,.0f} ({r['g_per_km']:.0f} g/km)")
    print("\nBEV vs alternatives, planned scenario:")
    for b in breakevens(rows):
        if b["scenario"] == "planned":
            km = "never" if b["km"] is None else f"{b['km']:,.0f} km"
            print(f"  {b['state']} {b['year']} vs {b['vs']:14s} {b['rel']:+.1%} over life; break-even {km}")
    print("\nICCT review benchmark (Table 5 sedans / Table 6):")
    for r in rows:
        if (r["state"], r["year"], r["scenario"]) == ("IN-MH", 2026, "planned"):
            cls = PT_CLASS[r["powertrain"]]
            lo, hi, mean = ICCT_SEDAN[cls]
            flag = "within" if lo * 0.85 <= r["g_per_km"] <= hi * 1.15 else "OUTSIDE"
            print(f"  {r['id']:22s} {r['g_per_km']:5.0f} g/km vs ICCT {cls} sedan {lo:.0f}-{hi:.0f} (mean {mean:.0f}): {flag}")
    lo, hi = ICCT_BEV_VS_ICE["sedan"]
    for b in breakevens(rows):
        if b["scenario"] == "planned" and b["vs"] == "petrol-E20" and b["year"] == 2026:
            print(f"  BEV vs petrol {b['state']}: {b['rel']:+.1%} (ICCT sedans {lo:+.1%} to {hi:+.1%}; "
                  f"hatchbacks up to {ICCT_BEV_VS_ICE['hatchback'][0]:+.1%})")
    print(f"\npolicy readout (PDF §4.6): P(BEV lower over life), {N_RUNS} paired Monte Carlo runs; * = >= 90 %")
    for r in policy_readout():
        cells = "  ".join(f"{alt} {p:4.0%}{'*' if p >= 0.9 else ' '}" for alt, p in r["p_bev_lower"].items())
        print(f"  {r['state']} {r['year']} {r['scenario']:11s} {cells}")
    return 0


N_RUNS = 1000


def policy_readout(states=tuple(STATES), years=PURCHASE_YEARS, scenarios=SCENARIOS, n_runs: int = N_RUNS) -> list[dict]:
    """Where the BEV is lower with >= 90 % probability (PDF §4.6 CS-A output), per state, purchase year and grid
    scenario, from the API's paired Monte Carlo (common random numbers, engine/uncertainty.py)."""
    from api import service
    vs = {v["powertrain"]: v["id"] for v in service.vehicles()}
    out = []
    for st in states:
        for y in years:
            sc = {"state": st, "purchase_year": y, "charging_profile": CHARGING}
            alts = [{"label": pt, "vehicle_id": vs[pt], "scenario": sc} for pt in ("BEV", "petrol-E20", "CNG", "strong-hybrid")]
            res = service.compare(alts, list(scenarios), n_runs=n_runs)
            for gs in scenarios:
                p = {pw["b"]: pw["p_a_lower"] for pw in res["pairwise"] if pw["a"] == "BEV" and pw["grid_scenario"] == gs}
                out.append({"state": st, "year": y, "scenario": gs, "p_bev_lower": p})
    return out


if __name__ == "__main__":
    raise SystemExit(main())
