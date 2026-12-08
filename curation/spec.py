"""N3 extraction spec: what is extracted from a BRSR report, in which units, and what is plausible (PDF §3 N3, Fig. 2).

The target is the BRSR Principle 6 Essential Indicators that the database uses (PDF §6.2: "pdfplumber first selects
only the relevant pages and tables (e.g. the BRSR Principle 6 energy and emissions tables)"):

  Q1  total energy consumed; energy intensity in terms of physical output
  Q7  total Scope 1 and Scope 2 emissions; their intensity in terms of physical output

Each value is extracted for both columns of the table (current and previous financial year).

Assumptions register:
  A-N3-01  Extraction target: BRSR Principle 6 Q1 (energy) and Q7 (Scope 1, Scope 2) totals and physical-output
           intensities, both financial-year columns. Production volume is not asked: it follows from total /
           intensity inside the report (the balance check), as in the rule-based parser (A-M-26).
  A-N3-02  "MT" in Indian reports means metric tonne (t), not megatonne. "tCO2e", "tCO e", "tCO2" and "MT CO2e" are
           all read as tonnes of CO2e: BRSR asks for CO2e (BRSR format Q7 "Please specify unit"). "FY 26" and
           "FY 2026" are FY 2025-26 (named by the year it ends in); "Current/Previous Financial Year" (the BRSR
           column headings) are the report's own year and the year before.
  A-N3-03  Plausibility ranges (the "ranges" check, PDF Fig. 2). Intensities are checked per physical output:
           vehicle 0.5-30 GJ and 0.05-1.5 t CO2e (the rule parser's assembly range); crude steel 14-35 GJ and
           1.0-4.0 t CO2e per tonne; aluminium 50-250 GJ and 4-25 t CO2e per tonne (smelting electricity
           12.5-16 kWh/kg, PDF Fig. 2, is the reference: 12.5 kWh/kg alone is 45 GJ/t); cells and packs per kWh
           are not ranged yet. Totals are checked for order of magnitude only (1e2-1e9 GJ; 0-1e9 t). An intensity
           for an output with no range fails the check: a range must be added before such a value can be approved.
           The printed "per X" must be the report's declared output (a bare tonne matches any tonne output);
           an intensity per FTE, per rupee or per another product fails the unit check.
"""
from __future__ import annotations

import re

PROMPT_VERSION = "n3-brsr-p6-v1"

QUESTIONS = {
    "BRSR P6 Q1": {
        "rows": re.compile(r"Total energy consum", re.IGNORECASE),
        "quantities": ["energy_total", "energy_intensity_physical"],
    },
    "BRSR P6 Q7": {
        "rows": re.compile(r"Scope 1|Scope 2", re.IGNORECASE),
        "quantities": ["scope1", "scope2", "ghg_intensity_physical"],
    },
}

QUANTITIES = {
    "energy_total": {"unit": "GJ", "label": "Total energy consumed (A+B+C+D+E+F), all sources"},
    "energy_intensity_physical": {"unit": "GJ", "per_output": True,
                                  "label": "Energy intensity in terms of physical output"},
    "scope1": {"unit": "t", "label": "Total Scope 1 emissions (t CO2e)"},
    "scope2": {"unit": "t", "label": "Total Scope 2 emissions (t CO2e)"},
    "ghg_intensity_physical": {"unit": "t", "per_output": True,
                               "label": "Total Scope 1 and Scope 2 emission intensity in terms of physical output"},
}

TOTAL_RANGES = {"energy_total": (1e2, 1e9), "scope1": (0.0, 1e9), "scope2": (0.0, 1e9)}
INTENSITY_RANGES = {   # (quantity, output) -> canonical-unit range per one output unit (A-N3-03)
    ("energy_intensity_physical", "vehicle"): (0.5, 30.0),
    ("ghg_intensity_physical", "vehicle"): (0.05, 1.5),
    ("energy_intensity_physical", "t crude steel"): (14.0, 35.0),
    ("ghg_intensity_physical", "t crude steel"): (1.0, 4.0),
    ("energy_intensity_physical", "t aluminium"): (50.0, 250.0),
    ("ghg_intensity_physical", "t aluminium"): (4.0, 25.0),
}

_OUTPUTS = [
    (r"vehicle|car|unit[s]? (?:produced|manufactured)", "vehicle"),
    (r"crude steel|\btcs\b|steel", "t crude steel"),
    (r"alumina|hydrate|bauxite", "t alumina"),                # Bayer refinery output, not metal
    (r"alumin", "t aluminium"),
]


def output(s: str | None) -> str | None:
    """Normalise a physical-output description ('Vehicle Manufactured', 'tcs') to a range key."""
    if not s:
        return None
    for pat, key in _OUTPUTS:
        if re.search(pat, s, re.IGNORECASE):
            return key
    return s.strip().lower()


def period(s: str | None, fy: str | None = None) -> str | None:
    """'FY 2025-26', '2025-2026', 'FY2025-26', 'FY 2026', 'FY26' -> '2025-26' (an Indian FY is named by the year it
    ends in). With the report's own fy, 'Current Financial Year' / 'Previous Financial Year' resolve too (A-N3-02)."""
    s = s or ""
    m = re.search(r"(20\d\d)\s*[-–/]\s*(?:20)?(\d\d)\b", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.search(r"\bFY\s*'?(?:20)?(\d\d)\b", s, re.IGNORECASE)
    if m:
        y = 2000 + int(m.group(1))
        return f"{y - 1}-{y % 100:02d}"
    if fy and period(fy):
        if re.search(r"\bcurrent\b", s, re.IGNORECASE):
            return period(fy)
        if re.search(r"\bprevious\b|\bprior\b|\blast\b", s, re.IGNORECASE):
            return previous(period(fy))
    return None


def previous(p: str) -> str:
    y = int(p[:4]) - 1
    return f"{y}-{(y + 1) % 100:02d}"


def response_schema() -> dict:
    """Fixed JSON schema for Gemini structured output (OpenAPI subset)."""
    return {"type": "OBJECT", "required": ["values"], "properties": {"values": {"type": "ARRAY", "items": {
        "type": "OBJECT", "required": ["quantity", "period", "value", "unit", "quoted_span"],
        "properties": {
            "quantity": {"type": "STRING", "enum": list(QUANTITIES)},
            "period": {"type": "STRING", "description": "financial year column, e.g. FY 2025-26"},
            "value": {"type": "NUMBER", "nullable": True},
            "unit": {"type": "STRING", "description": "unit exactly as printed, e.g. GJ, tCO2e, GJ/vehicle"},
            "output": {"type": "STRING", "nullable": True,
                       "description": "for intensities: the physical output, e.g. vehicle manufactured"},
            "quoted_span": {"type": "STRING", "description": "the row copied character for character from the text"},
        }}}}}


def prompt(table_ref: str, text: str) -> str:
    qs = QUESTIONS[table_ref]["quantities"]
    want = "\n".join(f"- {q}: {QUANTITIES[q]['label']}" for q in qs)
    return (
        "You read one page of an Indian company's Business Responsibility and Sustainability Report (BRSR), "
        f"Principle 6, table {table_ref[-2:]}. The page text was extracted from a PDF; columns may be interleaved.\n"
        f"Extract these quantities, for every financial-year column printed (usually two):\n{want}\n"
        "Rules:\n"
        "- Only values printed in the text. Never compute, convert or guess. If a quantity is not on the page, "
        "leave it out.\n"
        "- value: the number as printed, without thousands separators. unit: as printed.\n"
        "- quoted_span: copy the shortest stretch of the text below, character for character, that contains the "
        "row label and the number. Do not correct spacing or subscripts.\n"
        "- Ignore intensities per rupee of turnover or per USD (PPP); only physical output.\n\n"
        f"PAGE TEXT:\n{text}"
    )
