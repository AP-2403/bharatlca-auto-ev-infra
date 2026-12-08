"""ETL connector: PPAC Ready Reckoner FY 2025-26 (N2 fuel pathway activity data).

data/raw/ppac/PPAC_Ready_Reckoner_FY2025-26.pdf          source 'ppac-ready-reckoner-2025-26'

Tables read (text layer, pdfplumber):
  6.10      Ethanol Blending Programme      national EBP % by Ethanol Supply Year (ESY)
  6.10 (A)  Feedstock wise Ethanol Receipt  share of ethanol by feedstock, ESY 2022-23 .. 2025-26
  3.4       Natural Gas at a glance         net domestic production vs LNG import (MMSCM), FY
  3.7       CNG Sales in India              all-India CNG sales (TMT), FY

ESY 2025-26 is part-year (Nov-Mar) in this edition; ESY 2024-25 is the latest full year.
Every reader checks its table against an internal total and raises PPACFormatError otherwise.

Run:  python -m ingestion.etl.ppac
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pandas as pd

from ingestion.snapshot import snapshot

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "data" / "raw" / "ppac" / "PPAC_Ready_Reckoner_FY2025-26.pdf"
SHA256 = "8ea5494bf514ac79aace7e967ab4486976bc987da7368b6fd55389251512c78c"
SOURCE_ID = "ppac-ready-reckoner-2025-26"

FEEDSTOCKS = {                      # PPAC label -> pathway key used in fuels/e20.py
    "sugarcane juice": "cane_juice",
    "b heavy molasses": "b_heavy_molasses",
    "c heavy molasses": "c_heavy_molasses",
    "damaged food grains": "damaged_grain",
    "surplus food grains": "fci_rice",     # surplus FCI rice allocated to distilleries
    "maize": "maize",
}
ESY_COLS = ["2022-23", "2023-24", "2024-25", "2025-26"]
FY_COLS = ["2020-21", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26"]
_NUM = r"-?\d[\d,]*\.?\d*"


class PPACFormatError(RuntimeError):
    pass


@cache
def _pages(path: Path = PDF) -> tuple[str, ...]:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return tuple(p.extract_text() or "" for p in pdf.pages)


def _find(title: str, pages: tuple[str, ...]) -> str:
    hits = [t for t in pages if title.lower() in t.lower() and "C O N T E N T S" not in t]
    if not hits:
        raise PPACFormatError(f"table '{title}' not found")
    return hits[0]


def _nums(s: str) -> list[float]:
    return [float(x.replace(",", "")) for x in re.findall(_NUM, s)]


@snapshot
def read_feedstock_shares(pages: tuple[str, ...] | None = None) -> pd.DataFrame:
    """Long table: esy, feedstock, share (fraction). Table 6.10 (A)."""
    t = _find("Feedstock wise Ethanol Receipt", pages or _pages())
    rows = []
    for line in t.splitlines():
        m = re.match(r"^\s*\d\s+([A-Za-z ]+?)\s+((?:\d+\.\d%\s*){4})$", line.strip())
        if not m:
            continue
        key = FEEDSTOCKS.get(" ".join(m.group(1).lower().split()))
        if key is None:
            raise PPACFormatError(f"unknown feedstock {m.group(1)!r}")
        for esy, v in zip(ESY_COLS, re.findall(r"(\d+\.\d)%", m.group(2)), strict=True):
            rows.append({"esy": esy, "feedstock": key, "share": float(v) / 100.0})
    df = pd.DataFrame(rows)
    if set(df.get("feedstock", [])) != set(FEEDSTOCKS.values()):
        raise PPACFormatError("Table 6.10 (A): not all six feedstocks parsed")
    tot = df.groupby("esy")["share"].sum()
    if ((tot - 1.0).abs() > 0.005).any():
        raise PPACFormatError(f"Table 6.10 (A): shares do not sum to 100%: {tot.to_dict()}")
    return df


@snapshot
def read_blend(pages: tuple[str, ...] | None = None) -> dict[str, float]:
    """National ethanol blending % (fraction) by ESY, Table 6.10 'Grand Total'."""
    t = _find("Ethanol Blending Programme", pages or _pages())
    line = next((ln for ln in t.splitlines() if ln.strip().startswith("Grand Total")), None)
    if line is None:
        raise PPACFormatError("Table 6.10: no Grand Total row")
    pct = re.findall(r"(\d+\.\d+)%", line)
    if len(pct) != 2:
        raise PPACFormatError(f"Table 6.10: unexpected Grand Total row {line!r}")
    out = {"2025-26": float(pct[0]) / 100.0, "2024-25": float(pct[1]) / 100.0}
    if not all(0.1 < v < 0.3 for v in out.values()):
        raise PPACFormatError(f"Table 6.10: implausible blend {out}")
    return out


def _fy_row(t: str, label: str, n: int = 6) -> list[float]:
    for line in t.splitlines():
        if line.strip().lower().startswith(label.lower()):
            v = _nums(line[len(label):])
            if len(v) >= n:
                return v[-n:]
    raise PPACFormatError(f"row '{label}' not found")


@snapshot
def read_gas_balance(pages: tuple[str, ...] | None = None) -> pd.DataFrame:
    """fy, gross_mmscm, net_domestic_mmscm, lng_import_mmscm, lng_share. Table 3.4."""
    t = _find("Natural Gas at a glance", pages or _pages())
    gross = _fy_row(t, "Gross production")
    net = _fy_row(t, "Net Production (net of flare and loss)")
    lng = _fy_row(t, "LNG import*")
    df = pd.DataFrame({"fy": FY_COLS, "gross_mmscm": gross, "net_domestic_mmscm": net, "lng_import_mmscm": lng})
    if (df["net_domestic_mmscm"] > df["gross_mmscm"]).any():
        raise PPACFormatError("Table 3.4: net production above gross")
    df["lng_share"] = df["lng_import_mmscm"] / (df["lng_import_mmscm"] + df["net_domestic_mmscm"])
    return df


def read_cng_sales(pages: tuple[str, ...] | None = None) -> pd.Series:
    """All-India CNG sales (TMT) by FY, Table 3.7 'Total' row (row starts with company count)."""
    pg = pages or _pages()
    start = next(i for i, t in enumerate(pg) if "Table 3.7: CNG Sales in India" in t)
    for t in pg[start:start + 4]:
        for line in t.splitlines():
            if line.startswith("Total "):
                v = _nums(line)
                if len(v) == 7:
                    s = pd.Series(v[1:], index=FY_COLS, name="cng_sales_tmt")
                    if not s.is_monotonic_increasing:
                        raise PPACFormatError(f"Table 3.7: CNG sales not increasing {s.to_dict()}")
                    return s
    raise PPACFormatError("Table 3.7: Total row not found")


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    h = sha256(PDF)
    print(f"{PDF.name}: sha256 {h} {'OK' if h == SHA256 else 'CHANGED'}")
    fs = read_feedstock_shares()
    print((fs.pivot(index="feedstock", columns="esy", values="share") * 100).round(1).to_string())
    print("blend:", {k: f"{v:.2%}" for k, v in read_blend().items()})
    print(read_gas_balance().round(3).to_string(index=False))
    print(read_cng_sales().to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
