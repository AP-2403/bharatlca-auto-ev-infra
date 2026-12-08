"""CAFE III cross-check (Round 1 PDF, CS-A readout: life-cycle evidence vs super-credits and neutrality factors).

For each CS-A car, what CAFE 2027-32 credits it with is set against what the life-cycle model says it saves, in the
three CS-A states, for 2027 and 2031 purchases (first and last CAFE year).

CAFE side (Ministry of Power revised draft "CAFE 2027", 16 Jul 2026, data/raw/vehicles/
ee9eb7febe38828e495f3abbae3da3de.pdf, whose Table 1.1 targets are the ones notified on 30 Sep 2026, PIB release
2316792; the first BEE draft of 25 Sep 2025 is shown for comparison):
  FC_i    petrol-equivalent fuel consumption, l/100 km (§4(2), Table 1.2): petrol l/100 km; CNG kg/100 km x 1.1563;
          electricity kWh/100 km x 0.1028
  CNF     carbon neutrality factor on tailpipe CO2 (§4(5)): petrol E20-E30 8 %, CNG 5 % (or the CBG blend if
          higher); none for BEV
  v_i     super credit, volume derogation factor (Table 1.4): BEV 3.0, PHEV 2.5, strong hybrid 1.6 (2.0 in the
          2025 draft), flex-fuel 1.1, others 1
  credited reduction = v_i x (FC_eff,petrol - FC_eff,i) / FC_eff,petrol: the change in a petrol-dominated fleet's
          average from selling car i instead of the petrol car, in units of one petrol car's fuel use
Life-cycle side: median life-cycle g CO2e/km and P(lower than the petrol car), paired Monte Carlo (api.service.compare).

Assumptions register:
  A-CAFE-01  The revised draft CAFE 2027 (Ministry of Power, 16 Jul 2026, Tables 1.1-1.4, §4(2)-(6)) gives the
             conversion factors, neutrality factors and super credits. Its targets (a, b = 1,229 kg, c = 3.996 ->
             3.3273 l/100 km) are those of the final norms (PIB, 30 Sep 2026), so it is taken as the notified text;
             the gazette (S.O. 5346(E)) itself is not loaded and should replace it when it is.
  A-CAFE-02  Type-approval energy is the CS-A brochure MIDC value (A-V-01..04); the BEV's kWh/100 km is the wall-socket
             value the model uses, which may be above the type-approval figure CAFE uses (charging loss), so the BEV's
             FC is if anything overstated (its credit understated).
  A-CAFE-03  The strong hybrid runs on E20 petrol and gets the petrol CNF (8 %); it is not a flex-fuel hybrid (2.5).
  A-CAFE-04  The CNF is compared with the model's well-to-wheel reduction of the fuel against its fossil reference:
             E20 vs E0 petrol per MJ (ethanol feedstock mix, LUC on and off), CNG with the model's CBG share (0 until
             SATAT data are loaded, A-U-05).

Run:  python -m validation.cafe_check     -> docs/cafe_cross_check.md
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "cafe_cross_check.md"
STATES = {"IN-KA": "Karnataka", "IN-MH": "Maharashtra", "IN-UP": "Uttar Pradesh"}
YEARS = (2027, 2031)
N_RUNS = 1000

# Revised draft CAFE 2027 (Ministry of Power, 16 Jul 2026) = the notified targets
PETROL_EQ = {"petrol-E20": 1.0, "strong-hybrid": 1.0, "CNG": 1.1563, "BEV": 0.1028, "diesel": 1.1168}   # Table 1.2
CNF = {"petrol-E20": 0.08, "strong-hybrid": 0.08, "CNG": 0.05, "BEV": 0.0, "diesel": 0.0}             # §4(5)
SUPER = {"BEV": 3.0, "strong-hybrid": 1.6}                                                             # Table 1.4
TARGET_DRAFT = {"2027-28": 3.7264, "2031-32": 3.0139}          # BEE draft 25 Sep 2025, Table 1 c at b = 1170 kg
TARGET_FINAL = {"2027-28": 3.996, "2031-32": 3.3273}          # Table 1.1 c at b = 1229 kg = PIB 30 Sep 2026


def regulatory(vehicle: dict) -> dict:
    """CAFE accounting for one car (petrol-equivalent l/100 km, after CNF, super credit)."""
    pt = vehicle["powertrain"]
    fc = vehicle["lab_energy"] * 100 * PETROL_EQ[pt]
    return {"fc": fc, "cnf": CNF[pt], "fc_eff": fc * (1 - CNF[pt]), "v": SUPER.get(pt, 1.0)}


def fuels() -> dict:
    """Model well-to-wheel reductions to compare with the CNF (A-CAFE-04)."""
    from engine import scenario as scn
    out = {}
    for luc in (True, False):
        fp, blend = scn.e20_pathway("mix", luc)
        petrol = fp.wtw_fossil * 1000
        out[f"e20_luc_{'on' if luc else 'off'}"] = {"blend": blend, "petrol": petrol, "reduction": 1 - blend / petrol,
                                                     "ethanol_energy_share": fp.bio_energy_share}
    _, cng = scn.cng_pathway("mix")
    out["cng"] = {"ci": cng, "cbg_share": 0.0}
    return out


def run(n_runs: int = N_RUNS) -> dict:
    from api import service
    cars = {v["powertrain"]: service.vehicle(v["id"]) | {"id": v["id"]} for v in service.vehicles()}
    reg = {pt: regulatory(c) for pt, c in cars.items()}
    p0 = reg["petrol-E20"]
    for r in reg.values():
        r["credited"] = r["v"] * (p0["fc_eff"] - r["fc_eff"]) / p0["fc_eff"]
        r["tailpipe_reduction"] = 1 - r["fc"] / p0["fc"]
    rows = []
    for st in STATES:
        for y in YEARS:
            sc = {"state": st, "purchase_year": y, "charging_profile": "home_night"}
            alts = [{"label": pt, "vehicle_id": c["id"], "scenario": sc} for pt, c in cars.items()]
            res = service.compare(alts, ["planned"], n_runs=n_runs)
            med = {r["label"]: r["result"]["total"]["median"] * 1000 for r in res["results"]}
            pl = {}
            for pw in res["pairwise"]:
                if pw["b"] == "petrol-E20":
                    pl[pw["a"]] = pw["p_a_lower"]
                elif pw["a"] == "petrol-E20":
                    pl[pw["b"]] = 1 - pw["p_a_lower"]
            for pt in cars:
                if pt == "petrol-E20":
                    continue
                lc = 1 - med[pt] / med["petrol-E20"]
                rows.append({"state": st, "year": y, "powertrain": pt, "g_km": med[pt], "petrol_g_km": med["petrol-E20"],
                             "lc_reduction": lc, "p_lower": pl[pt], "credited": reg[pt]["credited"],
                             "ratio": reg[pt]["credited"] / lc if lc > 0 else None})
    return {"cars": {pt: {"name": c["name"], **reg[pt]} for pt, c in cars.items()}, "rows": rows, "fuels": fuels(),
            "n_runs": n_runs}


def _p(x: float) -> str:
    return f"{x:+.0%}" if x < 0 else f"{x:.0%}"


def _span(xs: list[float]) -> str:
    """Life-cycle change as words: '38% lower', '4% higher', '5% to 44% lower'."""
    lo, hi = min(xs), max(xs)
    word = lambda v: f"{abs(v):.0%} {'lower' if v >= 0 else 'higher'}"
    if f"{lo:.0%}" == f"{hi:.0%}":
        return word(lo)
    if lo >= 0 or hi < 0:
        return f"{abs(lo if lo >= 0 else hi):.0%} to {word(hi if lo >= 0 else lo)}"
    return f"between {word(lo)} and {word(hi)}"


def render(r: dict) -> str:
    c, f = r["cars"], r["fuels"]
    L = ["# CAFE III cross-check: life-cycle evidence vs super credits and neutrality factors", "",
         (f"Generated by `python -m validation.cafe_check` on {dt.date.today():%d %B %Y} (CS-A readout, Round 1 "
          "PDF). CAFE parameters are from the Ministry of Power revised draft *CAFE 2027* (16 Jul 2026), whose "
          "targets are the ones notified on 30 Sep 2026 (PIB release 2316792). The strong hybrid's super credit is "
          "1.6 there (2.0 in the first BEE draft of 25 Sep 2025). The gazette text itself is not loaded "
          "(A-CAFE-01..04)."), "",
         "Fleet target at the reference weight, petrol-equivalent l/100 km:", "",
         "| | 2027-28 | 2031-32 |", "|---|---|---|",
         f"| First BEE draft, 25 Sep 2025 (c at 1,170 kg) | {TARGET_DRAFT['2027-28']} | {TARGET_DRAFT['2031-32']} |",
         f"| Revised draft 16 Jul 2026 = notified (c at 1,229 kg) | {TARGET_FINAL['2027-28']} | {TARGET_FINAL['2031-32']} |", "",
         "## 1 How CAFE counts each car", "",
         ("| Car | Petrol-eq. l/100 km | Neutrality factor | After CNF | Super credit | Tailpipe-fuel reduction vs petrol "
          "| Credited reduction vs petrol |"), "|---|---|---|---|---|---|---|"]
    for pt in ("petrol-E20", "CNG", "strong-hybrid", "BEV"):
        x = c[pt]
        tail = "–" if pt == "petrol-E20" else _p(x["tailpipe_reduction"])
        cred = "–" if pt == "petrol-E20" else f"{x['credited']:.2f} petrol cars"
        L.append(f"| {x['name']} | {x['fc']:.2f} | {x['cnf']:.0%} | {x['fc_eff']:.2f} | {x['v']:g} | {tail} | {cred} |")
    L += ["", ("*Credited reduction* = super credit × (petrol car's fuel after CNF − this car's) ÷ petrol car's: how much "
               "selling this car instead of the petrol car lowers a mostly-petrol fleet's average, counted in petrol "
               "cars' worth of fuel. Above 1 means CAFE counts the car as better than a car using no fuel at all."), "",
          "## 2 Credited vs life-cycle reduction (planned grid)", "",
          (f"Life-cycle: median g CO2e/km over 15 years / 1.5 lakh km and the probability of being lower than the "
           f"petrol-E20 car, {r['n_runs']} paired Monte Carlo runs. *Ratio* = credited ÷ life-cycle reduction: 1 "
           "means CAFE rewards the car in proportion to its life-cycle benefit."), "",
          "| State | Purchase | Car | g CO2e/km (petrol) | Life-cycle reduction | P(lower) | Credited | Ratio |",
          "|---|---|---|---|---|---|---|---|"]
    for x in r["rows"]:
        ratio = "no life-cycle benefit" if x["ratio"] is None else f"{x['ratio']:.1f}×"
        L.append(f"| {STATES[x['state']]} | {x['year']} | {x['powertrain']} | {x['g_km']:.0f} ({x['petrol_g_km']:.0f}) | "
                 f"{_p(x['lc_reduction'])} | {x['p_lower']:.0%} | {x['credited']:.2f} | {ratio} |")
    on, off = f["e20_luc_on"], f["e20_luc_off"]
    L += ["", "## 3 Carbon neutrality factor vs the fuel's life-cycle reduction", "",
          "| Fuel | CAFE CNF (on tailpipe CO2) | Model well-to-wheel reduction vs fossil reference |", "|---|---|---|",
          (f"| E20 petrol | 8 % | {on['reduction']:.1%} with land-use change, {off['reduction']:.1%} without "
           f"({on['blend']:.1f} / {off['blend']:.1f} vs {on['petrol']:.1f} g CO2e/MJ; ethanol "
           f"{on['ethanol_energy_share']:.1%} of energy) |"),
          f"| CNG | 5 % (or the CBG blend if higher) | 0 % (CBG share 0 until SATAT data are loaded; {f['cng']['ci']:.1f} g CO2e/MJ) |",
          "", "## 4 Readout", ""]
    bev = [x for x in r["rows"] if x["powertrain"] == "BEV"]
    hev = [x for x in r["rows"] if x["powertrain"] == "strong-hybrid"]
    cng = [x for x in r["rows"] if x["powertrain"] == "CNG"]
    rb = [x["ratio"] for x in bev if x["ratio"]]
    L += [(f"- **BEV super credit.** CAFE counts one {c['BEV']['name']} as {c['BEV']['credited']:.2f} petrol cars' "
           f"worth of fuel saved. Its life cycle is {_span([x['lc_reduction'] for x in bev])} than the petrol "
           f"car across states and years, so the credit is "
           f"{min(rb):.1f}× to {max(rb):.1f}× its life-cycle benefit." if rb else
           "- **BEV super credit.** The BEV shows no life-cycle benefit in these cases."),
          (f"- **Strong hybrid.** Credited {c['strong-hybrid']['credited']:.2f} petrol cars (super credit 2) while "
           f"its life cycle is {_span([x['lc_reduction'] for x in hev])} than the petrol car: the CS-A hybrid is a "
           "larger, heavier car than the petrol Dzire, so this compares models, not powertrains alone."),
          (f"- **CNG.** Credited {c['CNG']['credited']:.2f} petrol cars (no super credit, 5 % CNF) while its life "
           f"cycle is {_span([x['lc_reduction'] for x in cng])} than the petrol car (methane slip, no CBG yet)."),
          (f"- **E20 neutrality factor.** The 8 % CNF compares with a model well-to-wheel reduction of "
           f"{on['reduction']:.1%} (land-use change on) to {off['reduction']:.1%} (off)."),
          "- The ratios depend on the state grid; CAFE credits are the same everywhere.", ""]
    return "\n".join(L)


def main() -> int:
    OUT.write_text(render(run()))
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
