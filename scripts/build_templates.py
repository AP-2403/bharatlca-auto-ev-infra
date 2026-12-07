"""Generate the Excel data-entry templates from the frozen JSON Schemas (PDF §5 step 1).

    python -m scripts.build_templates   ->  contracts/templates/*.xlsx

One sheet per table in the schema, one column per field, required columns marked '*',
plus a README sheet. The xlsx -> JSON converter (Contribute page) reads the same layout.
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

T = Path(__file__).resolve().parent.parent / "contracts" / "templates"
REQ_FILL = PatternFill("solid", fgColor="FFE699")

PROCESS_SHEETS = {
    "sources": ("source", None),
    "flows": ("flow", None),
    "processes": ("process", ["exchanges"]),
    "exchanges": ("exchange", ["pedigree", "provenance"]),
}
EXTRA_EXCHANGE_COLS = [
    ("process_id*", "process this exchange belongs to"),
    ("dqi_reliability*", "1-5"), ("dqi_completeness*", "1-5"), ("dqi_temporal*", "1-5"),
    ("dqi_geographic*", "1-5"), ("dqi_technological*", "1-5"),
    ("source_id*", "provenance: source id"), ("page", "provenance"), ("table_ref", "provenance"),
    ("quoted_span", "provenance: verbatim text"),
]


def _cols(defn: dict, skip: list[str] | None) -> list[tuple[str, str]]:
    req = set(defn.get("required", []))
    out = []
    for k, v in defn["properties"].items():
        if skip and k in skip:
            continue
        desc = v.get("description", "") or (", ".join(map(str, v["enum"])) if "enum" in v else "")
        out.append((k + ("*" if k in req else ""), desc))
    return out


def _sheet(wb: Workbook, title: str, cols: list[tuple[str, str]]) -> None:
    ws = wb.create_sheet(title)
    for i, (name, desc) in enumerate(cols, 1):
        c = ws.cell(row=1, column=i, value=name)
        c.font = Font(bold=True)
        if name.endswith("*"):
            c.fill = REQ_FILL
        ws.cell(row=2, column=i, value=desc).font = Font(italic=True, color="808080")
        ws.column_dimensions[c.column_letter].width = max(14, len(name) + 2)


def build_process() -> Path:
    schema = json.loads((T / "process.schema.json").read_text())
    wb = Workbook()
    readme = wb.active
    readme.title = "README"
    for i, line in enumerate([
        "BharatLCA-Auto process data template v1.0 (frozen contract)",
        "Columns marked * are required (yellow). Row 2 is help text; enter data from row 3.",
        "Every exchange needs a pedigree score (1 best - 5 worst) and a source_id from the 'sources' sheet.",
        "Units: any common unit (t, MWh, g, MJ ...) - converted on upload. Mark synthetic values is_synthetic = TRUE.",
        "Submit on the Contribute page or: python -m ingestion.templates_loader file.json",
    ], 1):
        readme.cell(row=i, column=1, value=line)
    for sheet, (defn, skip) in PROCESS_SHEETS.items():
        cols = _cols(schema["$defs"][defn], skip)
        if sheet == "exchanges":
            cols = EXTRA_EXCHANGE_COLS[:1] + cols + EXTRA_EXCHANGE_COLS[1:]
        _sheet(wb, sheet, cols)
    out = T / "process_template.xlsx"
    wb.save(out)
    return out


def build_bom() -> Path:
    schema = json.loads((T / "bom.schema.json").read_text())
    wb = Workbook()
    wb.active.title = "README"
    wb.active["A1"] = "BharatLCA-Auto vehicle + BOM template v1.0. Columns marked * are required."
    _sheet(wb, "vehicle", _cols(schema["properties"]["vehicle"], ["provenance"]) + [("source_id*", "provenance")])
    _sheet(wb, "bom", _cols(schema["properties"]["bom"]["items"], ["provenance"])
           + [("source_id*", "provenance"), ("page", "provenance"), ("quoted_span", "provenance")])
    out = T / "bom_template.xlsx"
    wb.save(out)
    return out


def build_grid() -> Path:
    schema = json.loads((T / "grid.schema.json").read_text())
    wb = Workbook()
    wb.active.title = "README"
    wb.active["A1"] = "BharatLCA-Auto grid layer template v1.0 (N1). Columns marked * are required."
    wb.active["A2"] = "Enter the registered source id of all rows in B3."
    wb.active["A3"] = "source_id"
    for sheet in ("state_year", "tod_profile", "charging_profile"):
        _sheet(wb, sheet, _cols(schema["properties"][sheet]["items"], None))
    out = T / "grid_template.xlsx"
    wb.save(out)
    return out


if __name__ == "__main__":
    for p in (build_process(), build_bom(), build_grid()):
        print("wrote", p.relative_to(T.parent.parent))
