"""CS-B battery pack (Round 1 PDF §4.6): per kWh, LFP vs NMC-811; imported cells vs domestic assembly with imported
materials vs a 2030 fully domestic chain; recycling vs second life. Monte Carlo n = 1000 on common random numbers
(PDF §4.4); end of life by cut-off (default) and by the Circular Footprint Formula (option, PDF §4.1).

Benchmark (PDF §4.5 item 2, GREET): GREET2 2025's own EV battery (Battery_Sum section 2.3, default cathode NMC622 at
the default EV specific energy) per kWh, against this model run for NMC622 and reconciled step by step:
  (1) specific energy: our pack uses GREET's EV-150 composition and Wh/kg; GREET's default EV uses its own Wh/kg
      (Vehi_Inputs 5.7), so pack materials per kWh scale by the Wh/kg ratio;
  (2) cell manufacturing electricity: GREET's US mix, ours China (A-M-20).
Remaining gap = catalogue material factors (Indian steel / aluminium etc., A-M-xx) and allocation details.

Run:  python -m validation.cs_b_battery
"""
from __future__ import annotations

import numpy as np

from engine import battery as b
from engine import uncertainty as unc

TOL = 0.15                    # PDF §4.5: explain deviations above +/-15 %
D_RANGE = (0.2, 0.4, 0.6)     # A-B-12 second-life displacement sensitivity
ORIGIN_LABEL = {"imported_cells": "imported cells", "domestic_assembly_imported_materials": "domestic assembly",
                "domestic_2030": "domestic chain 2030"}


def _system():
    from api import service
    return service._model()[0]


def table(system, n: int = unc.N_RUNS, grid_scenario: str = "planned") -> dict:
    return b.compare_all(system, n=n, grid_scenario=grid_scenario)


def greet_default_pack() -> dict:
    """GREET2's own EV Li-ion battery: kg CO2e/kWh, chemistry, Wh/kg."""
    from ingestion.etl.greet import G2, GreetFormatError, _sheet
    bs, vi = _sheet(G2, "Battery_Sum"), _sheet(G2, "Vehi_Inputs")
    if "Li-Ion Battery" not in str(bs[175][0]) or "GHGs" not in str(bs[218][0]) or \
            "EV: Conventional" not in str(bs[176][7]) or "EV: Conventional" not in str(bs[21][0]):
        raise GreetFormatError("Battery_Sum: EV Li-ion rows moved")
    if "Cathode Material" not in str(vi[100][0]) or str(vi[103][1]) != "EV" or str(vi[116][1]) != "EV":
        raise GreetFormatError("Vehi_Inputs 5.5 / 5.7 moved")
    menu = {int(k.split(".")[0]): k.split(".", 1)[1].strip() for k in str(vi[103][3]).split(", ")}
    chem = menu[int(vi[103][2])].replace("LFP: Hydrothermal", "LFP")
    return {"kg_per_kwh": bs[218][7] / 1000 / bs[21][2], "chem": chem, "wh_per_kg": float(vi[116][4]),
            "kwh": float(bs[21][2])}


def benchmark(system) -> dict:
    from ingestion.etl import greet_battery, greet_car
    g = greet_default_pack()
    chem = g["chem"]
    x = b.pack_per_kwh(system, chem, n=1)
    ours = float(x["production"][0])
    materials = sum(float(v[0]) for k, v in x["by_group"].items() if k != "cell manufacturing")
    ratio = greet_car.pack(chem, "EV")["wh_per_kg"] / g["wh_per_kg"]
    step1 = ours - materials * (1 - ratio)
    e, gg = greet_battery.electricity(), greet_battery.greet_grid_kg_per_kwh()
    step2 = step1 - e["cells"]["kwh_per_unit"] * (gg["China"] - gg["US"])
    return {"greet": g, "ours": ours, "after_wh_per_kg": step1, "after_us_cells": step2,
            "dev": ours / g["kg_per_kwh"] - 1, "dev_reconciled": step2 / g["kg_per_kwh"] - 1}


def second_life_sensitivity(system, chem: str, n: int = unc.N_RUNS) -> dict[float, float]:
    Q = unc.intensities(system, "gwp100", n, unc.SEED)
    return {d: float(np.median(b.eol_per_kwh(system, chem, "second_life", Q, d=d)["net"])) for d in D_RANGE}


def _q(x: np.ndarray) -> str:
    return f"{np.median(x):6.1f} [{np.percentile(x, 5):5.1f}-{np.percentile(x, 95):5.1f}]"


def main() -> int:
    sy = _system()
    t = table(sy)
    print("CS-B: kg CO2e per kWh of pack, median [90 % interval], n = 1000, planned grid; EoL by CFF (A = 0.2)\n")
    print(f"{'origin':22s} {'EoL':12s} {'LFP':>22s} {'NMC-811':>22s}  P(LFP lower)")
    for o in b.ORIGINS:
        for e in b.EOL:
            lf, nm = t["runs"][("LFP", o, e)]["total"], t["runs"][("NMC811", o, e)]["total"]
            print(f"{ORIGIN_LABEL[o]:22s} {e:12s} {_q(lf):>22s} {_q(nm):>22s}  {t['p_lfp_lower'][(o, e)]:.0%}")
    print("\nOrigin change (kg CO2e/kWh, deterministic), by grid scenario:")
    for gs in ("slow", "planned", "accelerated"):
        row = []
        for c in b.CHEMS:
            for o in b.ORIGINS[1:]:
                row.append(f"{c} {ORIGIN_LABEL[o]} {sum(b.origin_delta(b.flows_per_kwh(c), o, gs).values()):+5.1f}")
        print(f"  {gs:11s} " + "; ".join(row))
    r0 = t["runs"][("LFP", "imported_cells", "recycling")]["eol"]
    r1 = t["runs"][("NMC811", "imported_cells", "recycling")]["eol"]
    print(f"\nRecycling (hydrometallurgical, CFF): LFP burden {np.median(r0['burden']):.1f}, credit "
          f"{np.median(r0['credit_materials']):.1f}; NMC-811 burden {np.median(r1['burden']):.1f}, credit "
          f"{np.median(r1['credit_materials']):.1f} kg CO2e/kWh")
    for c in b.CHEMS:
        s = second_life_sensitivity(sy, c)
        print(f"Second life then recycling, {c}: net EoL " + ", ".join(f"D={d}: {v:+.1f}" for d, v in s.items())
              + " kg CO2e/kWh (A-B-12)")
    bm = benchmark(sy)
    g = bm["greet"]
    print(f"\nBenchmark vs GREET2 default EV battery ({g['chem']}, {g['wh_per_kg']:.1f} Wh/kg, {g['kwh']:.1f} kWh): "
          f"GREET {g['kg_per_kwh']:.1f}, ours {bm['ours']:.1f} kg CO2e/kWh ({bm['dev']:+.0%})")
    print(f"  (1) at GREET's Wh/kg: {bm['after_wh_per_kg']:.1f}; (2) + cells on GREET's US grid: "
          f"{bm['after_us_cells']:.1f} ({bm['dev_reconciled']:+.0%}) -> "
          f"{'within' if abs(bm['dev_reconciled']) <= TOL else 'OUTSIDE'} +/-{TOL:.0%} once reconciled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
