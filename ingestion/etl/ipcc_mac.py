"""Mobile air-conditioning (MAC) refrigerant, IPCC 2006 Guidelines Vol. 3 Ch. 7 (ODS substitutes), Table 7.9 and
Box 7.4 (Tier 2a example for MAC). Closes the use-phase part of data gap A-N7-09 and adds end-of-life venting.

Round 1 PDF §4.1 cut-off: "flows below 1% of mass, energy and GWP": HFC-134a from the A/C is above 1 % of GWP
(GWP100 1,530, AR6), so it is in scope. GREET does not model vehicle refrigerant.

Assumptions register (MAC, numbered with N7):
  A-N7-10  Every car in the catalogue has an A/C charged with HFC-134a (all Indian cars sold today; no MAC
           directive in India; R-1234yf not counted). Same charge for every powertrain (the BEV heat-pump or
           battery-cooling loop is not added).
  A-N7-11  Charge m = 0.7 kg, "typical of small to medium-sized passenger cars" (Box 7.4; Table 7.9 range 0.5-1.5).
  A-N7-12  Developing-country emission factors (Table 7.9 note 2,3: "higher value for developing countries"):
           first fill k = 0.5 % of the charge, operation and servicing x = 20 % of the charge per year, the car
           topped up each year (Box 7.4, Equation 7.13), over the scenario lifetime.
  A-N7-13  At end of life the remaining charge is p = 1 - x = 80 % (Box 7.4: serviced the year before disposal).
           Informal dismantling recovers none (eta = 0: "no regulations or incentives ... very little will occur",
           Box 7.4; Table 7.9 note 4). Formal RVSF: the Motor Vehicles (Registration and Functions of Vehicle
           Scrapping Facility) Rules 2021 (G.S.R. 653(E), 23.09.2021) require gases to be drained and collected
           before scrapping (rule 10(xx)) with certified de-polluting equipment (rule 13(8)(b)), so recovery is
           practised; its efficiency is taken as eta = 50 %, the Table 7.9 maximum for MAC (hoses and the
           compressor oil keep part of the charge). Weighted by the formal share (A-N7-01).
  A-N7-14  Not sampled in the Monte Carlo (constant, like A-N7-02); the Table 7.9 low end (m 0.5 kg, x 10 %) is
           printed as the sensitivity bound.

Run:  python -m ingestion.etl.ipcc_mac
"""
from __future__ import annotations

import hashlib
import re
from functools import cache
from pathlib import Path

from ingestion.snapshot import snapshot

PDF = Path(__file__).resolve().parents[2] / "data" / "raw" / "eol" / "V3_7_Ch7_ODS_Substitutes.pdf"
SHA256 = "8bb3a9c3a1ce26774e1042987bcbdebebf2fbfd3eb4da7a8b4b24fbbe58cd7f0"
SOURCE_ID = "ipcc-2006-v3-ch7"

CHARGE_KG = 0.7            # m, A-N7-11
FIRST_FILL = 0.005         # k, A-N7-12
ANNUAL_RATE = 0.20         # x, A-N7-12
ETA_INFORMAL, ETA_FORMAL = 0.0, 0.5   # A-N7-13
LOW = {"charge_kg": 0.5, "annual_rate": 0.10}   # A-N7-14
RVSF = PDF.with_name("GSR 653(E) 23.09.2021 RVSF Rules 2021 (2).pdf")
RVSF_SHA256 = "221c2b232ea77e291249c260dc14a26b61aa01f28a2d93b440ca73c83e56d99c"
RVSF_SOURCE = "morth-rvsf-rules-2021"
RVSF_SPANS = {
    "drain_gases": "Vehicles shall not be scrapped until the fuel, oil, antifreeze, and other gases, fluids etc. are "
                   "drained and collected in certified standard containers.",
    "depollution": "Certified de-polluting equipment to ensure zero leakage of pollutants during draining of fuels or "
                   "fluids or gases and liquids",
}

SPANS = {
    "table_7_9_mac": "0.5 ≤ M ≤ 0.2 ≤ k ≤ 0 < η < Mobile A/C 9 ≤ d ≤ 16 10 ≤ x ≤ 205 rec,d 0 < p < 50 1.5 0.5 50",
    "developing_high": "2, 3 Lower value for developed countries and higher value for developing countries",
    "no_recovery": "4 The lower threshold (0%) highlights that there is no recovery in some countries.",
    "charge": "we assume a constant over time at an average m = 0.7 kg, which is typical of small to medium-sized "
              "passenger cars.",
    "first_fill": "The loss rate is often small, on the order of k = 0.5% or smaller.",
    "residual": "Assuming that the MAC is serviced the year before it is disposed, and that the annual emission rate is "
                "estimated, this is easily calculated as p = 1 – x.",
    "eta_zero": "from MACs disposed, then likely very little will occur. So, for this example, we assume that nrec = 0.",
}


class MacFormatError(RuntimeError):
    pass


@snapshot
@cache
def check() -> dict:
    """Verify the file and the quoted spans the MAC defaults rest on."""
    if hashlib.sha256(PDF.read_bytes()).hexdigest() != SHA256:
        raise MacFormatError(f"{PDF.name}: sha256 changed")
    import pdfplumber
    with pdfplumber.open(PDF) as pdf:
        t = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in pdf.pages[50:57]))   # pp. 7.51-7.57
    for k, s in SPANS.items():
        if s not in t:
            raise MacFormatError(f"IPCC 2006 V3 Ch7: quoted span for {k!r} not found")
    out = {k: {"source_id": SOURCE_ID, "quoted_span": s} for k, s in SPANS.items()}
    if hashlib.sha256(RVSF.read_bytes()).hexdigest() != RVSF_SHA256:
        raise MacFormatError(f"{RVSF.name}: sha256 changed")
    with pdfplumber.open(RVSF) as pdf:
        t = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in pdf.pages))
    for k, s in RVSF_SPANS.items():
        if s not in t:
            raise MacFormatError(f"RVSF Rules 2021: quoted span for {k!r} not found")
        out[k] = {"source_id": RVSF_SOURCE, "quoted_span": s}
    return out


def gwp() -> float:
    from ingestion.etl.catalogue import GWP_HFC134A
    return GWP_HFC134A


def use_kg(lifetime_years: float, charge_kg: float = CHARGE_KG, annual_rate: float = ANNUAL_RATE) -> float:
    """kg HFC-134a emitted from first fill to the end of the use phase (A-N7-12)."""
    check()
    return charge_kg * (FIRST_FILL + annual_rate * float(lifetime_years))


def eol_kg(formal_share: float, charge_kg: float = CHARGE_KG, annual_rate: float = ANNUAL_RATE) -> float:
    """kg HFC-134a vented at end of life (A-N7-13)."""
    check()
    eta = formal_share * ETA_FORMAL + (1 - formal_share) * ETA_INFORMAL
    return charge_kg * (1 - annual_rate) * (1 - eta)


def main() -> int:
    check()
    g = gwp()
    for label, kw in (("default", {}), ("Table 7.9 low end", LOW)):
        u, e = use_kg(15, **kw), eol_kg(0.13, **kw)
        print(f"{label}: use {u:.2f} kg ({u * g:,.0f} kg CO2e over 15 y), end of life {e:.2f} kg "
              f"({e * g:,.0f} kg CO2e at 13 % formal share)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
