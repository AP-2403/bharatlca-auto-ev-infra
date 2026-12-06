"""ETL connector: CEA CO2 Baseline Database for the Indian Power Sector (N1 input).

Source: data/raw/cea/1._Baseline_Carbon_Dioxide_Emission_Database_Version_22.0.xlsx
        (CEA, v22.0, Aug 2026; user guide in the same folder). Source id 'cea-co2-baseline-v22'.

What the workbook holds (checked 6 Dec 2026):
- 'Data': one row per station (UNIT_NO == 0) plus one row per unit, with STATE, TYPE
  (THERMAL / HYDRO / NUCLEAR), FUEL 1, and for every FY 2017-18 .. 2025-26:
  net generation (GWh) and absolute emission (t CO2).
- 'Results': national totals. The right-hand block ("including imports") gives the
  official weighted average incl. RES (user guide Table S: 0.675 for FY 2025-26):

      EF_IN = (station CO2 + captive & import CO2) / (station net gen + RE + net imports + captive injection)

  RE plants and captive plants are NOT in the station list; CEA only adds national totals.
  State-level RE generation therefore has to come from a second source (see N1 build).

Outputs (data/processed/):
- cea_stations.parquet   long table: station, state_code, system, type, fuel, fy, year, net_gen_gwh, co2_t
- cea_national.parquet   per FY: station totals, RE, imports, captive, extra CO2, official EF

Run:  python -m ingestion.etl.cea_baseline
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from integration import geo

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "cea" / "1._Baseline_Carbon_Dioxide_Emission_Database_Version_22.0.xlsx"
OUT = ROOT / "data" / "processed"
SOURCE_ID = "cea-co2-baseline-v22"
SHA256 = "f2341efe03d2fce4177a4a7090b8a946a5ac5ae32b41d784882d0226f2eb4860"

_FY = re.compile(r"^(\d{4})-(\d{2})$")

# 'Results' sheet layout (v22). Rows are 0-based pandas indices with header=None.
_R_FY_ROW = 29
_R_GEN = {  # label -> row; values in the left block, GWh
    "station_net_gen_gwh": 31,
    "re_gwh": 36,
    "net_import_gwh": 37,
    "captive_injection_gwh": 38,
    "total_net_gen_gwh": 40,
}
_R_EMIS = {  # label -> row; values in the right block, t CO2
    "total_co2_t": 30,
    "station_co2_t": 31,
    "extra_co2_t": 32,  # captive thermal + imports
}
_R_EF_ROW = 13  # 'Weighted Average Grid Emission' (right block = incl. imports, = Table S)


class CEAFormatError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fy_start(fy: str) -> int:
    """'2025-26' -> 2025. Engine convention: FY starting in year y applies to year y."""
    m = _FY.match(fy.strip())
    if not m:
        raise CEAFormatError(f"bad FY label {fy!r}")
    return int(m.group(1))


def _flat(col) -> str:
    parts = [p.strip() for p in str(col).split("\n") if p.strip()]
    return parts[0] if len(parts) == 1 else f"{parts[0]}|{parts[1]}"


def read_stations(path: Path = RAW) -> pd.DataFrame:
    d = pd.read_excel(path, sheet_name="Data", header=0, engine="openpyxl")
    d.columns = [_flat(c) for c in d.columns]
    need = {"S_NO", "NAME", "UNIT_NO", "STATE", "SYSTEM", "TYPE", "FUEL 1"}
    if not need <= set(d.columns):
        raise CEAFormatError(f"Data sheet missing columns {need - set(d.columns)}")
    st = d[d["UNIT_NO"] == 0].copy()
    st["TYPE"] = st["TYPE"].astype(str).str.strip().str.upper()
    st["state_code"] = st["STATE"].astype(str).map(geo.normalise)

    fys = sorted({c.split("|")[0] for c in st.columns if "|" in c and _FY.match(c.split("|")[0])})
    if not fys:
        raise CEAFormatError("no FY columns found")
    rows = []
    for fy in fys:
        g = pd.to_numeric(st[f"{fy}|Net"], errors="coerce")
        e = pd.to_numeric(st[f"{fy}|Absolute"], errors="coerce")
        rows.append(pd.DataFrame({
            "station_no": st["S_NO"].astype(int),
            "station": st["NAME"].astype(str).str.strip(),
            "state_raw": st["STATE"].astype(str).str.strip(),
            "state_code": st["state_code"],
            "system": st["SYSTEM"].astype(str).str.strip().str.upper(),
            "type": st["TYPE"],
            "fuel": st["FUEL 1"].astype(str).str.strip().str.upper(),
            "fy": fy,
            "year": fy_start(fy),
            "net_gen_gwh": g.fillna(0.0),
            "co2_t": e.fillna(0.0),
        }))
    out = pd.concat(rows, ignore_index=True)
    if (out["co2_t"] < 0).any() or (out["net_gen_gwh"] < 0).any():
        raise CEAFormatError("negative generation or emission")
    return out


def read_national(path: Path = RAW) -> pd.DataFrame:
    r = pd.read_excel(path, sheet_name="Results", header=None, engine="openpyxl")
    hdr = r.iloc[_R_FY_ROW]
    left = {str(v): j for j, v in hdr.items() if isinstance(v, str) and _FY.match(v) and j < 15}
    right = {str(v): j for j, v in hdr.items() if isinstance(v, str) and _FY.match(v) and j >= 15}
    recs = []
    for fy in sorted(set(left) & set(right)):
        rec = {"fy": fy, "year": fy_start(fy)}
        for k, row in _R_GEN.items():
            rec[k] = float(pd.to_numeric(r.iat[row, left[fy]], errors="coerce") or 0.0)
        for k, row in _R_EMIS.items():
            rec[k] = float(pd.to_numeric(r.iat[row, right[fy]], errors="coerce") or 0.0)
        rec["ef_official"] = float(r.iat[_R_EF_ROW, right[fy]])
        recs.append(rec)
    if not recs:
        raise CEAFormatError("Results sheet: no FY columns found")
    return pd.DataFrame(recs)


@dataclass(frozen=True)
class NationalCheck:
    fy: str
    ef_rebuilt: float
    ef_official: float
    station_gen_gap: float  # (station sum - Results station total) / Results station total

    @property
    def rel_error(self) -> float:
        return abs(self.ef_rebuilt - self.ef_official) / self.ef_official


def national_check(stations: pd.DataFrame, national: pd.DataFrame, fy: str) -> NationalCheck:
    """Rebuild CEA's national weighted average from the station list + CEA's national
    RE / import / captive totals. PDF §6.1 exit test: within 1% of the latest CEA figure."""
    s = stations[stations["fy"] == fy]
    n = national[national["fy"] == fy].iloc[0]
    gen = s["net_gen_gwh"].sum() + n.re_gwh + n.net_import_gwh + n.captive_injection_gwh  # GWh
    co2 = s["co2_t"].sum() + n.extra_co2_t                                                   # t
    return NationalCheck(
        fy=fy,
        ef_rebuilt=co2 / (gen * 1000.0),  # t/MWh
        ef_official=float(n.ef_official),
        station_gen_gap=(s["net_gen_gwh"].sum() - n.station_net_gen_gwh) / n.station_net_gen_gwh,
    )


def main() -> int:
    if not RAW.exists():
        print(f"missing {RAW.relative_to(ROOT)}; see data/sources.csv ({SOURCE_ID})")
        return 1
    got = sha256(RAW)
    if got != SHA256:
        print(f"WARNING: sha256 {got} differs from the registered file; update SHA256 after review")
    st, nat = read_stations(), read_national()
    OUT.mkdir(parents=True, exist_ok=True)
    st.to_parquet(OUT / "cea_stations.parquet", index=False)
    nat.to_parquet(OUT / "cea_national.parquet", index=False)
    print(f"{st['station_no'].nunique()} stations, {st['fy'].nunique()} FYs, "
          f"{st['state_code'].nunique()} states -> data/processed/cea_*.parquet")
    for fy in sorted(set(nat["fy"]) & set(st["fy"])):  # station sheet starts at 2017-18
        c = national_check(st, nat, fy)
        flag = "OK " if c.rel_error <= 0.01 else "FAIL"
        print(f"{flag} {fy}: rebuilt {c.ef_rebuilt:.4f} vs CEA {c.ef_official:.4f} t/MWh "
              f"({c.rel_error:.2%}); station gen gap {c.station_gen_gap:+.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
