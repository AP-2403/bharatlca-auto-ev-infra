"""PPAC Ready Reckoner FY 2025-26 parser (N2 activity data). Skipped without the raw PDF."""
import pytest

from ingestion.etl import cea_baseline, ppac

pytestmark = pytest.mark.skipif(not ppac.PDF.exists(), reason="PPAC raw PDF not in data/raw/ppac/")


def test_registered_file():
    assert cea_baseline.sha256(ppac.PDF) == ppac.SHA256


def test_feedstock_shares():
    fs = ppac.read_feedstock_shares().set_index(["esy", "feedstock"])["share"]
    assert fs[("2024-25", "maize")] == pytest.approx(0.479)
    assert fs[("2024-25", "fci_rice")] == pytest.approx(0.135)
    assert fs[("2025-26", "cane_juice")] == pytest.approx(0.269)
    assert fs.groupby(level="esy").sum().sub(1).abs().max() < 0.005


def test_blend_and_gas():
    assert ppac.read_blend() == {"2025-26": pytest.approx(0.1999), "2024-25": pytest.approx(0.1924)}
    g = ppac.read_gas_balance().set_index("fy")
    assert g.loc["2025-26", "lng_import_mmscm"] == 34427
    # PPAC's own 'import dependency of NG' chart: 54.4 / 48.4 / 43.9 / 47.1 / 50.1 / 50.1 %
    assert g["lng_share"].round(3).tolist() == [0.544, 0.484, 0.439, 0.471, 0.501, 0.501]
    assert ppac.read_cng_sales()["2025-26"] == 7770
