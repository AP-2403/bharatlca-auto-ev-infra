"""Gold-set labelling helper (N3): a local page that shows each gold page of each report beside its blank rows.

  python -m curation.label_tool build      render the gold pages (curation/gold/label/, git-ignored) and write
                                           curation/gold/label/index.html: open it in Chrome or Safari
  python -m curation.label_tool apply F    merge the CSV the page exports (F) into curation/gold/gold.csv

The page shows the report only, never a pipeline run: the labeller reads the value from the page (click a number on
the page image to copy its text exactly, or type it). A typed value that does not occur on the page is flagged as a
possible typo; nothing is suggested. Progress is kept in the browser (localStorage) until exported.

`apply` writes value_a, unit and note, and copies value_a into the adjudicated `value` when there is no second
labeller (value_b empty): a single-labelled set, which validation.report states as such. Only documents whose pages
are all marked done are applied, because a document enters the score once any row has a value (A-N3-09).
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

from curation.gold import FIELDS, GOLD, ROOT

OUT = ROOT / "curation" / "gold" / "label"
BATCH = ROOT / "curation" / "batch.csv"
NUM = re.compile(r"^[(\-–]?\d[\d,]*(?:\.\d+)?\)?[*#^@%]*$|^[(\-–]?\.\d+\)?$")
SCALE = 2.0

ROW_TEXT = {
    "energy_total": "Total energy consumed (A+B+C+D+E+F), or (A+B+C) in older formats",
    "energy_intensity_physical": "Energy intensity in terms of physical output",
    "scope1": "Total Scope 1 emissions",
    "scope2": "Total Scope 2 emissions",
    "ghg_intensity_physical": "Total Scope 1 and Scope 2 emission intensity in terms of physical output",
}


def _num(s: str) -> float | None:
    # a leading dash is a separator ("Aluminium (tCO2e/MT) –19.20"), never a sign: none of the quantities is negative
    t = s.strip().rstrip("*#^@%").lstrip("-–—").replace(",", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def build() -> int:
    import pdfplumber
    import pypdfium2 as pdfium

    batch = list(csv.DictReader(io.StringIO(BATCH.read_text())))
    paths = {r["source_id"]: ROOT / r["path"] for r in batch}
    rel = {r["source_id"]: "../../../" + r["path"] for r in batch}  # from curation/gold/label/index.html
    rows = list(csv.DictReader(io.StringIO(GOLD.read_text())))
    (OUT / "pages").mkdir(parents=True, exist_ok=True)
    pages: dict[tuple[str, int], dict] = {}
    for r in rows:
        key = (r["source_id"], int(r["page"]))
        pages.setdefault(key, {"source_id": key[0], "page": key[1], "doc_sha256": r["doc_sha256"],
                               "pdf": rel[key[0]], "rows": []})
        pages[key]["rows"].append({k: r[k] for k in ("quantity", "period")})
    by_src: dict[str, list[int]] = {}
    for s, p in pages:
        by_src.setdefault(s, []).append(p)
    for s, ps in sorted(by_src.items()):
        pdf, plumb = pdfium.PdfDocument(str(paths[s])), pdfplumber.open(paths[s])
        for p in sorted(ps):
            img = OUT / "pages" / f"{s}_p{p}.png"
            if not img.exists():
                pdf[p - 1].render(scale=SCALE).to_pil().save(img, optimize=True)
            pg = plumb.pages[p - 1]
            # the image is the crop box (pdfium); pdfplumber measures from the media box top-left
            cl, cb, cr, ct = pdf[p - 1].get_cropbox()
            ox, oy = cl, float(pg.height) - ct
            w, h = cr - cl, ct - cb
            words = []
            for wd in pg.extract_words(keep_blank_chars=False, use_text_flow=False):
                n = _num(wd["text"]) if NUM.match(wd["text"]) else None
                words.append([round((wd["x0"] - ox) / w * 100, 3), round((wd["top"] - oy) / h * 100, 3),
                              round((wd["x1"] - wd["x0"]) / w * 100, 3), round((wd["bottom"] - wd["top"]) / h * 100, 3),
                              wd["text"], n])
            pages[(s, p)].update(img=f"pages/{img.name}", words=words, ratio=h / w)
            pg.close()
        plumb.close()
        pdf.close()
        print(f"{s}: {len(ps)} page(s)", file=sys.stderr)
    data = {"rows_text": ROW_TEXT, "pages": [pages[k] for k in sorted(pages)]}
    (OUT / "data.js").write_text("window.LABEL = " + json.dumps(data) + ";\n")
    (OUT / "index.html").write_text((Path(__file__).parent / "label_tool.html").read_text())
    print(f"{len(rows)} rows on {len(pages)} pages -> {(OUT / 'index.html').relative_to(ROOT)}")
    return 0


def apply(src: Path) -> int:
    got = {(r["doc_sha256"], r["page"], r["quantity"], r["period"]): r
           for r in csv.DictReader(io.StringIO(src.read_text()))}
    rows = list(csv.DictReader(io.StringIO(GOLD.read_text())))
    done: dict[str, bool] = {}
    for r in rows:
        g = got.get((r["doc_sha256"], r["page"], r["quantity"], r["period"]))
        done[r["source_id"]] = done.get(r["source_id"], True) and bool(g and g.get("labelled") == "1")
    n = 0
    for r in rows:
        if not done[r["source_id"]]:
            continue
        g = got[(r["doc_sha256"], r["page"], r["quantity"], r["period"])]
        r["value_a"], r["unit"], r["note"] = g["value_a"], g["unit"], g["note"]
        r["value"] = r["value_a"] if not r["value_b"] else r["value"]
        n += 1
    with open(GOLD, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    ok = sorted(s for s, d in done.items() if d)
    todo = sorted(s for s, d in done.items() if not d)
    filled = sum(1 for r in rows if r["value"])
    print(f"applied {n} rows from {len(ok)} documents; {filled} values filled in gold.csv")
    if todo:
        print(f"not applied (pages not all marked done): {', '.join(todo)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    a = (argv if argv is not None else sys.argv[1:])
    if a[:1] == ["build"]:
        return build()
    if a[:1] == ["apply"] and len(a) == 2:
        return apply(Path(a[1]))
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
