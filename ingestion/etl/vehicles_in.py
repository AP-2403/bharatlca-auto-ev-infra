"""ETL connector: Indian compact-car specifications from OEM disclosures (Round 1 PDF Table 5, components tier 2).

CS-A (PDF §4.6): compact car as petrol-E20, CNG, strong hybrid and BEV. All four from the compact sedan class,
as ICCT (Anup & Suman 2025, p. 23) recommends comparing powertrains within one weight class:

  petrol-E20, CNG   Maruti Suzuki Dzire (2024)   data/raw/vehicles/Dzire_brochure_Vertical.pdf, spec sheet p. 5
  BEV               Tata Tigor EV                 tigor-ev-brochure.pdf p. 24-25 + owner's manual Rev04 Mar 2024 p. 234-235 (kerb, usable kWh)
  strong-hybrid     Honda City e:HEV              New Honda City_1Dec26.pdf p. 30 (only strong-hybrid sedan in India)

Fuel efficiency in brochures is "as certified by test agency under Rule 115 of CMVR 1989" = MIDC type approval.

Assumptions register:
  A-V-01  Base (MT) variant; kerb mass = midpoint of the brochure range.
  A-V-02  CNG kit mass = kerb(CNG) - kerb(petrol) (cylinder 55 L water capacity, valves, regulator, piping),
          modelled as steel (Type-1 cylinder) in the 'other' component.
  A-V-03  MIDC values are type-approval values; real-world factors are applied in the use phase (ICCT 1.3
          ICE / 1.6 BEV, Table 8 of the ICCT review), not here.
  A-V-04  BEV wall-socket energy (contract field 'lab_energy', AIS-039) is not published; estimated as
          ICCT/Bieker (2021, App. A.2) do: usable capacity / ARAI (MIDC) range / 0.85 charging efficiency.
          Tigor EV: owner's manual 'Lithium-ion 75 Ah (24 kWh)', drivetrain 345 V -> 75 Ah x 345 V = 25.9 kWh
          = brochure 26 kWh (gross, used for pack mass); 24 kWh taken as usable.
  A-V-05  City e:HEV battery capacity is not in the brochure (172.8 V nominal only); 0.75 kWh = midpoint of
          the 0.7-0.8 kWh that ICCT (Anup & Suman 2025, p. 21, Segment Y data) reports for this model.
  A-V-06  City e:HEV is a mid-size sedan (4.59 m, 1,294 kg) while Dzire/Tigor are sub-4 m; the City i-VTEC
          petrol (1,123-1,168 kg, 17.77 km/l MT) is kept as the matched-pair reference for the hybrid.

Run:  python -m ingestion.etl.vehicles_in
"""
from __future__ import annotations

import re
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "vehicles"
DZIRE = RAW / "Dzire_brochure_Vertical.pdf"
DZIRE_SHA256 = "18d02a096869c6643d9dac38da32179ae6d102072bfbd32ce9e3e0809a2fe418"
DZIRE_SOURCE = "msil-dzire-brochure-2024"
TIGOR = RAW / "tigor-ev-brochure.pdf"
TIGOR_SHA256 = "3e97bc5c4bfb11c0c0521f9eb122c02bf4b5e7cf80b82da75e6b9331e32921c4"
TIGOR_SOURCE = "tml-tigor-ev-brochure-2023"
TIGOR_MANUAL = RAW / "tigor-ev-owner-manual.pdf"
TIGOR_MANUAL_SHA256 = "bfce455ea1c2c7cdf2eedb3b4d1b7cc56843461855f30c0047ad2d97bc1f53c1"
TIGOR_MANUAL_SOURCE = "tml-tigor-ev-owner-manual-2024"
CITY = RAW / "New Honda City_1Dec26.pdf"
CITY_SHA256 = "e0435a4f25a61c61f354737fe388835215de52c2990351729e9b3f7854bceb9c"
CITY_SOURCE = "hcil-city-brochure-2026"
ICCT_REVIEW_SOURCE = "icct-india-lca-2025"
CHARGING_EFF = 0.85            # A-V-04 (ICCT / Bieker 2021)
CITY_EHEV_KWH = (0.7, 0.8)     # A-V-05


class SpecFormatError(RuntimeError):
    pass


@cache
def _text(path: Path, page: int) -> str:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return pdf.pages[page - 1].extract_text() or ""


def _mid(lo: str, hi: str) -> float:
    return (float(lo) + float(hi)) / 2


def dzire() -> dict[str, dict]:
    """Petrol and CNG Dzire: kerb mass (kg), MIDC fuel use per km, quoted spans (spec sheet p. 5)."""
    t = _text(DZIRE, 5)
    kerb = re.search(r"Kerb Weight \(kg\) (\d{3,4})-(\d{3,4}) (\d{3,4})-(\d{3,4})", t)
    fe = re.search(r"([\d.]+) km/l \(MT\) & ([\d.]+) km/l \(AMT\) ([\d.]+) km/kg \(MT\) & ([\d.]+) km/kg \(AMT\)", t)
    if not (kerb and fe and "SPECIFICATION SHEET PETROL CNG" in t):
        raise SpecFormatError("Dzire spec sheet layout changed")
    common = {"source_id": DZIRE_SOURCE, "page": "5", "table_ref": "Technical specifications"}
    return {
        "petrol-E20": {"id": "compact-dzire-petrol", "name": "Maruti Suzuki Dzire 1.2 petrol MT (2024)",
                       "kerb_mass_kg": _mid(kerb.group(1), kerb.group(2)),
                       "lab_energy": 1 / float(fe.group(1)), "lab_energy_unit": "L/km",
                       "quoted_span": f"Kerb Weight (kg) {kerb.group(1)}-{kerb.group(2)}; {fe.group(1)} km/l (MT)", **common},
        "CNG": {"id": "compact-dzire-cng", "name": "Maruti Suzuki Dzire 1.2 S-CNG MT (2024)",
                "kerb_mass_kg": _mid(kerb.group(3), kerb.group(4)),
                "lab_energy": 1 / float(fe.group(3)), "lab_energy_unit": "kg/km",
                "quoted_span": f"Kerb Weight (kg) {kerb.group(3)}-{kerb.group(4)}; {fe.group(3)} km/kg (MT)", **common},
    }


def tigor_ev() -> dict:
    """Tata Tigor EV: battery kWh and ARAI range (p. 24-25); kerb mass from the owner's manual (see kerb())."""
    t = _text(TIGOR, 24) + "\n" + _text(TIGOR, 25)
    bat = re.search(r"Battery Pack (\d+(?:\.\d+)?) kWh", t)
    rng = re.search(r"ARAI Certified Full Charge Range \(km\) (\d+)", t)
    if not (bat and rng):
        raise SpecFormatError("Tigor EV spec layout changed")
    kwh, km = float(bat.group(1)), float(rng.group(1))
    m = _text(TIGOR_MANUAL, 234) + "\n" + _text(TIGOR_MANUAL, 235)
    usable = re.search(r"HV Battery Lithium-ion (\d+) Ah \((\d+) kWh\)", m)
    volt = re.search(r"Drivetrain (\d+)V", m)
    kerb = re.search(r"Kerb weight \(Unladen\) (\d{3,4}) - (\d{3,4})", m)
    if not (usable and volt and kerb):
        raise SpecFormatError("Tigor EV owner's manual layout changed")
    if abs(float(usable.group(1)) * float(volt.group(1)) / 1000 / kwh - 1) > 0.02:
        raise SpecFormatError("Tigor EV: Ah x V does not match the brochure kWh")
    use_kwh = float(usable.group(2))
    return {"id": "compact-tigor-bev", "name": "Tata Tigor EV 26 kWh (2023)", "battery_kwh": kwh,
            "usable_kwh": use_kwh, "range_km": km, "kerb_mass_kg": _mid(kerb.group(1), kerb.group(2)),
            "lab_energy": use_kwh / km / CHARGING_EFF, "lab_energy_unit": "kWh/km",
            "source_id": TIGOR_SOURCE, "page": "24-25", "table_ref": "Technical Specifications",
            "quoted_span": f"Battery Pack {bat.group(1)} kWh; ARAI Certified Full Charge Range (km) {rng.group(1)}",
            "kerb_provenance": {"source_id": TIGOR_MANUAL_SOURCE, "page": "235 (printed 226)",
                                "table_ref": "Technical information: Weight",
                                "quoted_span": f"Kerb weight (Unladen) {kerb.group(1)} - {kerb.group(2)}; "
                                               f"HV Battery Lithium-ion {usable.group(1)} Ah ({usable.group(2)} kWh)"}}


def city() -> dict[str, dict]:
    """Honda City e:HEV and i-VTEC petrol (matched pair, A-V-06): kerb mass, MIDC km/L (p. 30)."""
    t = _text(CITY, 30)
    fe = re.search(r"Fuel Efficiency\* \(km/L\) ([\d.]+) ([\d.]+) \(MT\)", t)
    kerb = re.search(r"Kerb Weight \(kg\) (\d) (\d{3}) (\d) (\d{3}) - (\d) (\d{3}) \(MT\)", t)
    if not (fe and kerb and "Strong Hybrid Electric Vehicle" in t):
        raise SpecFormatError("City spec layout changed")
    common = {"source_id": CITY_SOURCE, "page": "30", "table_ref": "Specifications"}
    k = [float(kerb.group(i) + kerb.group(i + 1)) for i in (1, 3, 5)]
    return {
        "strong-hybrid": {"id": "compact-city-ehev", "name": "Honda City e:HEV (2026)", "kerb_mass_kg": k[0],
                          "lab_energy": 1 / float(fe.group(1)), "lab_energy_unit": "L/km",
                          "battery_kwh": sum(CITY_EHEV_KWH) / 2,
                          "quoted_span": f"Kerb Weight (kg) {k[0]:,.0f}; Fuel Efficiency {fe.group(1)} km/L", **common},
        "petrol-ref": {"id": "compact-city-petrol", "name": "Honda City i-VTEC petrol MT (2026)",
                       "kerb_mass_kg": (k[1] + k[2]) / 2, "lab_energy": 1 / float(fe.group(2)), "lab_energy_unit": "L/km",
                       "quoted_span": f"Kerb Weight (kg) {k[1]:,.0f} - {k[2]:,.0f} (MT); {fe.group(2)} (MT) km/L", **common},
    }


def main() -> int:
    from ingestion.etl.cea_baseline import sha256

    print(f"{DZIRE.name}: sha256 {'OK' if sha256(DZIRE) == DZIRE_SHA256 else 'CHANGED'}")
    d = dzire()
    for pt, v in d.items():
        print(f"{pt:11s} {v['name']}: kerb {v['kerb_mass_kg']:.0f} kg, MIDC {v['lab_energy'] * 100:.2f} "
              f"{v['lab_energy_unit'].split('/')[0]}/100 km")
    print(f"CNG kit (A-V-02): {d['CNG']['kerb_mass_kg'] - d['petrol-E20']['kerb_mass_kg']:.0f} kg")
    for path, h in ((TIGOR, TIGOR_SHA256), (TIGOR_MANUAL, TIGOR_MANUAL_SHA256), (CITY, CITY_SHA256)):
        print(f"{path.name}: sha256 {'OK' if sha256(path) == h else 'CHANGED'}")
    tg = tigor_ev()
    print(f"BEV         {tg['name']}: kerb {tg['kerb_mass_kg']:.0f} kg, {tg['battery_kwh']:.0f} kWh gross / "
          f"{tg['usable_kwh']:.0f} usable, ARAI {tg['range_km']:.0f} km -> "
          f"{tg['lab_energy'] * 100:.1f} kWh/100 km at the wall (A-V-04)")
    for pt, v in city().items():
        print(f"{pt:11s} {v['name']}: kerb {v['kerb_mass_kg']:.0f} kg, MIDC {v['lab_energy'] * 100:.2f} L/100 km"
              + (f", battery {v['battery_kwh']} kWh (A-V-05)" if "battery_kwh" in v else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
