"""Cut-off rule check (Round 1 PDF §4.1: "Cut-off: flows below 1 % of mass, energy and GWP, summing to under 5 %").

What the model leaves out by design:
  * BOM lines with material 'other' (GREET's unspecified remainder, A-M-18; pack silicon and insulation, A-B-07);
  * no energy flow is cut off: every electricity, fuel and heat input in the inventories is modelled.

For each CS-A vehicle the check reports every excluded line's share of vehicle mass and an estimate of its share of
production GWP, and passes when each line is below 1 % and their sum below 5 % on both measures.

Assumptions register:
  A-V-13  The GWP of an excluded line is estimated at its component's average production intensity (kg CO2e per kg
          of the modelled lines of the same component); a component with no modelled line uses the vehicle average.
"""
from __future__ import annotations

from engine.from_templates import system_from_templates
from engine.vehicle import CUT_OFF, demand_by_component, producers
from validation import cs_a_production as csp

LINE_MAX, SUM_MAX = 0.01, 0.05


def check() -> list[dict]:
    sysm = system_from_templates(csp.templates())
    prod = producers(sysm)
    out = []
    for v in csp.vehicles():
        veh, bom = v["vehicle"], v["bom"]
        asm, _ = csp.assembly_process(veh["id"], sysm.p_index)
        parts = demand_by_component(veh, bom, prod, asm)
        gwp = {c: (sysm.solve(d).score("gwp100") if d else 0.0) for c, d in parts.items()}
        total_gwp = sum(gwp.values())
        mass_tot = sum(ln["mass_kg"] for ln in bom)
        kept = {}
        for ln in bom:
            if ln["material_flow_id"] not in CUT_OFF:
                kept[ln.get("component")] = kept.get(ln.get("component"), 0.0) + ln["mass_kg"]
        avg = total_gwp / sum(kept.values())
        lines = []
        for ln in bom:
            if ln["material_flow_id"] in CUT_OFF:
                c = ln.get("component")
                inten = gwp.get(c, 0.0) / kept[c] if kept.get(c) else avg
                lines.append({"component": c, "mass_share": ln["mass_kg"] / mass_tot,
                              "gwp_share": ln["mass_kg"] * inten / total_gwp})
        m_sum, g_sum = sum(x["mass_share"] for x in lines), sum(x["gwp_share"] for x in lines)
        ok = all(x["mass_share"] < LINE_MAX and x["gwp_share"] < LINE_MAX for x in lines) \
            and m_sum < SUM_MAX and g_sum < SUM_MAX
        out.append({"vehicle": veh["id"], "lines": lines, "mass_sum": m_sum, "gwp_sum": g_sum,
                    "energy_sum": 0.0, "passed": ok})
    return out


def main() -> int:
    rows = check()
    for r in rows:
        print(f"{r['vehicle']:<24} {len(r['lines'])} lines cut off: mass {r['mass_sum']:.3%}, GWP ~{r['gwp_sum']:.3%}, "
              f"energy 0 -> {'pass' if r['passed'] else 'FAIL'}")
    return 0 if all(r["passed"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
