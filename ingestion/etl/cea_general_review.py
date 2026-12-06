"""ETL connector: CEA All India Electricity Statistics (General Review 2025, data for FY 2023-24).

data/raw/cea/All_India_Electricity_Statistics_961.pdf          source 'cea-general-review-2025'
Table 6.4 'State-wise System Losses in the Year 2023-24' (p. 106): own ex-bus generation, ex-bus
import from grid, import from captive plants, availability ex-bus, total consumption, T&D loss GWh,
T&D loss % 2023-24, T&D loss % 2022-23.

N1 uses T&D loss % as lambda_s,y in Eq. (1) (PDF §4.3 'T&D losses from CEA').
A-N1-06: CEA 'T&D loss' = energy lost in transformation, transmission and distribution AND
unaccounted for (incl. theft); it is the official figure the PDF commits to, but it overstates
physical losses where unaccounted energy is high (e.g. J&K + Ladakh 48%).
A-N1-07: the latest state losses are FY 2023-24 while grid factors are FY 2025-26 (losses fall
~0-1 pp a year); the year gap is recorded in the temporal pedigree score.

Run:  python -m ingestion.etl.cea_general_review
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pdfplumber

from ingestion.etl.cea_monthly import ParseError, parse_table_lines

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data" / "raw" / "cea" / "All_India_Electricity_Statistics_961.pdf"
OUT = ROOT / "data" / "processed"
SHA256 = "f710de8ee99efb4ae7b3381b32089ae60d766b863d978bff38b4f6354d8dd801"
TABLE_TITLE = "State-wise System Losses"


def read_td_losses(path: Path = PDF) -> pd.DataFrame:
    """area, fy, availability_gwh, consumption_gwh, td_loss (fraction) for FY 2023-24 and 2022-23."""
    with pdfplumber.open(path) as pdf:
        pages = [p.extract_text() or "" for p in pdf.pages]
    hits = [t for t in pages if re.search(TABLE_TITLE, t, re.IGNORECASE) and "2023-24" in t]
    if len(hits) != 1:
        raise ParseError(f"expected one page with Table 6.4, found {len(hits)}")
    rows = parse_table_lines(hits[0].splitlines(), 8)
    recs = []
    for code, n in rows:
        recs.append({"area": code, "fy": "2023-24", "availability_gwh": n[3], "consumption_gwh": n[4],
                     "td_loss": n[6] / 100.0})
        recs.append({"area": code, "fy": "2022-23", "availability_gwh": None, "consumption_gwh": None,
                     "td_loss": n[7] / 100.0})
    df = pd.DataFrame(recs)
    if df.duplicated(["area", "fy"]).any():
        raise ParseError(f"duplicate areas: {sorted(df.loc[df.duplicated(['area', 'fy']), 'area'])}")
    cur = df[df["fy"] == "2023-24"].set_index("area")
    states = cur.drop(index="ALL")
    # internal consistency: availability-weighted state losses reproduce the All-India loss
    wmean = (states["td_loss"] * states["availability_gwh"]).sum() / states["availability_gwh"].sum()
    if abs(wmean - cur.loc["ALL", "td_loss"]) > 0.001:
        raise ParseError(f"weighted state losses {wmean:.4f} != All India {cur.loc['ALL', 'td_loss']:.4f}")
    return df


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    if not PDF.exists():
        print(f"missing {PDF.relative_to(ROOT)}")
        return 1
    print(f"{PDF.name}: sha256 {sha256(PDF)}")
    df = read_td_losses()
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "cea_td_losses.parquet", index=False)
    cur = df[df["fy"] == "2023-24"].set_index("area")["td_loss"].sort_values()
    print(f"{len(cur) - 1} areas; All India {cur['ALL']:.2%}; min {cur.drop('ALL').idxmin()} "
          f"{cur.drop('ALL').min():.2%}, max {cur.drop('ALL').idxmax()} {cur.drop('ALL').max():.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
