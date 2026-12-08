"""N3 checks and triangulation (PDF Fig. 2 steps 3-4: "units, ranges, verbatim span"; "≥2 sources or flag").

Every extracted value gets these checks. A hard failure blocks approval: the reviewer can only reject or ask for
re-extraction. A flag allows approval with a written note.

  hard  schema         quantity known, number present, period readable, quoted span present
        unit           printed unit converts to the canonical unit (pint); an intensity's printed "per X" is the
                       report's declared physical output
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
           volume) as the second source, as the rule parser already does (A-M-26). A second document counts only if
           it is an independent disclosure: a different reporting year (the restated previous-year column of the
           next report) or a different publisher. The annual report and the stand-alone BRSR of the same company and
           year print the same disclosure twice and do not corroborate each other. A value with neither is flagged
           "single source" and needs a reviewer note to be approved.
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


_SCALE = [(r"\b(?:'?000|thousands?|th)\b", 1e3), (r"\b(?:lakhs?|lacs?)\b", 1e5), (r"\b(?:millions?|mn|mio)\b", 1e6),
          (r"\b(?:crores?|cr)\b", 1e7), (r"\bbillions?\b", 1e9)]
_WORDS = [(r"\bMT\b|\bmetric\s+tonnes?\b|\bmetric\s+tons?\b|\btonnes?\b|\btons?\b", "t"),     # A-N3-02
          (r"\bgiga\s*joules?\b", "GJ"), (r"\btera\s*joules?\b", "TJ"), (r"\bpeta\s*joules?\b", "PJ"),
          (r"\bmega\s*joules?\b", "MJ"), (r"\bkilo\s*watt[- ]?hours?\b", "kWh"), (r"\bmega\s*watt[- ]?hours?\b", "MWh"),
          (r"\bgiga\s*watt[- ]?hours?\b", "GWh")]
_PER = re.compile(r"\s*/\s*|\s+per\s+", re.IGNORECASE)
_TONNE = re.compile(r"^(?:t|tonnes?|tons?|mt|metric\s+tonnes?)(?:\s+of)?(?:\s+(?:product|production|output))?$",
                    re.IGNORECASE)
_GENERIC = re.compile(r"^(?:unit\s+of\s+)?(?:physical\s+)?(?:output|production|product)$", re.IGNORECASE)


def _split(unit: str) -> tuple[str, str | None]:
    """'GJ/tcs' or 'tCO2e per MAh' -> (numerator, denominator)."""
    parts = _PER.split(unit or "", maxsplit=1)
    return parts[0], (parts[1].strip() or None) if len(parts) > 1 else None


def denominator_ok(unit: str, output: str | None) -> tuple[bool, str]:
    """The printed 'per X' of an intensity must be the report's declared physical output (A-N3-03). A bare tonne
    ('GJ/tonne') or 'physical output' is taken as the report's output; 'per FTE', 'per crore' or another product
    is not."""
    den = _split(unit)[1]
    if den is None or not output:
        return True, ""
    want = spec.output(output)
    den = re.sub(r"^(?:million|mn|thousand|'?000|lakh)\s+", "", den.strip(" ()"), flags=re.IGNORECASE)
    if _GENERIC.match(den) or _TONNE.match(den):
        return True, ""     # 'per physical output', 'per MT': the output is the report's; the range check follows
    got = spec.output(den)
    if got == want or want.startswith(got + " ") or got.startswith(want + " "):
        return True, ""
    return False, f"printed per {den!r}, but this report's physical output is {want!r}"


def factor(quantity: str, unit: str) -> float:
    """Multiplier from the printed unit to the canonical unit (numerator only for per-output intensities).

    Handles the wordings Indian reports print: 'Metric tonnes of CO2 equivalent', 'MT CO2e', "'000 tCO2e",
    'Million GJ', 'Gigajoules', 'lakh kWh'."""
    from integration.units import convert
    num = _split(unit)[0] if spec.QUANTITIES[quantity].get("per_output") else unit
    num = re.sub(r"\bin\b", " ", num, flags=re.IGNORECASE)
    num = num.replace("-", " ")
    num = re.sub(r"\(?CO\s*[2₂]?\s*-?\s*(?:equivalent|eq|e)?\s*\.?\s*[2₂]?\)?|\bequivalent\b|\bof\b", " ", num,
                 flags=re.IGNORECASE)
    num = re.sub(r"(?<![A-Za-z])T(?=CO|\b)", "t", num)                    # 'TCO2e': tonnes, not tesla
    scale = 1.0
    for pat, k in _SCALE:
        if re.search(pat, num, flags=re.IGNORECASE):
            scale *= k
            num = re.sub(pat, " ", num, flags=re.IGNORECASE)
    for pat, rep in _WORDS:
        num = re.sub(pat, rep, num, flags=re.IGNORECASE)
    num = re.sub(r"\s+", " ", num).strip(" ()'")
    if spec.QUANTITIES[quantity].get("per_output"):           # 'PJ / Million tonnes of crude steel'
        den = _split(unit)[1] or ""
        for pat, k in _SCALE:
            if re.search(pat, den, flags=re.IGNORECASE):
                scale /= k
    return scale * convert(1.0, num or "?", spec.QUANTITIES[quantity]["unit"])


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
        ok, why = denominator_ok(v["unit"], v.get("output")) if spec.QUANTITIES[q].get("per_output") else (True, "")
        out.append(r("unit", ok, why or f"{v['unit']} -> {spec.QUANTITIES[q]['unit']} x {f:g}"))
        if not ok:
            f = None
    except Exception as e:      # noqa: BLE001 (pint raises several types)
        out.append(r("unit", False, f"unit {v.get('unit')!r} does not convert to {spec.QUANTITIES[q]['unit']}: {e}"))
        f = None
    if f is not None:
        x = v["value"] * f
        v["value_canonical"] = x
        if spec.QUANTITIES[q].get("per_output"):
            o = spec.output(v.get("output") or _split(v["unit"])[1])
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


def _balance_one(d: dict[str, dict]) -> tuple[float, float, str]:
    e, ei, s1, s2, gi = (d[k]["value_canonical"] for k in KEYS)
    if min(ei, gi) <= 0:
        return 1.0, 0.0, "intensity is zero"
    p1, p2 = e / ei, (s1 + s2) / gi
    tol = 0.5 * 10 ** -_decimals(d["energy_intensity_physical"]) / ei \
        + 0.5 * 10 ** -_decimals(d["ghg_intensity_physical"]) / gi + 0.003
    dev = abs(p1 - p2) / max(p1, p2)
    return dev, tol, f"output from energy {p1:,.0f}, from GHG {p2:,.0f} ({dev:.2%}, tolerance {tol:.2%})"


KEYS = ("energy_total", "energy_intensity_physical", "scope1", "scope2", "ghg_intensity_physical")


def balance(items: list[dict]) -> None:
    """Adds the in-report balance check to the values of each period that has all five quantities. A report that
    prints a quantity twice (a sub-total and the total, two plants) gives several candidates: the combination that
    balances best is checked, and the other candidates fail with that combination named."""
    import itertools
    by: dict[str, dict[str, list[dict]]] = {}
    for it in items:
        if it.get("value_canonical") is not None:
            by.setdefault(it["period"], {}).setdefault(it["quantity"], []).append(it)
    for d in by.values():
        if len(d) < 5 or any(k not in d for k in KEYS):
            continue
        best = min((dict(zip(KEYS, combo)) for combo in itertools.product(*(d[k] for k in KEYS))),
                   key=lambda c: _balance_one(c)[0] - _balance_one(c)[1])
        dev, tol, msg = _balance_one(best)
        res = r("balance", dev <= tol, msg)
        chosen = {id(x) for x in best.values()}
        for k in KEYS:
            for it in d[k]:
                if id(it) in chosen:
                    it["checks"].append(dict(res))
                else:
                    it["checks"].append(r("balance", False, f"not the balancing value: the report's {k} that "
                                                            f"balances is {best[k]['value']:g} p.{best[k]['page']}"))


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
               and o.get("value_canonical") is not None and it.get("value_canonical") is not None
               and (o.get("doc_fy") != it.get("doc_fy") or o.get("publisher") != it.get("publisher"))]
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
