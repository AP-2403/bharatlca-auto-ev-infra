"""ETL connector: GREET 2025 Rev1 GREET2 'Car' sheet -> vehicle BOM structure per powertrain (tier-3 proxy).

Round 1 PDF Table 5, Components: "Published BOMs of India-sold vehicles, ACMA, OEM disclosures (2);
GREET BOMs (3)". GREET gives the STRUCTURE (component shares of the glider mass and material composition
of each component, batteries, fluids) for the US mid-size car; ingestion/etl/vehicles_in.py scales it to
Indian compact cars and replaces it with Indian data wherever a tier-2 source exists.

GREET2 'Car' (selected passenger car, conventional materials):
  row 45        vehicle weight without battery and fluids (lb)           ICEV col 2, HEV col 4, EV col 8
  rows 78-85    component shares of that weight
  rows 130-235  material composition of each component
  rows 17, 19   lead-acid (12 V) and Li-ion battery weights (lb)
  rows 35-39    fluids (lb)
  rows 88-125   lifetime replacements (tyre sets, 12 V / traction batteries, fluid changes) and lifetime VMT
  rows 314-335  Li-ion pack composition by vehicle class and chemistry (EV: 150 miles = 34.9 kWh)
  row 346       Li-ion specific energy (Wh/kg pack)

Component map (contract enum, contracts/templates/bom.schema.json):
  Powertrain System, Transmission -> ice-powertrain (ICEV, HEV) / e-drive (EV)
  Traction Motor, Generator -> e-drive;  Electronic Controller -> electronics
  Chassis -> chassis, except its rubber -> tyres (GREET puts the 4 tyres, 20 lb each, in the chassis)
  Body (BIW, interior, exterior) -> body, except its glass -> glazing
  Li-ion -> battery-pack;  lead-acid -> other;  fluids -> fluids

Run:  python -m ingestion.etl.greet_car
"""
from __future__ import annotations

import re
from functools import cache

from ingestion.etl.greet import G2, GreetFormatError, _sheet
from ingestion.snapshot import snapshot

LB_KG = 0.45359237
COLS = {"ICEV": 2, "HEV": 4, "EV": 8}             # selected passenger car, conventional material
EV_PACK_GROUP = 26                                   # composition: 'EV: 150 miles' group starts at col 26
EV_SPEC_GROUP = 18                                   # specific energy: 'EV: 150 miles' group starts at col 18
CHEMS = ("LMO", "NMC111", "LFP", "NMC622", "NMC811", "NCA", "NMC532", "NMC95")

MATERIALS = {   # GREET material label (stripped, lower) -> BOM material_flow_id
    "steel": "steel", "stainless steel": "steel-stainless", "cast iron": "cast-iron",
    "aluminum sheet (automotive)": "aluminium-wrought", "aluminum extrusion (automotive)": "aluminium-wrought",
    "cast aluminum": "aluminium-cast", "copper/brass": "copper", "copper": "copper", "zinc": "zinc",
    "magnesium": "magnesium", "glass fiber-reinforced plastic": "gfrp", "glass": "glass-automotive",
    "carbon fiber-reinforced plastic": "cfrp", "average plastic": "plastic-average",
    "average plastics": "plastic-average", "rubber": "rubber", "others": "other",
    "platinum": "pgm", "palladium": "pgm", "rhodium": "pgm", "nickel": "nickel", "gold": "gold",
    "nd(dy)feb magnet": "ndfeb-magnet", "pet": "plastic-average", "pbt": "plastic-average",
    "nylon": "plastic-average", "polypropylene (pp)": "plastic-pp", "polyurethane": "plastic-average",
    "phenolic resin": "plastic-average", "epoxy resin": "plastic-average", "silicone": "plastic-average",
    "methacrylate ester resin": "plastic-average", "enamel": "other", "paint/varnish": "other",
    "mica": "other", "fiberglass": "other", "alumina": "other", "zinc oxide": "other", "carbon": "other",
    "silicon": "other", "pfsa": "other", "carbon paper": "other", "ptfe": "other",
    "carbon & pfsa suspension": "other",
}
PACK = {   # Li-ion pack composition label -> material_flow_id ('{chem}' filled in)
    "active material": "cathode-{chem}", "graphite/carbon": "graphite", "silicon": "other",
    "binder": "plastic-average", "copper": "copper", "aluminum sheet (automotive)": "aluminium-wrought",
    "cast aluminum": "aluminium-cast", "electrolyte: lipf6": "electrolyte",
    "electrolyte: ethylene carbonate": "electrolyte", "electrolyte: dimethyl carbonate": "electrolyte",
    "plastic: polypropylene": "plastic-pp", "plastic: polyethylene": "plastic-average",
    "plastic: polymer": "plastic-average", "plastic: polyethylene terephthalate": "plastic-average",
    "steel": "steel", "stainless steel": "steel-stainless", "rubber": "rubber",
    "thermal insulation": "other", "coolant: glycol": "coolant", "electronic parts": "electronics-board",
}
FLUIDS = ("engine-oil", "power-steering-fluid", "brake-fluid", "transmission-fluid", "coolant",
          "washer-fluid", "adhesives")
FLUID_ROWS = {"ICEV": 35, "HEV": 37, "EV": 39}


def _v(rows: list[list], r: int, c: int) -> float:
    """1-based row, 0-based col; blank -> 0."""
    x = rows[r - 1][c] if c < len(rows[r - 1]) else ""
    if x in ("", None):
        return 0.0
    if not isinstance(x, (int, float)):
        raise GreetFormatError(f"Car row {r} col {c}: {x!r}")
    return float(x)


def _label(rows: list[list], r: int) -> str:
    return str(rows[r - 1][1])


@cache
def _car() -> list[list]:
    c = _sheet(G2, "Car")
    checks = ((45, "Passenger Car"), (78, "Powertrain System"), (85, "Body"), (17, "Selected Passenger Car - Lead"),
              (19, "Selected Passenger Car - Li-Ion"), (130, "Body"), (346, "Specific energy"))
    for r, lab in checks:
        if lab.lower() not in _label(c, r).lower():
            raise GreetFormatError(f"Car row {r}: expected {lab!r}, found {_label(c, r)!r}")
    if str(c[313][EV_PACK_GROUP]) != "EV: 150 miles" or str(c[343][EV_SPEC_GROUP]) != "EV: 150 miles":
        raise GreetFormatError("Car: EV 150-mile battery columns moved")
    return c


def compositions(by_label: bool = False) -> dict[str, dict[str, dict[str, float]]]:
    """{GREET component: {powertrain: {material_flow_id: mass fraction}}} from rows 130-235.

    by_label=True keys the materials by GREET label (lower case) instead of material_flow_id."""
    c, out, comp = _car(), {}, None
    for r in range(130, 236):
        lab = _label(c, r)
        if not lab.strip():
            continue
        if not lab.startswith(" "):
            comp = lab.strip()
            out[comp] = {p: {} for p in COLS}
            continue
        key = lab.strip().lower()
        if key not in MATERIALS:
            raise GreetFormatError(f"Car row {r}: unmapped material {lab.strip()!r}")
        mat = key if by_label else MATERIALS[key]
        for p, col in COLS.items():
            m = out[comp][p]
            m[mat] = m.get(mat, 0.0) + _v(c, r, col)
    return out


def glider(powertrain: str) -> dict[str, float]:
    """Glider mass (kg, no battery, no fluids) and GREET component shares for one powertrain."""
    c, col = _car(), COLS[powertrain]
    shares = {_label(c, r).strip(): _v(c, r, col) for r in range(78, 86)}
    if abs(sum(shares.values()) - 1) > 1e-3:
        raise GreetFormatError(f"{powertrain}: component shares sum to {sum(shares.values()):.4f}")
    return {"mass_kg": _v(c, 45, col) * LB_KG, **shares}


def _w(label: str) -> str:
    return re.split(r"[\s:/]", label.strip())[0].lower()


def _component(greet_comp: str, powertrain: str) -> str:
    if greet_comp.startswith(("Powertrain System", "Transmission")):
        return "e-drive" if powertrain == "EV" else "ice-powertrain"
    if greet_comp.startswith(("Traction Motor", "Generator")):
        return "e-drive"
    if greet_comp.startswith("Electronic Controller"):
        return "electronics"
    if greet_comp.startswith("Chassis"):
        return "chassis"
    if greet_comp.startswith("Body"):
        return "body"
    raise GreetFormatError(f"no contract component for {greet_comp!r}")


def _glider_components(powertrain: str, by_label: bool = False) -> tuple[dict, dict, dict]:
    g, comps = glider(powertrain), compositions(by_label)
    comp_rows = {k: v for k, v in comps.items() if not k.startswith("Fuel Cell")}
    share_key = {k: next(s for s in g if s != "mass_kg" and _w(s) == _w(k)) for k in comp_rows}
    return g, comp_rows, share_key


def label_masses(powertrain: str) -> dict[str, float]:
    """Glider mass (kg) per GREET material label, e.g. 'aluminum sheet (automotive)'."""
    g, comp_rows, share_key = _glider_components(powertrain, by_label=True)
    out: dict[str, float] = {}
    for gc, by_pt in comp_rows.items():
        mass = g["mass_kg"] * g[share_key[gc]]
        for lab, f in by_pt[powertrain].items():
            out[lab] = out.get(lab, 0.0) + mass * f
    return out


def bom(powertrain: str) -> list[dict]:
    """GREET (US) BOM lines {component, material_flow_id, mass_kg, greet_component} without battery packs/fluids."""
    g, comp_rows, share_key = _glider_components(powertrain)
    lines = []
    for gc, by_pt in comp_rows.items():
        mass = g["mass_kg"] * g[share_key[gc]]
        if mass == 0:
            continue
        fr = by_pt[powertrain]
        if abs(sum(fr.values()) - 1) > 0.01:
            raise GreetFormatError(f"{powertrain} {gc}: composition sums to {sum(fr.values()):.3f}")
        for mat, f in fr.items():
            if f == 0:
                continue
            comp = _component(gc, powertrain)
            if comp == "chassis" and mat == "rubber":
                comp = "tyres"
            if comp == "body" and mat == "glass-automotive":
                comp = "glazing"
            lines.append({"component": comp, "material_flow_id": mat, "mass_kg": mass * f, "greet_component": gc})
    return lines


def batteries(powertrain: str) -> dict[str, float]:
    c, col = _car(), COLS[powertrain]
    return {"lead_acid_kg": _v(c, 17, col) * LB_KG, "li_ion_kg": _v(c, 19, col) * LB_KG}


def fluids(powertrain: str) -> dict[str, float]:
    c, r = _car(), FLUID_ROWS[powertrain]
    return {f: _v(c, r, 2 + i) * LB_KG for i, f in enumerate(FLUIDS)}


REPL_ROWS = {"ICEV": 113, "HEV": 114, "EV": 116}     # 4.3) battery replacements: Lead-Acid col 2, Li-Ion col 4
KM_PER_MILE = 1.609344


@snapshot
def replacements(powertrain: str) -> dict:
    """GREET2 'Car' lifetime replacements: {'lifetime_km', 'tyre_sets', 'lead_acid', 'li_ion', 'fluids': {fluid: n}}."""
    c = _car()
    for r, lab in ((87, "Tire Replacements"), (111, "Battery Replacements"), (119, "Fluids Replacements"),
                   (123, "Lifetime VMT")):
        if lab.lower() not in str(c[r - 1][0]).lower():
            raise GreetFormatError(f"Car row {r}: expected {lab!r}")
    row = REPL_ROWS[powertrain]
    if _label(c, row) != powertrain or str(c[111][4]) != "Li-Ion" or _label(c, 120) != "Engine Oil":
        raise GreetFormatError("Car: replacement table layout moved")
    return {"lifetime_km": _v(c, 125, COLS[powertrain]) * KM_PER_MILE, "tyre_sets": _v(c, 88, 1),
            "lead_acid": _v(c, row, 2), "li_ion": _v(c, row, 4),
            "fluids": {f: _v(c, 121, 1 + i) for i, f in enumerate(FLUIDS)}}


@snapshot
def pack(chem: str = "LFP", group: str = "EV", by_label: bool = False) -> dict:
    """Li-ion pack, EV (150-mile) or HEV group: {'wh_per_kg' (EV only), 'composition': {material_flow_id: fraction}}.

    by_label=True keys the composition by GREET label (lower case) instead of material_flow_id."""
    c = _car()
    i = CHEMS.index(chem)
    start = {"EV": EV_PACK_GROUP, "HEV": 2}[group]
    if str(c[313][start]) != {"EV": "EV: 150 miles", "HEV": "HEV"}[group]:
        raise GreetFormatError(f"Car: {group} pack columns moved")
    comp = {}
    for r in range(316, 336):
        key = _label(c, r).strip().lower()
        if not key:
            continue
        if key not in PACK:
            raise GreetFormatError(f"Car row {r}: unmapped pack material {key!r}")
        mat = key if by_label else PACK[key].format(chem=chem.lower())
        comp[mat] = comp.get(mat, 0.0) + _v(c, r, start + i)
    if abs(sum(comp.values()) - 1) > 0.01:
        raise GreetFormatError(f"{chem} pack composition sums to {sum(comp.values()):.3f}")
    wh = _v(c, 346, EV_SPEC_GROUP + i) if group == "EV" else None
    return {"wh_per_kg": wh, "composition": comp}


def main() -> int:
    for p in COLS:
        lines, g = bom(p), glider(p)
        by = {}
        for ln in lines:
            by[ln["component"]] = by.get(ln["component"], 0) + ln["mass_kg"]
        b = batteries(p)
        print(f"{p}: glider {g['mass_kg']:.0f} kg (lines sum {sum(by.values()):.0f}); "
              + ", ".join(f"{k} {v:.0f}" for k, v in sorted(by.items(), key=lambda kv: -kv[1]))
              + f"; Li-ion {b['li_ion_kg']:.0f} kg, 12 V {b['lead_acid_kg']:.1f} kg, fluids {sum(fluids(p).values()):.0f} kg")
    for ch in ("LFP", "NMC811"):
        pk = pack(ch)
        top = sorted(pk["composition"].items(), key=lambda kv: -kv[1])[:5]
        print(f"pack {ch}: {pk['wh_per_kg']:.0f} Wh/kg; " + ", ".join(f"{k} {v:.1%}" for k, v in top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
