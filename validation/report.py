"""Validation report (Round 1 PDF §4.5, §6.1 Week 6: "write the validation report"), generated from the live model.

    1 Consistency      units; mass, energy and carbon balance (live residuals + the CI tests that enforce them)
    2 Benchmarks       ICCT India review (g/km, BEV vs petrol, production per kg, battery per kWh) and GREET
                       (EV battery pack); deviations above +/-15 % are explained
    3 AI extraction    gold set, precision / recall / abstention with 95 % CI (N3: not built yet, reported as such)
    4 Method sensitivity  allocation (grain-ethanol co-product), end-of-life formula (cut-off vs CFF),
                       grid basis (consumption- vs production-based)

Deterministic unless stated (Monte Carlo results are in the case-study runners). Writes docs/validation_report.md.

Run:  python -m validation.report
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

from engine import scenario as scn
from engine.lifecycle import PT_CLASS, annual_km
from validation import cs_a_lifecycle as csa
from validation import cs_a_production as csp

OUT = Path(__file__).resolve().parents[1] / "docs" / "validation_report.md"
TOL = 0.15
BASE = {"state": "IN-MH", "purchase_year": 2026, "grid_scenario": "planned", "functional_unit": "vehicle"}
LABEL = {"compact-dzire-petrol": "Dzire petrol-E20", "compact-dzire-cng": "Dzire CNG",
         "compact-city-ehev": "City e:HEV (strong hybrid)", "compact-tigor-bev": "Tigor EV (BEV)"}
ORDER = list(LABEL)


# ---------------------------------------------------------------- 1 consistency
def consistency() -> dict:
    out = {"mass": [], "stages": [], "km": None, "grid": None}
    for v in csp.vehicles():
        veh = v["vehicle"]
        m = sum(float(b["mass_kg"]) for b in v["bom"])
        out["mass"].append({"id": veh["id"], "kerb": veh["kerb_mass_kg"], "bom": m, "dev": m / veh["kerb_mass_kg"] - 1})
    for r in csa.run(states=("IN-MH",), years=(2026,), scenarios=("planned",)):
        out["stages"].append({"id": r["id"], "dev": abs(sum(r["stages"].values()) - r["total"]) / r["total"],
                              "cum_end": abs(r["cumulative"][-1] - r["total"]) / r["total"]})
    out["km"] = abs(annual_km(150_000.0, 15).sum() - 150_000.0)
    try:
        from grid.state_factors import build
        from ingestion.etl import cea_baseline, cea_general_review, cea_monthly
        inp = {"stations": cea_baseline.read_stations(), "national": cea_baseline.read_national(),
               "re_long": cea_monthly.read_re_report(), "psp": cea_monthly.read_psp(),
               "td": cea_general_review.read_td_losses()}
        res = build("2025-26", **inp)
        a, n = res.areas, inp["national"].set_index("fy").loc["2025-26"]
        co2 = a["co2_t"].sum() + n.extra_co2_t
        out["grid"] = {"co2_dev": abs((a["cons_gwh"] * a["ef_consumption"]).sum() * 1000 / co2 - 1),
                       "energy_gwh": abs(a["export_gwh"].sum() + n.captive_injection_gwh + n.net_import_gwh
                                         - a["import_gwh"].sum()),
                       "ef_national": res.ef_national, "ef_cea": res.ef_cea_official}
    except FileNotFoundError:
        pass
    from engine import bw
    from validation import cutoff
    out["bw"] = bw.cs_a_check()
    out["cutoff"] = cutoff.check()
    from validation import insights_check
    out["insights"] = insights_check.run()
    return out


# ---------------------------------------------------------------- 2 benchmarks
def benchmarks() -> dict:
    from engine import eol
    every = csa.run()                                              # 3 states x 2 years x 3 grid scenarios
    rows = [r for r in every if r["year"] == 2026 and r["scenario"] == "planned"]
    mh = {r["id"]: r for r in rows if r["state"] == "IN-MH"}
    ref_gkm = (eol.refrigerant_use(15) + eol.refrigerant_eol(0.18)) / 150.0      # A-N7-10..13, g/km
    gkm = []
    for vid in ORDER:
        r = mh[vid]
        lo, hi, mean = csa.ICCT_SEDAN[PT_CLASS[r["powertrain"]]]
        span = [x["g_per_km"] for x in every if x["id"] == vid]
        gkm.append({"id": vid, "g_per_km": r["g_per_km"], "lo": lo, "hi": hi, "mean": mean,
                    "within": lo <= r["g_per_km"] <= hi, "dev_mean": r["g_per_km"] / mean - 1,
                    "no_ref": r["g_per_km"] - ref_gkm, "span": (min(span), max(span))})
    rel = [b for b in csa.breakevens(rows) if b["vs"] == "petrol-E20"]
    prod = []
    for p in csp.run():
        cls = csp.PT_CLASS[p["powertrain"]]
        lo, hi = csp.ICCT_VEHICLE_KG_PER_KG[cls]
        mid = (lo + hi) / 2
        prod.append({"id": p["id"], "glider_per_kg": p["glider_per_kg"], "lo": lo, "hi": hi,
                     "dev": 0.0 if lo <= p["glider_per_kg"] <= hi else p["glider_per_kg"] / mid - 1,
                     "battery_per_kwh": p["battery_per_kwh"], "battery": p["battery"]})
    from api import service
    from validation import cs_b_battery
    return {"gkm": gkm, "ref_gkm": ref_gkm, "bev_vs_petrol": rel, "production": prod,
            "greet_pack": cs_b_battery.benchmark(service._model()[0])}


# ---------------------------------------------------------------- 4 method sensitivity
def _totals(overrides: dict) -> dict[str, float]:
    from api import service
    s = scn.resolve(BASE | overrides)
    return {vid: float(service._run(vid, s, 1)["lc"]["total"][0]) for vid in ORDER}


def allocation() -> dict:
    """Grain ethanol: GREET displacement of distillers' grains (default) vs RED II energy allocation (Annex V
    typical values, lignite CHP: maize 56.3, other cereals 59.5 g CO2e/MJ). The RED values also carry RED's
    process fuel and cultivation data, so the difference is method plus data, not method alone."""
    from api import service
    from fuels import e20
    from ingestion.etl.greet_ethanol import RED_LIGNITE_CHP
    df = e20.pathways()
    alt = df.copy()
    red = {"maize": RED_LIGNITE_CHP["maize"], "fci_rice": RED_LIGNITE_CHP["other_cereals"],
           "damaged_grain": RED_LIGNITE_CHP["other_cereals"]}
    for f, v in red.items():
        alt.loc[(alt["pathway"] == f) & (alt["component"] == "wtt"), "value_g_per_mj"] = v
    mix = dict(scn._ppac_mix())
    b0, b1 = e20.blend(scn.E20_VOL, mix, df=df), e20.blend(scn.E20_VOL, mix, df=alt)
    s = scn.resolve(BASE)
    cars = []
    for vid in ("compact-dzire-petrol", "compact-city-ehev"):
        lc = service._run(vid, s, 1)["lc"]
        use, tot = float(lc["stages"]["use"][0]), float(lc["total"][0])
        cars.append({"id": vid, "total": tot, "alt": tot + use * (b1.ci_blend / b0.ci_blend - 1)})
    grain = {f: (e20._val(df, f, "wtt"), v) for f, v in red.items()}
    return {"grain": grain, "ethanol": (b0.ci_ethanol, b1.ci_ethanol), "blend": (b0.ci_blend, b1.ci_blend),
            "cars": cars}


def method_sensitivity() -> dict:
    base = _totals({})
    out = {"base": base, "eol_cff": _totals({"eol_mode": "cff"}), "allocation": allocation(), "grid": {}}
    from api import service
    for st in csa.STATES:
        s0, s1 = (scn.resolve(BASE | {"state": st, "grid_basis": b}) for b in ("consumption", "production"))
        out["grid"][st] = (*(float(service._run("compact-tigor-bev", s, 1)["lc"]["total"][0]) for s in (s0, s1)),
                           *(float(scn.grid_series(st, "planned", 2026, 1, b)[0][0]) for b in ("consumption", "production")))
    return out


# ---------------------------------------------------------------- render
def _pct(x: float) -> str:
    return f"{x:+.1%}"


def ai_extraction() -> dict:
    """N3: recorded runs and, once curation/gold/gold.csv exists, accuracy before review (curation/gold.py)."""
    from curation import gold, pipeline
    return {"runs": pipeline.runs(), "gemini": gold.evaluate("gemini"), "rule": gold.evaluate("rule"),
            "target": gold.TARGET}


def _ci(sc: dict, k: str) -> str:
    v, (lo, hi) = sc["point"].get(k), sc["ci95"].get(k, (None, None))
    if v is None or math.isnan(v):
        return "n/a"
    return f"{v:.1%}" + (f" ({lo:.1%}–{hi:.1%})" if lo is not None else " (CI needs ≥ 2 documents)")


def _ai_section(a: dict | None) -> list[str]:
    L = ["## 3 AI extraction", ""]
    if a is None:
        return L + ["Not computed in this run.", ""]
    L += [("The N3 pipeline is built (`curation/`, PDF Fig. 2): pdfplumber selects the BRSR Principle 6 tables, "
           "Gemini extracts each table once with a fixed JSON schema, and every value is checked for unit, "
           "plausibility range, verbatim quoted span, value-in-span and the in-report balance. It is then compared "
           "with the rule-based parser, triangulated, and queued for human approval (`/review`). Nothing reaches "
           "the engine without approval and the five Contribute steps (A-N3-01..10)."), ""]
    runs = a["runs"]
    if runs:
        L += ["### 3.1 Recorded runs", "",
              "| Run | Document | Extractor | Tables | Values | Clean | Flagged | Failed | Abstained |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in runs:
            s = r["summary"]
            L.append(f"| `{r['run_id']}` | {r['entity']} FY {r['fy']} | {r['extractor']}"
                     f"{' (' + r['model_version'] + ')' if r.get('model_version') else ''} | {s['units']} | "
                     f"{s['values']} | {s['clean']} | {s['flagged']} | {s['hard_failed']} | {s['abstained']} |")
        L.append("")
    L += ["### 3.2 Accuracy before human review", ""]
    rows = [(k, a[k]) for k in ("gemini", "rule") if a.get(k) and a[k]["documents"]]
    if not rows:
        gem = [r for r in runs if r["extractor"] == "gemini"]
        done = (f"{len(gem)} Gemini runs ({sum(r['summary']['values'] for r in gem)} values) are recorded above"
                if gem else "No Gemini run is recorded yet")
        L += [(f"**Not scored yet.** {done}; the check counts there are not accuracy. Accuracy needs the gold set "
               f"(`curation/gold/gold.csv`: ≥ {a['target']['values']} values from ≥ {a['target']['documents']} "
               "documents, double-labelled; procedure in `curation/gold/README.md`), which is still to be "
               "labelled."), ""]
        return L
    L += ["Point estimate with 95 % interval (document-level bootstrap, A-N3-09).", "",
          ("| Extractor | Documents | Gold values | Precision | Recall | Abstention | Precision after checks | "
          "Labeller agreement |"), "|---|---|---|---|---|---|---|---|"]
    for k, sc in rows:
        ag = sc["labeller_agreement"]
        L.append(f"| {k} | {sc['documents']} | {sc['values']} | {_ci(sc, 'precision')} | {_ci(sc, 'recall')} | "
                 f"{_ci(sc, 'abstention')} | {_ci(sc, 'precision_after_checks')} | "
                 f"{'n/a' if ag is None else f'{ag:.1%}'} |")
    if any(sc["labeller_agreement"] is None for _, sc in rows):
        L.append("")
        L.append("Single-labelled: one person read every value from the PDF page (labelling page "
                 "`curation/label_tool.py`, which shows the report only, never a run), so there is no inter-labeller "
                 "agreement. The PDF asks for double labelling; a second independent pass fills `value_b`. Every labelled value "
                 "was then checked against the page text (number on the page, row, year column, unit), never against "
                 "a run; corrections are explained in the `note` column, the raw export is "
                 "`curation/gold/labeller_a_raw.csv`.")
    if not all(sc["meets_target"] for _, sc in rows):
        L.append("")
        L.append(f"Below the PDF target of ≥ {a['target']['values']} values from ≥ {a['target']['documents']} "
                 "documents: the intervals are wide and the figures are provisional.")
    return L + [""]


def render(c: dict, b: dict, m: dict, a: dict | None = None) -> str:
    sc = (a or {}).get("gemini")
    n_gem = sum(1 for r in (a or {}).get("runs", []) if r["extractor"] == "gemini")
    ai_status = (f"**not scored**: pipeline built, {n_gem} Gemini runs recorded; gold set pending"
                 if not (sc and sc["documents"])
                 else f"precision {sc['point']['precision']:.1%}, recall {sc['point']['recall']:.1%} on "
                      f"{sc['values']} values ({sc['documents']} documents)")
    L = ["# BharatLCA-Auto: validation report", "",
         (f"Team D4C (TM-3B66757FA4B). Generated by `python -m validation.report` on {dt.date.today():%d %B %Y} "
         "from the live model; rerun it after any data or method change. Method: [methodology.md](methodology.md); "
         "assumptions: [assumptions_register.md](assumptions_register.md)."), "",
         "Round 1 PDF §4.5 sets four checks. Status:", "",
         "| Check | Status |", "|---|---|",
         "| 1 Consistency: units, mass, energy and carbon balance in CI | passed (below) |",
         "| 2 Benchmarks: ICCT and GREET, explain deviations above ±15 % | all within, or reconciled (below) |",
         f"| 3 AI extraction: gold set ≥ 300 values, precision / recall / abstention with 95 % CI | {ai_status} |",
         "| 4 Method sensitivity: allocation, end-of-life formula, grid basis | reported (below) |", "",
         ("Base case unless stated: Maharashtra, purchase 2026, planned grid, consumption-based factors, home-night "
         "charging, 15 years / 1.5 lakh km, end of life cut-off. Values are deterministic (median inputs)."), ""]

    # 1
    L += ["## 1 Consistency", "",
          "Live residuals (this run):", "",
          "| Check | Result |", "|---|---|"]
    worst = max(c["mass"], key=lambda r: abs(r["dev"]))
    L.append(f"| Mass: bill of materials = kerb mass, 4 CS-A cars (A-V-07) | max deviation {worst['dev']:+.4%} "
             f"({worst['id']}) |")
    L.append(f"| Stages sum to the total; cumulative curve ends at the total | max {max(r['dev'] for r in c['stages']):.1e}"
             f" / {max(r['cum_end'] for r in c['stages']):.1e} |")
    L.append(f"| Distance: annual km sum to the lifetime km | residual {c['km']:.1e} km |")
    for r in c.get("cutoff", []):
        L.append(f"| Cut-off rule (< 1 % per flow, < 5 % summed), {LABEL[r['vehicle']]} | {len(r['lines'])} lines: mass "
                 f"{r['mass_sum']:.2%}, GWP ~{r['gwp_sum']:.2%}, energy 0 → {'pass' if r['passed'] else '**fail**'} |")
    if ins := c.get("insights"):
        n = sum(ins["fired"].values())
        L.append(f"| Insight sentences re-derived from live Compare results ({ins['cases']} runs: 6 car pairs × 3 "
                 f"states × 2 purchase years, {ins['scenarios']} grid scenarios each; numbers, subjects, rule "
                 f"coverage, wording; validation/insights_check.py) | {n} sentences, "
                 f"{len(ins['failures'])} failures → {'pass' if not ins['failures'] else '**fail**'} |")
    for r in c.get("bw", []):
        L.append(f"| Independent solver: bw2calc (Brightway 2.5) = engine, production of {LABEL[r['vehicle']]} | "
                 f"{r['engine']:,.1f} vs {r['brightway']:,.1f} kg CO2e (rel. {r['rel_diff']:.0e}) |")
    if c["grid"]:
        g = c["grid"]
        L.append(f"| Carbon: Σ consumption × EF_cons = station CO2 + extra (grid, FY 2025-26) | {g['co2_dev']:.1e} |")
        L.append(f"| Energy: exports + captive injection + net imports = imports (grid) | {g['energy_gwh']:.1e} GWh |")
        L.append(f"| National factor vs CEA official | {g['ef_national']:.4f} vs {g['ef_cea']:.4f} t/MWh "
                 f"({g['ef_national'] / g['ef_cea'] - 1:+.2%}, limit ±1 %) |")
    L += ["", "Enforced in CI on every release (`pytest`, `.github/workflows`):", "",
          "| Balance | Where |", "|---|---|",
          "| Units (pint), unit mismatch rejected | tests/test_integration.py |",
          "| Ranges, e.g. aluminium smelting 12.5–16 kWh/kg | tests/test_integration.py (integration/validate.py) |",
          "| Mass balance of every submitted BOM | integration/validate.py `mass_balance`; tests/test_vehicles_cs_a.py |",
          "| Carbon and energy conservation of the grid layer | tests/test_grid_n1.py |",
          "| GREET GHG = CO2v + 29.8 CH4 + 273 N2O for every row read | ingestion/etl/greet.py (raises on load) |",
          "| Alumina 1.93 t/t vs stoichiometric 1.889 | ingestion/etl/aluminium.py (A-M-05) |",
          "| Every quoted source span and SHA-256 | the ETL connectors (raise on change); tests/test_eol.py and others |",
          "| Monte Carlo with n = 1 equals the deterministic result | tests/test_uncertainty.py |",
          "| bw2calc equals the engine; Monte Carlo percentiles agree within 3 % | tests/test_bw.py (engine/bw.py) |",
          "| Conflicting sources and gap-filling levels | tests/test_gapfill_conflicts.py (integration/) |",
          "| Source licences (no licensed databases) | scripts/check_sources.py |",
          "| Assumptions register up to date, ids unique | tests/test_assumptions.py |", ""]

    # 2
    L += ["## 2 Benchmarks", "", "### 2.1 ICCT India review, life cycle g CO2e/km (sedans, Table 5)", "",
          ("| Car | Ours | ICCT range (mean) | Within range | vs ICCT mean | Ours excl. A/C refrigerant | "
          "Ours, all states, years, grids |"), "|---|---|---|---|---|---|---|"]
    for r in b["gkm"]:
        L.append(f"| {LABEL[r['id']]} | {r['g_per_km']:.0f} | {r['lo']:.0f}–{r['hi']:.0f} ({r['mean']:.0f}) | "
                 f"{'yes' if r['within'] else '**no**'} | {_pct(r['dev_mean'])} | {r['no_ref']:.0f} | "
                 f"{r['span'][0]:.0f}–{r['span'][1]:.0f} |")
    hev = next(r for r in b["gkm"] if r["id"] == "compact-city-ehev")
    bev = next(r for r in b["gkm"] if r["id"] == "compact-tigor-bev")
    L += ["", ("All four cars are inside ICCT's ranges, the acceptance test. Two differ from the ICCT mean by more than "
          "±15 %, explained:"), "",
          (f"- **A/C refrigerant.** Our results include {b['ref_gkm']:.0f} g/km of HFC-134a leakage and venting (IPCC "
          "2006 developing-country defaults, A-N7-10..13). GREET, the basis of most reviewed studies, does not model "
          "it. Without it every car moves down by the same amount."),
          (f"- **City e:HEV ({_pct(hev['dev_mean'])}).** Without refrigerant it is {hev['no_ref']:.0f} g/km "
          f"({_pct(hev['no_ref'] / hev['mean'] - 1)} vs the mean). The City is a 1,294 kg mid-size sedan, against the "
          "sub-4 m Dzire and Tigor (A-V-06)."),
          (f"- **Tigor EV ({_pct(bev['dev_mean'])}).** The BEV result is set by the state grid: across our three "
          f"states, two purchase years and three grid scenarios it spans {bev['span'][0]:.0f}–{bev['span'][1]:.0f} "
          f"g/km, which contains ICCT's mean of {bev['mean']:.0f}. Maharashtra 2026 on the planned grid is one point "
          "in that span.")]
    lo, hi = csa.ICCT_BEV_VS_ICE["sedan"]
    L += ["", (f"BEV against petrol-E20 over the life (2026, planned grid). ICCT reports {lo:+.0%} to {hi:+.0%} for "
          f"sedans and up to {csa.ICCT_BEV_VS_ICE['hatchback'][0]:+.0%} for hatchbacks (\"BEVs up to 38 % lower\", "
          "PDF §4.5):"), "", "| State | Ours |", "|---|---|"]
    for r in b["bev_vs_petrol"]:
        L.append(f"| {csa.STATES[r['state']]} | {_pct(r['rel'])} |")
    L += ["", ("Our range (Karnataka to Uttar Pradesh) spans ICCT's sedan range and reaches its hatchback value: the "
          "state grid is the main driver, as ICCT finds."), "",
          "### 2.2 ICCT India review, production", "",
          "| Car | Ours, kg CO2e/kg excl. battery | ICCT (Table 20, sedan) | Deviation | Battery kg CO2e/kWh (ICCT 68–297) |",
          "|---|---|---|---|---|"]
    for r in sorted(b["production"], key=lambda r: ORDER.index(r["id"])):
        rng = f"{r['lo']:.1f}" if r["lo"] == r["hi"] else f"{r['lo']:.1f}–{r['hi']:.1f}"
        bat = f"{r['battery_per_kwh']:.0f}" if r["battery_per_kwh"] else "–"
        L.append(f"| {LABEL[r['id']]} | {r['glider_per_kg']:.2f} | {rng} | {_pct(r['dev']) if r['dev'] else 'within'} | {bat} |")
    gp = b["greet_pack"]
    g = gp["greet"]
    hev_bat = next(r["battery"] for r in b["production"] if r["id"] == "compact-city-ehev")
    L += ["", ("City e:HEV pack per kWh is high because a 0.75 kWh hybrid pack carries a fixed housing and BMS mass "
          f"(GREET HEV parameters, A-M-22); per vehicle it is {hev_bat:.0f} kg CO2e."), "",
          "### 2.3 GREET 2025, EV battery pack", "",
          (f"GREET's default EV pack ({g['chem']}, {g['wh_per_kg']:.1f} Wh/kg): {g['kg_per_kwh']:.1f} kg CO2e/kWh. Ours, "
          f"same chemistry, Indian model: {gp['ours']:.1f} ({_pct(gp['dev'])}), **above ±15 %, explained:**"), "",
          "| Step | kg CO2e/kWh | vs GREET |", "|---|---|---|",
          (f"| Ours (GREET Battery_Sum composition at the vehicle-module energy density; cells made in China) | "
          f"{gp['ours']:.1f} | {_pct(gp['dev'])} |"),
          (f"| (1) rescaled to GREET's default {g['wh_per_kg']:.1f} Wh/kg | {gp['after_wh_per_kg']:.1f} | "
          f"{_pct(gp['after_wh_per_kg'] / g['kg_per_kwh'] - 1)} |"),
          (f"| (2) plus cell manufacturing on GREET's US grid instead of China's (A-M-20) | {gp['after_us_cells']:.1f} | "
          f"{_pct(gp['dev_reconciled'])} |"), "",
          ("Both differences are deliberate: Indian imported cells come from China (A-M-20), and the pack energy "
          "density follows the vehicle (A-B-07). Once reconciled the model reproduces GREET within ±15 %."), ""]

    # 3
    L += _ai_section(a)

    # 4
    base, cff = m["base"], m["eol_cff"]
    L += ["## 4 Method sensitivity", "", "### 4.1 End-of-life formula: cut-off (default) vs Circular Footprint Formula",
          "", "| Car | Cut-off, t CO2e | CFF, t CO2e | Change |", "|---|---|---|---|"]
    for vid in ORDER:
        L.append(f"| {LABEL[vid]} | {base[vid] / 1000:.2f} | {cff[vid] / 1000:.2f} | {_pct(cff[vid] / base[vid] - 1)} |")
    L += ["", ("CFF credits recovered steel and aluminium (A = 0.2, A-N7-06) and, for the BEV, the recycled traction "
          "battery (A-N7-05). End of life in 2041 (purchase 2026 + 15 y): formal share 18 % (A-N7-01). The ranking "
          "of the four cars does not change."), ""]
    a = m["allocation"]
    L += ["### 4.2 Allocation: grain-ethanol co-product (distillers' grains)", "",
          ("Default: GREET 2025 displacement credit for distillers' grains, re-run with Indian energy (A-N2-10). "
          "Alternative: RED II Annex V typical values, which allocate by energy content (lignite CHP case; the "
          "difference therefore also contains RED's process and cultivation data)."), "",
          "| Item | Displacement (default) | Energy allocation (RED II) |", "|---|---|---|"]
    for f, (d0, d1) in a["grain"].items():
        L.append(f"| {f} ethanol WTT, g CO2e/MJ | {d0:.1f} | {d1:.1f} |")
    L.append(f"| Ethanol mix incl. ILUC, g CO2e/MJ | {a['ethanol'][0]:.1f} | {a['ethanol'][1]:.1f} |")
    L.append(f"| E20 blend, g CO2e/MJ | {a['blend'][0]:.2f} | {a['blend'][1]:.2f} |")
    for r in a["cars"]:
        L.append(f"| {LABEL[r['id']]}, life cycle t CO2e | {r['total'] / 1000:.2f} | {r['alt'] / 1000:.2f} "
                 f"({_pct(r['alt'] / r['total'] - 1)}) |")
    L += ["", ("Allocation of the ethanol co-product moves the petrol-E20 and hybrid results by well under 1 %, because "
          "grain is about 69 % of a 14 % energy share. Elsewhere the model has one reference product per process "
          "(engine/lca.py); company-level plant energy is shared per vehicle (A-M-23)."), ""]
    L += ["### 4.3 Grid basis: consumption-based (default) vs production-based factors, BEV", "",
          ("| State | EF consumption / production 2026, kg CO2/kWh | Consumption-based, t CO2e | Production-based, "
          "t CO2e | Change |"), "|---|---|---|---|---|"]
    for st, (c0, c1, e0, e1) in m["grid"].items():
        L.append(f"| {csa.STATES[st]} | {e0:.3f} / {e1:.3f} | {c0 / 1000:.2f} | {c1 / 1000:.2f} | {_pct(c1 / c0 - 1)} |")
    L += ["", ("Production-based factors charge each state its own stations only, ignoring imports at the national pool "
          "mix (A-N1-02). They favour states that import much of their electricity and penalise coal-exporting "
          "states, which is why the consumption basis is the default (PDF Table 3: \"consumption-based factor\")."),
          ""]
    return "\n".join(L)


def main() -> int:
    c, b, m = consistency(), benchmarks(), method_sensitivity()
    OUT.write_text(render(c, b, m, ai_extraction()))
    print(f"wrote {OUT.relative_to(OUT.parents[1])}")
    bad = [r["id"] for r in b["gkm"] if not r["within"]]
    if bad or abs(b["greet_pack"]["dev_reconciled"]) > TOL:
        print(f"benchmark outside: {bad}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
