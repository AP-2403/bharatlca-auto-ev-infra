"""N3 checks and triangulation (PDF Fig. 2 steps 3-4: "units, ranges, verbatim span"; "≥2 sources or flag").

Every extracted value gets these checks. A hard failure blocks approval: the reviewer can only reject or ask for
re-extraction. A flag allows approval with a written note.

  hard  schema         quantity known, number present, period readable, quoted span present
        unit           printed unit converts to the canonical unit (pint), per physical output for intensities
        range          canonical value inside the plausibility range (A-N3-03)
        verbatim_span  the quoted span occurs in the page text sent (whitespace and Unicode form normalised only)
        value_in_span  the value is one of the numbers inside the quoted span
        balance        inside the report: total energy / energy intensity and (Scope 1 + 2) / GHG intensity give the
                       same physical output, within the rounding of the printed intensities (as the rule parser)
  flag  extractor_agreement  the LLM value equals the rule parser's value where the parser found one
        triangulation  corroborated by a second source: another document giving the same entity, quantity and year
                       (e.g. the previous-year column of the next report), or the in-report balance; else flagged

Assumptions register:
  A-N3-06  Triangulation counts the report's own arithmetic identity (totals / intensities give one production
           volume) as the second source, as the rule parser already does (A-M-26); a value with neither the balance
           nor a second document is flagged "single source" and needs a reviewer note to be approved.
  A-N3-07  Agreement tolerances: same value across extractors within 0.1 %; across documents within 1 % (restated
           prior-year figures differ slightly); balance within the half-unit rounding of both printed intensities
           plus 0.3 %.
"""
from __future__ import annotations

import re
import unicodedata

from curation import spec

HARD = ("schema", "unit", "range", "verbatim_span", "value_in_span", "balance")
FLAGS = ("extractor_agreement", "triangulation")


def r(check: str, passed: bool, message: str = "") -> dict:
    return {"check": check, "passed": bool(passed), "message": message,
            "severity": "flag" if check in FLAGS else "hard"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s or "")).strip()


def numbers(s: str) -> list[tuple[float, int]]:
    """(value, decimals) of every number in s."""
    out = []
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", s or ""):
        t = m.group(0).replace(",", "")
        out.append((float(t), len(t.split(".")[1]) if "." in t else 0))
    return out


def factor(quantity: str, unit: str) -> float:
    """Multiplier from the printed unit to the canonical unit (numerator only for per-output intensities)."""
    from integration.units import convert
    num = unit.split("/")[0] if spec.QUANTITIES[quantity].get("per_output") else unit
    num = re.sub(r"\bMT\b", "t", num)                                # A-N3-02
    num = re.sub(r"CO\s*[2₂]?\s*-?\s*(e|eq|equivalent)?\b", "", num, flags=re.IGNORECASE)
    num = re.sub(r"\b(tonnes?|tons?)\b", "t", num, flags=re.IGNORECASE).replace("of", "").strip(" ()")
    return convert(1.0, num or "?", spec.QUANTITIES[quantity]["unit"])


def check_value(v: dict, text: str) -> list[dict]:
    q = v.get("quantity")
    out: list[dict] = []
    ok = q in spec.QUANTITIES and isinstance(v.get("value"), (int, float)) and spec.period(v.get("period")) \
        and bool(v.get("quoted_span"))
    out.append(r("schema", ok, "" if ok else f"incomplete value: {v}"))
    if not ok:
        return out
    try:
        f = factor(q, v.get("unit") or "")
        out.append(r("unit", True, f"{v['unit']} -> {spec.QUANTITIES[q]['unit']} x {f:g}"))
    except Exception as e:      # noqa: BLE001 (pint raises several types)
        out.append(r("unit", False, f"unit {v.get('unit')!r} does not convert to {spec.QUANTITIES[q]['unit']}: {e}"))
        f = None
    if f is not None:
        x = v["value"] * f
        v["value_canonical"] = x
        if spec.QUANTITIES[q].get("per_output"):
            o = spec.output(v.get("output") or (v["unit"].split("/", 1)[1] if "/" in v["unit"] else None))
            rng = spec.INTENSITY_RANGES.get((q, o))
            if rng is None:
                out.append(r("range", False, f"no plausibility range for {q} per {o!r} (A-N3-03): add one first"))
            else:
                out.append(r("range", rng[0] <= x <= rng[1], f"{x:g} per {o}, range {rng[0]:g}-{rng[1]:g}"))
        else:
            lo, hi = spec.TOTAL_RANGES[q]
            out.append(r("range", lo <= x <= hi, f"{x:g} {spec.QUANTITIES[q]['unit']}, range {lo:g}-{hi:g}"))
    span = norm(v["quoted_span"])
    out.append(r("verbatim_span", span in norm(text),
                 "found on the cited page" if span in norm(text) else f"not on the cited page: {span[:80]!r}"))
    hit = any(abs(n - v["value"]) <= 1e-9 * max(1.0, abs(n)) for n, _ in numbers(span))
    out.append(r("value_in_span", hit, "" if hit else f"{v['value']:g} is not a number in the quoted span"))
    return out


def _decimals(v: dict) -> int:
    for n, d in numbers(v.get("quoted_span", "")):
        if abs(n - v["value"]) <= 1e-9 * max(1.0, abs(n)):
            return d
    return 2


def balance(items: list[dict]) -> None:
    """Adds the in-report balance check to the five values of each period that has all of them."""
    by: dict[str, dict[str, dict]] = {}
    for it in items:
        if it.get("value_canonical") is not None:
            by.setdefault(it["period"], {}).setdefault(it["quantity"], it)
    for d in by.values():
        if len(d) < 5:
            continue
        e, ei, s1, s2, gi = (d[k]["value_canonical"] for k in
                             ("energy_total", "energy_intensity_physical", "scope1", "scope2", "ghg_intensity_physical"))
        if min(ei, gi) <= 0:
            res = r("balance", False, "intensity is zero")
        else:
            p1, p2 = e / ei, (s1 + s2) / gi
            tol = 0.5 * 10 ** -_decimals(d["energy_intensity_physical"]) / ei \
                + 0.5 * 10 ** -_decimals(d["ghg_intensity_physical"]) / gi + 0.003
            dev = abs(p1 - p2) / max(p1, p2)
            res = r("balance", dev <= tol, f"output from energy {p1:,.0f}, from GHG {p2:,.0f} "
                                            f"({dev:.2%}, tolerance {tol:.2%})")
        for it in d.values():
            it["checks"].append(dict(res))


def agreement(items: list[dict], second: list[dict], name: str) -> None:
    ref = {(s["quantity"], spec.period(s["period"])): s["value"] for s in second}
    for it in items:
        k = (it["quantity"], it["period"])
        if k not in ref:
            continue
        ok = abs(it["value"] - ref[k]) <= 1e-3 * max(abs(ref[k]), 1e-12)
        it["second_value"] = ref[k]
        it["checks"].append(r("extractor_agreement", ok, f"{name}: {ref[k]:g}" + ("" if ok else " (differs)")))


def triangulate(items: list[dict], others: list[dict]) -> None:
    """others: values of the same entity from other documents (other runs)."""
    for it in items:
        bal = next((c for c in it["checks"] if c["check"] == "balance"), None)
        alt = [o for o in others if (o["quantity"], o["period"]) == (it["quantity"], it["period"])
               and o.get("value_canonical") is not None and it.get("value_canonical") is not None]
        agree = [o for o in alt if abs(o["value_canonical"] - it["value_canonical"])
                 <= 0.01 * max(abs(it["value_canonical"]), 1e-12)]
        why = []
        if bal and bal["passed"]:
            why.append("in-report balance")
        why += [f"{o['source_id']} p.{o['page']}" for o in agree]
        if why:
            it["checks"].append(r("triangulation", True, "corroborated: " + "; ".join(why)))
        elif alt:
            it["checks"].append(r("triangulation", False, "differs from " + "; ".join(
                f"{o['source_id']} p.{o['page']}: {o['value_canonical']:g}" for o in alt)))
        else:
            it["checks"].append(r("triangulation", False, "single source: no second document and no balance"))


def hard_failures(checks: list[dict]) -> list[dict]:
    return [c for c in checks if not c["passed"] and c.get("severity", "hard") == "hard"]


def flags(checks: list[dict]) -> list[dict]:
    return [c for c in checks if not c["passed"] and c.get("severity") == "flag"]
