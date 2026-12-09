"""Insight generator (Round 1 PDF §3): plain-language sentences from rule templates, no LLM, so every sentence is
traceable. Each insight carries the rule id and the exact numbers it was filled from (contract schema `Insight`).

    PDF example: "In this state, a BEV bought in 2026 has lower life-cycle emissions than a CNG car after about
    X km, with Y% probability."

Input: a CompareResult (api/service.compare) and the request's alternatives. Rules run in the order below; a rule
emits nothing when its condition does not hold.

  IN-RANK-01  Lowest and highest median g CO2e/km in the primary grid scenario.
  IN-PAIR-01  Pairwise, primary scenario: the alternative more likely to be lower is the subject; with a break-even
              inside the lifetime -> "after about X km", otherwise "over a L km life"; probability in words + number.
  IN-GRID-01  The verdict depends on the grid scenario (the likelihood class of a pair differs across scenarios).
  IN-HOT-01   Largest life-cycle stage of each alternative, with its share.
  IN-DQ-01    More than half of an alternative's result comes from international proxies.
  IN-SYN-01   An alternative's result includes synthetic values.

Assumptions register:
  A-I-01  Probability words follow the IPCC AR5/AR6 calibrated likelihood scale (Mastrandrea et al. 2010): virtually
          certain >= 99 %, very likely >= 90 %, likely >= 66 %, about as likely as not 33-66 %, unlikely < 33 %,
          very unlikely < 10 %, exceptionally unlikely < 1 %. ">= 90 %" is also the PDF's policy-readout threshold.
          With 1 000 runs the text never says 0 % or 100 %: >= 99.5 % reads "more than 99 %", < 0.5 % "less than 1 %".
          The word is taken from the probability as shown (whole percent), so "66 %" always reads "likely".
  A-I-02  Primary grid scenario = 'planned' when requested, else the first requested; the other scenarios enter
          only through IN-GRID-01.
  A-I-03  "About X km" rounds the median break-even to 5 000 km (1 000 km below 20 000 km); inputs keep the exact
          median and 90 % interval. Probability in the text is rounded to whole percent.
  A-I-04  The subject of IN-PAIR-01 is the alternative with P(lower) >= 50 %; the break-even is reported only for the
          subject A of the contract pair (A, B), because the engine computes break-even for A crossing below B.
"""
from __future__ import annotations

from integration.geo import STATES

STAGE_WORDS = {"supply_chain_io": "the truncated supply chain (services and capital goods)", "materials": "materials", "components_battery": "the traction battery", "assembly": "vehicle assembly",
               "distribution": "logistics", "use_energy": "fuel or electricity in use", "maintenance": "maintenance", "end_of_life": "end of life"}


def _stage(stage: str, powertrain: str | None) -> str:
    if stage == "use_energy" and powertrain:
        return "electricity used in driving" if powertrain == "BEV" else "fuel used in driving"
    return STAGE_WORDS.get(stage, stage)


def likelihood(p: float) -> str:
    """A-I-01, applied to the probability as shown (whole percent), so the word never contradicts the number
    (0.656 shows as 66 % and reads 'likely')."""
    p = round(p, 2) if 0.005 <= p < 0.995 else p
    return ("virtually certain" if p >= 0.99 else "very likely" if p >= 0.90 else "likely" if p >= 0.66
            else "about as likely as not" if p >= 0.33 else "unlikely" if p >= 0.10
            else "very unlikely" if p >= 0.01 else "exceptionally unlikely")


def pct(p: float) -> str:
    """Whole percent; a finite Monte Carlo sample never shows 0 % or 100 % (A-I-03)."""
    return "more than 99%" if p >= 0.995 else "less than 1%" if p < 0.005 else f"{p:.0%}"


def _klass(p: float) -> int:
    p = round(p, 2) if 0.005 <= p < 0.995 else p
    return sum(p >= t for t in (0.01, 0.10, 0.33, 0.66, 0.90, 0.99))


def article(word: str) -> str:
    """'an' before a vowel letter (an EV, an e-3W, an Ampere), else 'a' (a Honda, a BEV, a Tata)."""
    return "an" if word[:1].lower() in "aeiou" else "a"


def about_km(km: float) -> int:
    """A-I-03."""
    step = 1000 if km < 20_000 else 5000
    return int(round(km / step) * step)


def inr(n: float) -> str:
    """Indian digit grouping: 150000 -> 1,50,000."""
    s = f"{round(n)}"
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + parts) + "," + tail


def _primary(scenarios: list[str]) -> str:
    return "planned" if "planned" in scenarios else scenarios[0]


def generate(result: dict, alternatives: list[dict], powertrains: dict[str, str] | None = None) -> list[dict]:
    """`powertrains`: {label: powertrain}, used only for wording ('electricity' vs 'fuel')."""
    pts = powertrains or {}
    scen = list(dict.fromkeys(r["grid_scenario"] for r in result["results"]))
    gs = _primary(scen)
    res = {r["label"]: r["result"] for r in result["results"] if r["grid_scenario"] == gs}
    out: list[dict] = []

    def where(label: str) -> tuple[str, int, str]:
        s = res[label]["scenario"]
        return STATES.get(s["state"], s["state"]), int(s["purchase_year"]), s["state"]

    # IN-RANK-01
    gpk = {lab: r["total"]["median"] * 1000 for lab, r in res.items()}
    lo, hi = min(gpk, key=gpk.get), max(gpk, key=gpk.get)
    out.append({"rule_id": "IN-RANK-01", "text":
                f"Under the {gs} grid scenario, the {lo} has the lowest median life-cycle emissions "
                f"({gpk[lo]:.0f} g CO2e/km) and the {hi} the highest ({gpk[hi]:.0f} g CO2e/km).",
                "inputs": {"grid_scenario": gs, "g_per_km_median": gpk,
                           "g_per_km_p5": {k: r["total"]["p5"] * 1000 for k, r in res.items()},
                           "g_per_km_p95": {k: r["total"]["p95"] * 1000 for k, r in res.items()}}})

    # IN-PAIR-01
    for pw in (p for p in result["pairwise"] if p["grid_scenario"] == gs):
        a, b, p = pw["a"], pw["b"], pw["p_a_lower"]
        subj, other, ps = (a, b, p) if p >= 0.5 else (b, a, 1 - p)
        state, year, code = where(subj)
        life = res[subj]["scenario"]["lifetime_km"]
        same_place = where(other)[2] == code
        place = f"In {state}, {article(subj)}" if same_place else article(subj).capitalize()
        inputs = {"a": a, "b": b, "grid_scenario": gs, "p_a_lower": p, "state": code, "purchase_year": year,
                  "lifetime_km": life}
        be = pw.get("breakeven_km") if subj == a else None
        if be and be["median"] > 0:
            inputs |= {"breakeven_km_median": be["median"], "breakeven_km_p5": be["p5"], "breakeven_km_p95": be["p95"],
                       "breakeven_runs": be["n"], "p_breakeven_within_lifetime": pw.get("p_breakeven_within_lifetime")}
            text = (f"{place} {subj} bought in {year} has lower life-cycle emissions than {article(other)} {other} after about "
                    f"{inr(about_km(be['median']))} km, with {pct(ps)} probability ({likelihood(ps)}).")
        else:
            text = (f"{place} {subj} bought in {year} has lower life-cycle emissions than {article(other)} {other} over a "
                    f"{inr(life)} km life with {pct(ps)} probability ({likelihood(ps)}).")
        out.append({"rule_id": "IN-PAIR-01", "text": text, "inputs": inputs})

    # IN-GRID-01
    if len(scen) > 1:
        for pw0 in (p for p in result["pairwise"] if p["grid_scenario"] == gs):
            per = {p["grid_scenario"]: p["p_a_lower"] for p in result["pairwise"]
                   if (p["a"], p["b"]) == (pw0["a"], pw0["b"])}
            if len({_klass(v) for v in per.values()}) > 1:
                parts = ", ".join(f"{pct(v)} ({k} grid)" for k, v in per.items())
                out.append({"rule_id": "IN-GRID-01", "text":
                            f"Whether the {pw0['a']} beats the {pw0['b']} depends on how fast the grid decarbonises: "
                            f"the probability is {parts}.",
                            "inputs": {"a": pw0["a"], "b": pw0["b"], "p_a_lower_by_grid_scenario": per}})

    # IN-HOT-01, IN-DQ-01, IN-SYN-01
    for lab, r in res.items():
        tot = r["total"]["mean"] if r["total"].get("mean") else r["total"]["median"]
        st = {s["stage"]: (s["value"].get("mean") or s["value"]["median"]) for s in r["stages"]}
        top = max(st, key=lambda k: st[k])
        out.append({"rule_id": "IN-HOT-01", "text":
                    f"For the {lab}, {_stage(top, pts.get(lab))} is the largest source of life-cycle emissions "
                    f"({st[top] / tot:.0%}).",
                    "inputs": {"label": lab, "grid_scenario": gs, "stage": top, "stage_mean": st[top], "total_mean": tot,
                               "unit": r["total"]["unit"]}})
        dq = r["total"].get("dq") or {}
        if dq.get("proxy_share", 0) > 0.5:
            out.append({"rule_id": "IN-DQ-01", "text":
                        f"{dq['proxy_share']:.0%} of the {lab} result comes from international proxy data, so treat it "
                        f"as indicative until Indian data replace them (see Data quality).",
                        "inputs": {"label": lab, "proxy_share": dq["proxy_share"], "mean_dqi": dq.get("mean_dqi")}})
        if dq.get("synthetic"):
            out.append({"rule_id": "IN-SYN-01", "text": f"The {lab} result includes synthetic (made-up test) values.",
                        "inputs": {"label": lab}})
    return out
