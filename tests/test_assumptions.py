"""The assumptions register (docs/) is generated from the docstrings: ids unique, file up to date."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_register_up_to_date():
    spec = importlib.util.spec_from_file_location("build_assumptions", ROOT / "scripts" / "build_assumptions.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--check"]) == 0
    ids = [e["id"] for e in mod.entries()]
    assert len(ids) == len(set(ids)) and len(ids) >= 120
