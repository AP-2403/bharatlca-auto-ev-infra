"""CCTS GEI target rules parser (N6 / materials calibration). Skipped without the raw PDFs."""
import pytest

from ingestion.etl import ccts, cea_baseline

HAVE = all((ccts.RAW / n).exists() for n in ccts.DOCS)
pytestmark = pytest.mark.skipif(not HAVE, reason="CCTS PDFs not in data/raw/materials/")


@pytest.fixture(scope="module")
def df():
    return ccts.read_all()


def test_registered_files():
    for n, (_, _, h) in ccts.DOCS.items():
        assert cea_baseline.sha256(ccts.RAW / n) == h


def test_counts_and_known_rows(df):
    s = df.groupby(["sector", "subsector", "status"]).size()
    assert s[("aluminium", "smelter", "notified")] == 8
    assert s[("aluminium", "refinery", "notified")] == 5
    assert s[("iron_steel", "iron_steel", "draft")] == 253
    v = df.set_index("reg_prefix")
    assert v.loc["ALMOE001", "gei_2023_24"] == pytest.approx(13.8878)     # Vedanta Jharsuguda smelter II
    assert v.loc["INSOE0006", "output_t"] == 10703390                      # Tata Steel Jamshedpur


def test_totals_match_national_production(df):
    sm = ccts.summary(df)
    assert sm.loc[("aluminium", "smelter", "notified"), "output_mt"] == pytest.approx(4.21, abs=0.01)
    assert sm.loc[("iron_steel", "iron_steel", "draft"), "output_mt"] == pytest.approx(145.65, abs=0.01)
    assert 15 < sm.loc[("aluminium", "smelter", "notified"), "gei_wmean"] < 18
    assert 2.2 < sm.loc[("iron_steel", "iron_steel", "draft"), "gei_wmean"] < 2.6
