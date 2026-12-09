"""ETL connector: EXIOBASE 3 (IOT 2024, product x product) for N5, spend-based input-output closure of truncated flows
(Round 1 PDF Table 3 'Stretch: N5'; refs [19] Suh et al. 2004, [20] Stadler et al. 2018).

data/raw/exiobase/IOT_2024_pxp.zip (49 regions x 200 products, M EUR, basic prices) ->

  A      = Z / x                         technical coefficients (EUR input per EUR output)
  f      = GHG / x                       direct emissions, kg CO2e per EUR
  m      = f (I - A)^-1 = f + fA + fA^2 + ...     total (cradle-to-gate) kg CO2e per EUR, by power series

and two small tables for the engine (the 700 MB Z never ships):

  data/processed/exiobase2024_in_multipliers.csv       India's 200 products: direct f, total m, and m_cov
  data/processed/exiobase2024_in_motor_vehicles.csv    every input of India's 'Motor vehicles, trailers and
                                                       semi-trailers (34)': region, product, a_ij, m_i, a_ij x m_i

Truncation (Suh et al. 2004, tiered hybrid): data/n5_coverage.csv marks each EXIOBASE product as covered by the
process inventory or not. m_cov repeats the series along supply-chain paths that pass only through covered products
(rows of uncovered products zeroed in A); m - m_cov is the intensity of everything the process model truncates:
services, capital goods, packaging and the like, at any tier.

GHG = fossil CO2 (combustion, cement, lime, peat decay, fossil waste) + CH4 x 29.8 (biogenic 27.0) + N2O x 273 +
SF6 x 25,200 + HFC and PFC (EXIOBASE gives them in kg CO2-eq): IPCC AR6 GWP100, as everywhere in the engine.
Biogenic CO2 is excluded.

Assumptions register:
  A-N5-01  EXIOBASE 3 IOT 2024 (monetary, product x product, industry-technology) is the input-output background;
           India is one of its 44 countries, so Indian purchases and imports keep their own region's intensities.
  A-N5-03  Coverage (data/n5_coverage.csv): an EXIOBASE product is covered when the process model holds its
           emissions: BOM materials and their ores, parts and component processing, electricity, process fuels and
           freight (logistics stage). Everything else (services, machinery and other capital goods, construction,
           packaging, waste services, food) is truncated. One list for all regions and tiers.
  A-N5-02  GWP100 IPCC AR6 (CH4 fossil 29.8, biogenic 27.0, N2O 273, SF6 25,200); biogenic CO2 not counted, as in
           the process model (A-U-20).

For the EF 3.1 indicators the same series runs for fossil CO2, NOx, SOx, PM2.5, PM10, NH3 and blue water
consumption: data/processed/exiobase2024_pollutant_intensities.csv (India, China and US products, per EUR).

Run:  python -m ingestion.etl.exiobase     (about 3 minutes, ~1.5 GB memory)
"""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
ZIP = ROOT / "data" / "raw" / "exiobase" / "IOT_2024_pxp.zip"
OUT_M = ROOT / "data" / "processed" / "exiobase2024_in_multipliers.csv"
OUT_MV = ROOT / "data" / "processed" / "exiobase2024_in_motor_vehicles.csv"
COVERAGE = ROOT / "data" / "n5_coverage.csv"
OUT_P = ROOT / "data" / "processed" / "exiobase2024_pollutant_intensities.csv"
POLLUTANT_REGIONS = ("IN", "CN", "US")
# EF 3.1 indicators (engine/indicators.py): stressor groups summed over every source row (combustion, process, waste)
STRESSORS = {"nox": ("air_emissions", "NOx - "), "sox": ("air_emissions", ("SO2 - ", "SOx - ")),
             "pm25": ("air_emissions", "PM2.5 - "), "pm10": ("air_emissions", "PM10 - "),
             "nh3": ("air_emissions", "NH3 - "), "water_blue": ("water", "Water Consumption Blue - ")}
SOURCE_ID = "exiobase3"
MV = ("IN", "Motor vehicles, trailers and semi-trailers (34)")
GWP = {"CH4": 29.8, "CH4_bio": 27.0, "N2O": 273.0, "N2O_bio": 273.0, "SF6": 25_200.0}
FOSSIL_CO2 = ("CO2 - combustion - air", "CO2 - non combustion - Cement production - air",
              "CO2 - non combustion - Lime production - air", "CO2 - agriculture - peat decay - air",
              "CO2 - waste - fossil - air")


def gwp(stressor: str, unit: str) -> float:
    """kg CO2e per stressor unit (0 for stressors that are not greenhouse gases or are biogenic CO2)."""
    gas = stressor.split(" - ")[0].strip()
    if stressor in FOSSIL_CO2:
        return 1.0
    if gas in ("HFC", "PFC") and unit == "kg CO2-eq":
        return 1.0
    return GWP.get(gas, 0.0) if unit == "kg" else 0.0


def _labels(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    with z.open("x.txt") as f:
        r = csv.reader(io.TextIOWrapper(f), delimiter="\t")
        next(r)
        return [(row[0], row[1]) for row in r]


def read(path: Path = ZIP) -> tuple[list[tuple[str, str]], np.ndarray, np.ndarray, np.ndarray, dict]:
    """(labels, x, A float32, f, S): f in kg CO2e per EUR; S = direct intensities per EUR of fossil CO2 (kg), NOx,
    SOx, PM2.5, PM10, NH3 (kg) and blue water consumed (m3), for the EF 3.1 indicators."""
    with zipfile.ZipFile(path) as z:
        lab = _labels(z)
        n = len(lab)
        with z.open("x.txt") as f:
            x = np.loadtxt(io.TextIOWrapper(f), delimiter="\t", skiprows=1, usecols=2, dtype=float)
        units = {}
        with z.open("air_emissions/unit.txt") as f:
            r = csv.reader(io.TextIOWrapper(f), delimiter="\t")
            next(r)
            for row in r:
                units[row[0]] = row[1]
        ghg = np.zeros(n)
        raw = {k: np.zeros(n) for k in (*STRESSORS, "co2_fossil")}
        for ext in ("air_emissions", "water"):
            with z.open(f"{ext}/F.txt") as f:
                for line in io.TextIOWrapper(f):
                    parts = line.rstrip("\n").split("\t")
                    if len(parts) != n + 1 or parts[0] in ("region", "sector", "stressor"):
                        continue
                    vals = None
                    if ext == "air_emissions":
                        k = gwp(parts[0], units.get(parts[0], ""))
                        if k:
                            vals = np.array(parts[1:], dtype=float)
                            ghg += k * vals
                        if parts[0] in FOSSIL_CO2:
                            raw["co2_fossil"] += vals
                    for key, (e, prefix) in STRESSORS.items():
                        if e == ext and parts[0].startswith(prefix):
                            raw[key] += np.array(parts[1:], dtype=float) if vals is None else vals
        A = np.zeros((n, n), dtype=np.float32)
        i = 0
        with z.open("Z.txt") as f:
            for line in io.TextIOWrapper(f):
                parts = line.rstrip("\n").split("\t")
                if len(parts) != n + 2 or parts[0] in ("region", "sector") or not parts[2]:
                    continue
                if (parts[0], parts[1]) != lab[i]:
                    raise ValueError(f"Z row {i} is {parts[:2]}, x has {lab[i]}")
                A[i] = np.array(parts[2:], dtype=np.float32)
                i += 1
        if i != n:
            raise ValueError(f"Z has {i} rows, x has {n}")
    with np.errstate(divide="ignore", invalid="ignore"):
        inv = np.where(x > 0, 1.0 / (x * 1e6), 0.0)          # M EUR -> EUR
    A *= (inv * 1e6).astype(np.float32)[None, :]               # Z and x both in M EUR: A is unitless
    f = ghg * inv                                              # kg per M EUR -> kg CO2e per EUR
    S = {k: v * inv * (1e6 if k == "water_blue" else 1.0) for k, v in raw.items()}   # water: Mm3 -> m3
    return lab, x, A, f, S


def coverage() -> dict[str, bool]:
    with open(COVERAGE, newline="") as fh:
        return {r["product"]: r["covered"] == "yes" for r in csv.DictReader(fh)}


def multipliers(A: np.ndarray, f: np.ndarray, tol: float = 1e-9, max_iter: int = 500,
                keep: np.ndarray | None = None) -> np.ndarray:
    """Total intensities m = f (I - A)^-1 by the power series f + fA + fA^2 + ...; with `keep` (bool per product),
    only paths through kept products: f + (f.keep) A + ((f.keep) A . keep) A + ..."""
    m, v = f.copy(), f.astype(np.float32)
    k = None if keep is None else keep.astype(np.float32)
    for _ in range(max_iter):
        v = (v if k is None else v * k) @ A
        m += v
        if float(np.abs(v).sum()) <= tol * float(np.abs(m).sum()):
            return m
    raise RuntimeError("Leontief power series did not converge")


def main() -> int:
    lab, x, A, f, S = read()
    m = multipliers(A, f)
    cov = coverage()
    missing = {s for _, s in lab} - set(cov)
    if missing:
        raise ValueError(f"products missing from {COVERAGE.name}: {sorted(missing)[:5]}")
    keep = np.array([cov[s] for _, s in lab])
    m_cov = multipliers(A, f, keep=keep)
    j = lab.index(MV)
    # check: m solves m (I - A) = f
    res = np.abs(m - m.astype(np.float32) @ A - f).max() / np.abs(m).max()
    if res > 1e-4:
        raise RuntimeError(f"multipliers do not solve m(I-A)=f (residual {res:.1e})")
    OUT_M.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_M, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["region", "product", "output_meur", "direct_kgco2e_per_eur", "total_kgco2e_per_eur",
                    "covered_paths_kgco2e_per_eur", "covered"])
        for k, (r, s) in enumerate(lab):
            if r == "IN":
                w.writerow([r, s, f"{x[k]:.6g}", f"{f[k]:.6g}", f"{m[k]:.6g}", f"{m_cov[k]:.6g}",
                            "yes" if keep[k] else "no"])
    col = A[:, j]
    with open(OUT_MV, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["region", "product", "a_eur_per_eur", "total_kgco2e_per_eur", "kgco2e_per_eur_of_vehicle"])
        for k in np.argsort(-(col * m))[: int((col > 0).sum())]:
            w.writerow([lab[k][0], lab[k][1], f"{col[k]:.6g}", f"{m[k]:.6g}", f"{col[k] * m[k]:.6g}"])
    print(f"India motor vehicles: truncated {m[j] - m_cov[j]:.4f} kg CO2e/EUR ({1 - m_cov[j] / m[j]:.1%} of {m[j]:.4f})")
    print(f"India motor vehicles: direct {f[j]:.4f}, total {m[j]:.4f} kg CO2e/EUR; purchases {col.sum():.3f} EUR/EUR "
          f"({(col > 0).sum()} inputs); residual {res:.1e}")
    tot = {k: multipliers(A, v) for k, v in S.items()}
    with open(OUT_P, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["region", "product", *(f"{k}_per_eur" for k in tot)])
        for k, (r, s) in enumerate(lab):
            if r in POLLUTANT_REGIONS:
                w.writerow([r, s, *(f"{tot[q][k]:.6g}" for q in tot)])
    c = lab.index(("IN", "Electricity by coal"))
    print("India electricity by coal, per kg fossil CO2 (cradle-to-gate): "
          + ", ".join(f"{q} {tot[q][c] / tot['co2_fossil'][c]:.3g}" for q in STRESSORS))
    print(f"-> {OUT_M.relative_to(ROOT)}, {OUT_MV.relative_to(ROOT)}, {OUT_P.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
