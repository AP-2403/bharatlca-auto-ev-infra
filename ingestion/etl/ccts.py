"""ETL connector: CCTS Greenhouse Gases Emission Intensity (GEI) Target Rules (MoEFCC, Gazette of India).

data/raw/materials/
  CCTS_GEI_Rules_GSR739E_2025-10-08.pdf        notified: aluminium (smelter, refinery), cement, chlor-alkali, paper
  CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf     notified: secondary aluminium, refinery, petrochemical, textile
  CCTS_GEI_Draft_GSR405E_2025-06-23.pdf        DRAFT: incl. iron and steel (not in the notified rules)
  (CCTS_GEI_Amendment_GSR794E_2026-09-07.pdf   refinery/textile substitution only: not read)

Each Schedule row: obligated entity, registration number, baseline equivalent-product output 2023-24 (t),
baseline GEI 2023-24 (t CO2e / t equivalent product), targets 2025-26 and 2026-27.
Round 1 PDF Table 3 (N6): "CCTS targets for aluminium (notified) and steel (draft)".

Scope note: CCTS GEI is gate-to-gate (BEE 'Detailed Procedure for Compliance Mechanism', July 2024),
so it is used to calibrate / triangulate the Indian material processes, not as a cradle-to-gate value.

Run:  python -m ingestion.etl.ccts
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "materials"
DOCS = {   # file -> (source_id, status, sha256)
    "CCTS_GEI_Rules_GSR739E_2025-10-08.pdf": ("ccts-gei-gsr739e-2025", "notified",
                                             "363a9012455d7cd511cc75f0f9464e154311a777c3d3559309d138288d4656d8"),
    "CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf": ("ccts-gei-gsr25e-2026", "notified",
                                                "877c71816ee1e846b426f6d8c7d1583bcfdaa161335eda5907bc1d2ea815a485"),
    "CCTS_GEI_Draft_GSR405E_2025-06-23.pdf": ("ccts-gei-draft-gsr405e-2025", "draft",
                                             "d02044d086634cf0240da4d285ab295a3cb9c9a12f227fb6af2fb1b462b0e61a"),
}
SECTORS = {"aluminium": "aluminium", "iron and steel": "iron_steel"}
_ROW = re.compile(r"(?<![\d.])(\d{3,9})\s+(\d+\.\d{3,4})\s+(\d+\.\d{3,4}|-)\s+(\d+\.\d{3,4})\s*$")
_SEC = re.compile(r"^Sector\s*[:–-]\s*(.+?)\s*$", re.IGNORECASE)
_SUB = re.compile(r"^Sub[\s-]*[Ss]ector\s*[:–-]+\s*(.+?)\s*$")
_REG = re.compile(r"\b(ALM|INS)OE\d{3,4}")


class CCTSFormatError(RuntimeError):
    pass


@cache
def _pages(path: Path) -> tuple[str, ...]:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return tuple(p.extract_text() or "" for p in pdf.pages)


def read_doc(name: str) -> pd.DataFrame:
    source_id, status, _ = DOCS[name]
    rows, sector, sub = [], None, None
    for pno, text in enumerate(_pages(RAW / name), start=1):
        lines = text.splitlines()
        for i, line in enumerate(lines):
            s = line.strip()
            if m := _SEC.match(s):
                sector, sub = SECTORS.get(m.group(1).strip().lower()), None
                continue
            if m := _SUB.match(s):
                sub = m.group(1).strip().lower().replace("–", "").strip()
                continue
            if sector is None or not (m := _ROW.search(s)):
                continue
            ctx = " ".join(lines[max(0, i - 3):i + 2])
            reg = _REG.search(s) or _REG.search(ctx)
            rows.append({"source_id": source_id, "status": status, "page": pno, "sector": sector,
                         "subsector": sub or sector, "reg_prefix": reg.group(0) if reg else None,
                         "output_t": float(m.group(1)), "gei_2023_24": float(m.group(2)),
                         "target_2025_26": None if m.group(3) == "-" else float(m.group(3)),
                         "target_2026_27": float(m.group(4))})
    df = pd.DataFrame(rows)
    if df.empty:
        raise CCTSFormatError(f"{name}: no aluminium / steel rows")
    if df["reg_prefix"].isna().any() or df["reg_prefix"].duplicated().any():
        raise CCTSFormatError(f"{name}: registration numbers missing or duplicated")
    bad = df[(df["target_2026_27"] > df["gei_2023_24"] + 1e-9)]
    if len(bad):
        raise CCTSFormatError(f"{name}: target above baseline for {list(bad['reg_prefix'])}")
    return df


def read_all() -> pd.DataFrame:
    return pd.concat([read_doc(n) for n in DOCS if (RAW / n).exists()], ignore_index=True)


def summary(df: pd.DataFrame) -> pd.DataFrame:
    """Output-weighted baseline GEI and spread by sector/subsector and document status."""
    def agg(g: pd.DataFrame) -> pd.Series:
        w = g["output_t"]
        return pd.Series({"plants": len(g), "output_mt": w.sum() / 1e6,
                          "gei_wmean": (g["gei_2023_24"] * w).sum() / w.sum(),
                          "gei_p10": g["gei_2023_24"].quantile(0.1), "gei_p90": g["gei_2023_24"].quantile(0.9),
                          "target_2026_27_wmean": (g["target_2026_27"] * w).sum() / w.sum()})
    return df.groupby(["sector", "subsector", "status"]).apply(agg, include_groups=False)


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    for n, (_, _, h) in DOCS.items():
        print(f"{n}: sha256 {'OK' if sha256(RAW / n) == h else 'CHANGED'}")
    df = read_all()
    with pd.option_context("display.width", 200, "display.float_format", "{:.3f}".format):
        print(summary(df).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
