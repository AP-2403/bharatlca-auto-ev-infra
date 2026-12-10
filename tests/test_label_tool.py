import csv
import io

from curation import label_tool
from curation.gold import FIELDS


def _gold(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)


def test_num_parses_indian_grouping_and_brackets():
    assert label_tool._num("20,94,047.98") == 2094047.98
    assert label_tool._num("(1,234)") == -1234
    assert label_tool._num("16.43*") == 16.43
    assert label_tool._num("–19.20") == 19.20
    assert label_tool._num("GJ") is None


def test_apply_only_documents_fully_done(tmp_path, monkeypatch):
    base = {k: "" for k in FIELDS}
    rows = [dict(base, doc_sha256="d1", source_id="a", page="5", quantity="scope1", period=p) for p in ("2025-26", "2024-25")]
    rows += [dict(base, doc_sha256="d2", source_id="b", page="7", quantity="scope1", period=p) for p in ("2025-26", "2024-25")]
    gold = tmp_path / "gold.csv"
    _gold(gold, rows)
    monkeypatch.setattr(label_tool, "GOLD", gold)
    exp = tmp_path / "gold_labels.csv"
    with open(exp, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS + ["labelled"])
        w.writeheader()
        w.writerow(dict(rows[0], unit="tCO2e", value_a="100", labelled="1"))
        w.writerow(dict(rows[1], unit="tCO2e", value_a="", labelled="1"))
        w.writerow(dict(rows[2], value_a="5", labelled="0"))
        w.writerow(dict(rows[3], labelled="0"))
    label_tool.apply(exp)
    out = list(csv.DictReader(io.StringIO(gold.read_text())))
    assert [(r["value_a"], r["value"], r["unit"]) for r in out[:2]] == [("100", "100", "tCO2e"), ("", "", "tCO2e")]
    assert all(r["value_a"] == "" and r["value"] == "" for r in out[2:])
