"""ETL connector: CEA monthly reports, March 2026 issues (N1 inputs).

1. Monthly Report of Renewable Generation, March 2026 (CEA)
   data/raw/cea/Monthly_Report_of_Renewable_Generation_10815.pdf      source 'cea-re-generation-2026-03'
   Section 2 'State wise Renewable Energy Generation' INCLUDES large hydro; section 9 gives
   large hydro alone. Large hydro (>25 MW) stations are already in the CO2 Baseline Database,
   so N1 uses  RE_nonhydro = RE_total - large_hydro  (check: all-India = CEA's 310,580 MU).
   Columns: month, same month last year, FY cumulative, previous FY cumulative (MU).

2. Power Supply Position - Energy (Revised), March 2026 (CEA)
   data/raw/cea/Power_Supply_Position_-_Energy_6779.pdf                source 'cea-psp-energy-2026-03'
   Columns: month req / supplied / ENS MU / ENS %, then FY req / supplied / ENS MU / ENS %.
   N1 uses FY energy supplied as state consumption at the state periphery.

Area codes: ISO 3166-2:IN, plus 'IN-JK+IN-LA' (PSP reports J&K and Ladakh together),
'DVC' (Damodar Valley Corporation, serves parts of Jharkhand and West Bengal),
'OTHERS' (entities drawing directly from ISTS) and 'ALL' (All-India row, for checks).

Run:  python -m ingestion.etl.cea_monthly
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cea"
RE_PDF = RAW / "Monthly_Report_of_Renewable_Generation_10815.pdf"
PSP_PDF = RAW / "Power_Supply_Position_-_Energy_6779.pdf"
OUT = ROOT / "data" / "processed"

RE_SHA256 = "d6586a7af868abd34def8769e9791b11658db5e76a30a9274b1bad1bff22d461"
PSP_SHA256 = "b029cefd1370937c4dcd6923e98e08b622f1d85ae7c8077806012db32c0bcf4c"

# English keyword -> area code. Order matters: first match wins.
KEYWORDS: list[tuple[str, str]] = [
    ("all india", "ALL"),
    ("j&k and ladakh", "IN-JK+IN-LA"),
    ("uttarakhand", "IN-UK"), ("uttar pradesh", "IN-UP"),
    ("andhra", "IN-AP"), ("arunachal", "IN-AR"), ("assam", "IN-AS"), ("bihar", "IN-BR"),
    ("chandigarh", "IN-CH"), ("chhattisgarh", "IN-CT"), ("dadra", "IN-DH"), ("delhi", "IN-DL"),
    ("goa", "IN-GA"), ("gujarat", "IN-GJ"), ("haryana", "IN-HR"), ("himachal", "IN-HP"),
    ("jammu", "IN-JK"), ("ladakh", "IN-LA"), ("jharkhand", "IN-JH"), ("karnataka", "IN-KA"),
    ("kerala", "IN-KL"), ("lakshadweep", "IN-LD"), ("madhya", "IN-MP"), ("maharashtra", "IN-MH"),
    ("manipur", "IN-MN"), ("meghalaya", "IN-ML"), ("mizoram", "IN-MZ"), ("nagaland", "IN-NL"),
    ("odisha", "IN-OD"), ("puducherry", "IN-PY"), ("punjab", "IN-PB"), ("rajasthan", "IN-RJ"),
    ("sikkim", "IN-SK"), ("tamil", "IN-TN"), ("telangana", "IN-TG"), ("tripura", "IN-TR"),
    ("west bengal", "IN-WB"), ("andaman", "IN-AN"), ("dvc", "DVC"), ("others", "OTHERS"),
    # spellings used in CEA All India Electricity Statistics (General Review) tables
    ("chandigrah", "IN-CH"), ("chhattisgrah", "IN-CT"), ("chhatisgarh", "IN-CT"), ("maharastra", "IN-MH"),
    ("orissa", "IN-OD"), ("tamilnadu", "IN-TN"), ("dnh", "IN-DH"), ("dadar", "IN-DH"), ("n islands", "IN-AN"),
]
_SKIP = re.compile(r"\bsub\b|sub\s*total|region", re.IGNORECASE)
_NUM = re.compile(r"^-?[\d,]+(?:\.\d+)?$")
_LATIN = re.compile(r"[A-Za-z&][A-Za-z&\- ]*")


class ParseError(RuntimeError):
    pass


def _split(line: str) -> tuple[str, list[float]]:
    """Return (text part, trailing numbers) of a table line."""
    toks = line.split()
    nums: list[float] = []
    while toks and _NUM.match(toks[-1]):
        nums.insert(0, float(toks.pop().replace(",", "")))
    return " ".join(toks), nums


def _area(text: str) -> str | None:
    latin = " ".join(_LATIN.findall(text)).lower()
    latin = re.sub(r"\s+", " ", latin)
    if re.search(r"\ball\b", latin):          # 'All India' or a wrapped 'ALL' / 'INDIA TOTAL'
        return "ALL"
    if _SKIP.search(latin):
        return "SKIP"
    for key, code in KEYWORDS:
        if key in latin:
            return code
    return None


def parse_table_lines(lines: list[str], n_numbers: int) -> list[tuple[str, list[float]]]:
    """Find rows with exactly `n_numbers` trailing numbers and attach an area code. A state name
    that wraps onto a neighbouring line without numbers is looked up there (before, then after)."""
    split = [_split(ln) for ln in lines]
    rows = []
    for i, (text, nums) in enumerate(split):
        if len(nums) != n_numbers:
            continue
        code = _area(text)
        if code is None and i > 0 and not split[i - 1][1]:
            code = _area(split[i - 1][0])
        j = i + 1
        while code is None and j < len(split) and j <= i + 2 and not split[j][1]:
            code = _area(split[j][0])
            j += 1
        if code is None:
            raise ParseError(f"no state name for row: {lines[i]!r}")
        if code != "SKIP":
            rows.append((code, nums))
    return rows


# ---------------------------------------------------------------- renewable generation report
_SECTION = re.compile(r"State wise (.+?) Generation", re.IGNORECASE)


def read_re_report(path: Path = RE_PDF) -> pd.DataFrame:
    """Long table: area, section ('Renewable Energy', 'Large Hydro', 'Wind Power', ...), fy, mu."""
    recs = []
    section = None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            m = _SECTION.search(text)
            if m:
                section = re.sub(r"\s+", " ", m.group(1)).strip().title()
            elif "State/UT" not in "\n".join(text.splitlines()[:4]):
                section = None   # station / CPSU tables (pp. 10-16) and figures are not state tables
            if section is None:
                continue
            for code, nums in parse_table_lines(text.splitlines(), 4):
                recs.append({"area": code, "section": section, "fy": "2025-26", "mu": nums[2]})
                recs.append({"area": code, "section": section, "fy": "2024-25", "mu": nums[3]})
    if not recs:
        raise ParseError("no state rows found in RE report")
    df = pd.DataFrame(recs).groupby(["area", "section", "fy"], as_index=False)["mu"].sum()
    for (sec, fy), g in df.groupby(["section", "fy"]):
        total = g.loc[g["area"] == "ALL", "mu"].sum()
        states = g.loc[g["area"] != "ALL", "mu"].sum()
        if total and abs(states - total) / total > 0.005:
            raise ParseError(f"{sec} {fy}: states sum {states:.0f} != All India {total:.0f}")
    return df


def re_nonhydro(re_long: pd.DataFrame, fy: str) -> pd.Series:
    """RE excluding large hydro, MU by area (index), for one FY."""
    d = re_long[re_long["fy"] == fy].pivot_table(index="area", columns="section", values="mu", aggfunc="sum")
    return (d["Renewable Energy"] - d["Large Hydro Power"].reindex(d.index).fillna(0.0)).rename("re_nonhydro_mu")


# ---------------------------------------------------------------- power supply position
def read_psp(path: Path = PSP_PDF) -> pd.DataFrame:
    """area, fy '2025-26', requirement_mu, supplied_mu (FY cumulative)."""
    with pdfplumber.open(path) as pdf:
        text = "\n".join(p.extract_text() or "" for p in pdf.pages)
    if "April,2025 to March,2026" not in text.replace("  ", " "):
        raise ParseError("PSP report is not the April 2025 - March 2026 issue")
    rows = parse_table_lines(text.splitlines(), 8)
    df = pd.DataFrame([{"area": c, "fy": "2025-26", "requirement_mu": n[4], "supplied_mu": n[5]} for c, n in rows])
    df = df.groupby(["area", "fy"], as_index=False)[["requirement_mu", "supplied_mu"]].sum()
    total = df.loc[df["area"] == "ALL", "supplied_mu"].item()
    standalone = {"IN-AN", "IN-LD"}   # not part of the regional / All-India totals (report note #)
    grid = df.loc[~df["area"].isin(standalone | {"ALL"}), "supplied_mu"].sum()
    if abs(grid - total) / total > 0.002:
        raise ParseError(f"PSP: areas sum {grid:.0f} != All India {total:.0f}")
    return df


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    for p in (RE_PDF, PSP_PDF):
        if not p.exists():
            print(f"missing {p.relative_to(ROOT)}")
            return 1
        print(f"{p.name}: sha256 {sha256(p)}")
    re_long, psp = read_re_report(), read_psp()
    OUT.mkdir(parents=True, exist_ok=True)
    re_long.to_parquet(OUT / "cea_re_generation.parquet", index=False)
    psp.to_parquet(OUT / "cea_psp_energy.parquet", index=False)
    nh = re_nonhydro(re_long, "2025-26")
    print(f"RE report: {re_long['section'].nunique()} sections; RE excl. large hydro FY2025-26 "
          f"All India = {nh['ALL']:,.0f} MU (CEA CO2 database: 310,580)")
    print(f"PSP: {len(psp) - 1} areas; All India supplied FY2025-26 = "
          f"{psp.loc[psp['area'] == 'ALL', 'supplied_mu'].item():,.0f} MU")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
