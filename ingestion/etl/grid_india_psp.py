"""ETL connector: Grid-India (NLDC) daily Power Supply Position reports, 'TimeSeries' sheet (N1 pi_h input).

data/raw/grid-india/<dd.mm.yy>_NLDC_PSP_<n>.xls           source 'grid-india-nldc-psp'
Each report ('Date of Reporting' R) holds 96 x 15-min all-India SCADA values for day R-1: demand met,
nuclear, wind, solar, hydro, gas, thermal (coal + lignite), storage discharge (PSP & BESS), others.
Files used: data days 14 Jan, 14 Apr, 14 Jul, 14 Oct 2026 = one day per season.
Older layouts (before mid-2026) have no storage column: storage discharge is taken as 0 there.
A-N1-14  Small negative SCADA readings (<= 1% of the slot total, e.g. solar just after sunset) are
         clipped to 0.

Note (Grid-India disclaimer 5): values are incident on the transmission system; distribution-connected
and rooftop RE are excluded. So the absolute hourly mix is dirtier than CEA's annual average; N1
uses it ONLY for the relative time-of-day shape pi_h (grid/tod_profiles.py).

Run:  python -m ingestion.etl.grid_india_psp
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "grid-india"
OUT = ROOT / "data" / "processed"
SOURCES = ["NUCLEAR", "WIND", "SOLAR", "HYDRO", "GAS", "THERMAL", "STORAGE", "OTHERS"]
NEG_TOL = 0.01            # negative readings up to 1% of the slot total are clipped to 0 (A-N1-14)
_FILE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{2})_NLDC_PSP_\d+\.xls$")


class GridIndiaFormatError(RuntimeError):
    pass


def _col(name: str) -> str | None:
    n = re.sub(r"[^A-Z ]", " ", str(name).upper())
    n = " ".join(n.split())
    if n.startswith("TIME"):
        return "time"
    if n.startswith("STORAGE DEMAND"):
        return "storage_demand"
    if n.startswith("STORAGE"):
        return "STORAGE"
    for s in SOURCES:
        if n.startswith(s):
            return s
    return None


def read_day(path: Path) -> pd.DataFrame:
    """96 rows: time, day (data date = report date - 1), MW by source."""
    if not _FILE.match(path.name):
        raise GridIndiaFormatError(f"unexpected file name {path.name}")
    raw = pd.read_excel(path, sheet_name="TimeSeries", header=None, engine="calamine")
    rep = None
    for i in range(4):
        row = raw.iloc[i].tolist()
        for j, v in enumerate(row):
            if str(v).strip().lower().startswith("date of reporting"):
                rep = next((x for x in row[j + 1:] if pd.notna(x) and str(x).strip()), None)
                break
        if rep is not None:
            break
    report = pd.to_datetime(rep, errors="coerce") if rep is not None else pd.NaT
    if pd.isna(report):
        raise GridIndiaFormatError(f"{path.name}: no valid 'Date of Reporting' ({rep!r})")
    hdr_row = next((i for i in range(10) if str(raw.iat[i, 0]).strip().upper() == "TIME"), None)
    if hdr_row is None:
        raise GridIndiaFormatError(f"{path.name}: no TIME header")
    cols = {j: _col(v) for j, v in raw.iloc[hdr_row].items()}
    missing = set(SOURCES) - set(cols.values()) - {"STORAGE"}
    if missing:
        raise GridIndiaFormatError(f"{path.name}: missing columns {missing}")
    body = raw.iloc[hdr_row + 1:]
    body = body[body.iloc[:, 0].astype(str).str.match(r"^\d{1,2}:\d{2}")]
    if len(body) != 96:
        raise GridIndiaFormatError(f"{path.name}: expected 96 15-min rows, got {len(body)}")
    df = pd.DataFrame({name: pd.to_numeric(body[j], errors="coerce").values
                       for j, name in cols.items() if name in SOURCES})
    if "STORAGE" not in df:
        df["STORAGE"] = 0.0
    df = df[SOURCES]
    if df.isna().any().any():
        raise GridIndiaFormatError(f"{path.name}: missing values")
    # A-N1-14: small negative readings (e.g. SOLAR -115 MW at 19:00 on 13 Oct 2026, after sunset) are
    # SCADA zero offsets / auxiliary draw, not generation: clipped to 0. Larger ones mean a bad file.
    tol = NEG_TOL * df.sum(axis=1)
    if df.lt(-tol, axis=0).any().any():
        raise GridIndiaFormatError(f"{path.name}: negative values beyond {NEG_TOL:.0%} of slot total")
    df = df.clip(lower=0.0)
    df.insert(0, "slot", range(96))
    df.insert(0, "hour", df["slot"] // 4)
    df.insert(0, "day", (report - pd.Timedelta(days=1)).date().isoformat())
    return df


def read_all(folder: Path = RAW) -> pd.DataFrame:
    files = sorted(p for p in folder.glob("*.xls") if _FILE.match(p.name))
    if not files:
        raise GridIndiaFormatError(f"no NLDC PSP .xls files in {folder}")
    return pd.concat([read_day(p) for p in files], ignore_index=True)


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    df = read_all()
    for p in sorted(RAW.glob("*.xls")):
        print(f"{p.name}: sha256 {sha256(p)}")
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "grid_india_15min.parquet", index=False)
    daily = df.groupby("day")[SOURCES].sum() / 4 / 1000   # GWh
    print((daily.div(daily.sum(axis=1), axis=0) * 100).round(1).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
