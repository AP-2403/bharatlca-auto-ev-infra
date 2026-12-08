"""Insight generator check against live results (Round 1 PDF §3 insight generator; checklist "check every sentence
template against live results").

Runs the generator (insights/rules.py) on live Compare results for the CS-A cars: each of the 6 pairs of the four
cars, in the three CS-A states, for 2026 and 2030 purchases (36 Compare runs), each under all three grid scenarios. Every sentence is then re-derived from the live CompareResult, independently of the rule
code, and checked:

  numbers     every number in the text equals the value recomputed from the live result (median g/km, probability,
              break-even km, stage share), with the rule's rounding (A-I-01..03)
  subject     IN-PAIR-01 names the alternative more likely to be lower; IN-RANK-01 the lowest and highest medians;
              IN-HOT-01 the largest stage
  coverage    IN-PAIR-01 for every pair; IN-GRID-01 exactly when the likelihood class differs across scenarios;
              IN-DQ-01 / IN-SYN-01 exactly when proxy share > 50 % / synthetic values are present
  wording     no unfilled placeholder, 'None' or 'nan'; 'a' / 'an' agree with the next word

Run:  python -m validation.insights_check   (exit 1 on any failure; the result is in the validation report)
"""
from __future__ import annotations

import itertools
import re
import sys

from insights import rules
from validation import cs_a_lifecycle as csa

YEARS = (2026, 2030)
SCENARIOS = ["slow", "planned", "accelerated"]
N_RUNS = 300
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _article_ok(text: str) -> list[str]:
    bad = []
    for art, word in re.findall(r"\b(a|an|A|An)\s+([\w:()-]+)", text):
        an = rules.article(word) == "an"
        if an != (art.lower() == "an"):
            bad.append(f"'{art} {word}'")
    return bad


def check_case(cmp: dict, alts: list[dict], pts: dict[str, str]) -> list[str]:
    """All failures for one CompareResult (empty list = pass)."""
    out = rules.generate(cmp, alts, pts)
    fails: list[str] = []
    gs = "planned"
    res = {r["label"]: r["result"] for r in cmp["results"] if r["grid_scenario"] == gs}
    by = {}
    for i in out:
        by.setdefault(i["rule_id"], []).append(i)
        t = i["text"]
        if re.search(r"\{|\}|None|nan\b", t):
            fails.append(f"{i['rule_id']}: placeholder in {t!r}")
        fails += [f"{i['rule_id']}: article {w} in {t!r}" for w in _article_ok(t)]

    # IN-RANK-01
    gpk = {k: r["total"]["median"] * 1000 for k, r in res.items()}
    lo, hi = min(gpk, key=gpk.get), max(gpk, key=gpk.get)
    rank = by.get("IN-RANK-01", [])
    if len(rank) != 1:
        fails.append(f"IN-RANK-01: {len(rank)} sentences")
    else:
        t = rank[0]["text"]
        if f"the {lo} has the lowest" not in t or f"the {hi} the highest" not in t:
            fails.append(f"IN-RANK-01: wrong subjects in {t!r}")
        if f"({gpk[lo]:.0f} g CO2e/km)" not in t or f"({gpk[hi]:.0f} g CO2e/km)" not in t:
            fails.append(f"IN-RANK-01: g/km do not match live medians in {t!r}")

    # IN-PAIR-01
    pairs = [p for p in cmp["pairwise"] if p["grid_scenario"] == gs]
    pair = by.get("IN-PAIR-01", [])
    if len(pair) != len(pairs):
        fails.append(f"IN-PAIR-01: {len(pair)} sentences for {len(pairs)} pairs")
    for p, s in zip(pairs, pair):
        t, pa = s["text"], p["p_a_lower"]
        subj, other, ps = (p["a"], p["b"], pa) if pa >= 0.5 else (p["b"], p["a"], 1 - pa)
        if not re.search(rf"(?<![\w(]){re.escape(subj)} bought in \d{{4}} has lower life-cycle emissions than "
                         rf"an? {re.escape(other)}(?= after| over)", t):
            fails.append(f"IN-PAIR-01: subject is not the likely-lower {subj!r}: {t!r}")
        if f"with {rules.pct(ps)} probability ({rules.likelihood(ps)})" not in t:
            fails.append(f"IN-PAIR-01: probability {ps:.3f} not in {t!r}")
        m = re.search(r"with (\d+)% probability \(([a-z ]+)\)", t)
        if m and rules.likelihood(int(m.group(1)) / 100) != m.group(2):
            fails.append(f"IN-PAIR-01: word {m.group(2)!r} contradicts the shown {m.group(1)}%: {t!r}")
        be = p.get("breakeven_km") if subj == p["a"] else None
        if be and be["median"] > 0:
            if f"after about {rules.inr(rules.about_km(be['median']))} km" not in t:
                fails.append(f"IN-PAIR-01: break-even {be['median']:.0f} km not in {t!r}")
        elif "after about" in t:
            fails.append(f"IN-PAIR-01: break-even stated without one: {t!r}")

    # IN-GRID-01
    scen = list(dict.fromkeys(r["grid_scenario"] for r in cmp["results"]))
    want = 0
    if len(scen) > 1:
        for p in pairs:
            per = [q["p_a_lower"] for q in cmp["pairwise"] if (q["a"], q["b"]) == (p["a"], p["b"])]
            want += len({rules._klass(v) for v in per}) > 1
    if len(by.get("IN-GRID-01", [])) != want:
        fails.append(f"IN-GRID-01: {len(by.get('IN-GRID-01', []))} sentences, expected {want}")

    # IN-HOT-01, IN-DQ-01, IN-SYN-01
    hot = {s["inputs"]["label"]: s for s in by.get("IN-HOT-01", [])}
    for lab, r in res.items():
        st = {s["stage"]: (s["value"].get("mean") or s["value"]["median"]) for s in r["stages"]}
        tot = r["total"].get("mean") or r["total"]["median"]
        top = max(st, key=st.get)
        s = hot.get(lab)
        if s is None:
            fails.append(f"IN-HOT-01: no sentence for {lab}")
        elif s["inputs"]["stage"] != top or f"({st[top] / tot:.0%})" not in s["text"]:
            fails.append(f"IN-HOT-01: {lab}: expected {top} {st[top] / tot:.0%}: {s['text']!r}")
        dq = r["total"].get("dq") or {}
        n_dq = sum(x["inputs"]["label"] == lab for x in by.get("IN-DQ-01", []))
        if n_dq != int(dq.get("proxy_share", 0) > 0.5):
            fails.append(f"IN-DQ-01: {lab}: {n_dq} sentences for proxy share {dq.get('proxy_share')}")
        n_syn = sum(x["inputs"]["label"] == lab for x in by.get("IN-SYN-01", []))
        if n_syn != int(bool(dq.get("synthetic"))):
            fails.append(f"IN-SYN-01: {lab}: {n_syn} sentences, synthetic={dq.get('synthetic')}")
    return fails


def run(n_runs: int = N_RUNS) -> dict:
    from api import service
    cars = service.vehicles()
    names = {v["id"]: v["name"] for v in cars}
    pts = {v["name"]: v["powertrain"] for v in cars}
    cases, fails, fired = 0, [], {}
    for state, year in itertools.product(csa.STATES, YEARS):
        for a, b in itertools.combinations(sorted(names), 2):
            alts = [{"label": names[v], "vehicle_id": v, "scenario": {"state": state, "purchase_year": year}}
                    for v in (a, b)]
            cmp = service.compare(alts, SCENARIOS, n_runs)
            for i in rules.generate(cmp, alts, pts):
                fired[i["rule_id"]] = fired.get(i["rule_id"], 0) + 1
            fails += [f"{state} {year} {a} vs {b}: {f}" for f in check_case(cmp, alts, pts)]
            cases += 1
    return {"cases": cases, "scenarios": len(SCENARIOS), "n_runs": n_runs, "fired": fired, "failures": fails,
            "rules": ["IN-RANK-01", "IN-PAIR-01", "IN-GRID-01", "IN-HOT-01", "IN-DQ-01", "IN-SYN-01"]}


def main() -> int:
    r = run()
    print(f"{r['cases']} pairs x {r['scenarios']} grid scenarios, {r['n_runs']} runs each")
    for k in r["rules"]:
        print(f"  {k}: {r['fired'].get(k, 0)} sentences")
    for f in r["failures"]:
        print("FAIL", f)
    return 1 if r["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
