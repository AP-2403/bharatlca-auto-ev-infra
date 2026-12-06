"""CEA CO2 Baseline Database v22 connector (N1 input).

Needs the raw file in data/raw/cea/ (git-ignored, versioned with DVC); skipped otherwise.
"""
import pytest

from ingestion.etl import cea_baseline as cea

pytestmark = pytest.mark.skipif(not cea.RAW.exists(), reason="CEA v22 workbook not in data/raw/cea/")


@pytest.fixture(scope="module")
def data():
    return cea.read_stations(), cea.read_national()


def test_file_is_registered_version():
    assert cea.sha256(cea.RAW) == cea.SHA256


def test_every_station_has_a_known_state(data):
    st, _ = data
    assert st["state_code"].notna().all()
    # CEA spells Odisha two ways; both must land on one ISO code
    assert set(st.loc[st["state_raw"].isin(["ORISSA", "ODISHA"]), "state_code"]) == {"IN-OD"}
    assert set(st.loc[st["state_raw"].str.upper().str.startswith("HIMACHAL"), "state_code"]) == {"IN-HP"}


def test_official_fy2025_26_value(data):
    _, nat = data
    assert nat.loc[nat["fy"] == "2025-26", "ef_official"].item() == pytest.approx(0.675, abs=5e-4)  # guide Table S


@pytest.mark.parametrize("fy", ["2017-18", "2019-20", "2021-22", "2023-24", "2024-25", "2025-26"])
def test_rebuild_national_average_within_1pct(data, fy):
    # PDF §6.1 Week 2 exit test
    st, nat = data
    assert cea.national_check(st, nat, fy).rel_error <= 0.01


def test_hydro_and_nuclear_have_zero_direct_co2(data):
    st, _ = data
    assert st.loc[st["type"].isin(["HYDRO", "NUCLEAR"]), "co2_t"].sum() == 0
