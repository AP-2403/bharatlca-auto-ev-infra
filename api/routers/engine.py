"""The calculator: vehicles, one assessment, comparisons, insights, the state map, battery cases, grid factors and
supplier footprints (api/service.py runs the engine). Bodies are checked here first, so a wrong value gets a
plain answer naming the field ("fields": [{path, message}]) instead of whatever the engine would say about it."""
from __future__ import annotations

import logging
import math
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse

from api import messages, service
from engine.vehicle import MAX_OVERRIDES

router = APIRouter()
log = logging.getLogger("bharatlca.api")


def _call(fn, *a, **k):
    """Engine errors -> contract responses: unknown id 404, invalid input 422, model not built yet 501, a
    precomputed result not there yet 503. The engine's words are said the API's way (api/messages.py engine());
    Python's own words never reach the visitor and are logged instead."""
    try:
        return fn(*a, **k)
    except service.NotFound as e:
        raise HTTPException(404, messages.engine(e.args[0] if e.args else "")) from e
    except service.NotReady as e:
        raise HTTPException(503, {"detail": str(e), "code": "not_ready"}) from e
    except NotImplementedError as e:
        raise HTTPException(501, messages.engine(e.args[0] if e.args else "")) from e
    except (ValueError, KeyError, TypeError) as e:
        text = messages.engine(e.args[0] if e.args else "")
        if text == messages.INVALID:
            log.info("engine input refused: %r", e)
        raise HTTPException(422, {"detail": text, "code": "invalid_input"}) from e


def _large(fn, *a, **k):
    """_call for the largest calculations (compare, insights, map, battery): memory goes back afterwards."""
    try:
        return _call(fn, *a, **k)
    finally:
        service.release_memory()


def _refuse(detail: str, fields: list[dict] | None = None):
    raise HTTPException(422, {"detail": detail, "code": "invalid_input", "fields": fields or None})


# ---------------------------------------------------------------- checks of the request bodies
_TEXT = ("state", "grid_scenario", "grid_basis", "charging_profile", "e20_feedstock", "cng_source", "eol_mode",
         "cell_origin", "functional_unit")
_NUMBERS = {"lifetime_km": (1, 5_000_000), "real_world_factor": (0.01, 100), "recycled_content": (0, 1)}
_WHOLE = {"purchase_year": (1990, 2100), "lifetime_years": (1, 60)}
_FLAGS = ("include_luc", "io_closure")


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def scenario_problems(sc: Any, at: str = "scenario") -> list[dict]:
    """Field messages for the obvious mistakes in a scenario: a missing state or year, text where a number belongs,
    a number out of its range. Choices (which states, which profiles) are left to the engine."""
    if not isinstance(sc, dict):
        return [{"path": at, "message": "Fill in the scenario."}]
    out = []
    for k in ("state", "purchase_year"):
        if sc.get(k) is None:
            out.append({"path": f"{at}.{k}", "message": "This value is required."})
    for k in _TEXT:
        if sc.get(k) is not None and not isinstance(sc[k], str):
            out.append({"path": f"{at}.{k}", "message": "Choose one of the listed options."})
    for k, (lo, hi) in _WHOLE.items():
        v = sc.get(k)
        if v is None:
            continue
        if not _is_number(v) or v != int(v):
            out.append({"path": f"{at}.{k}", "message": "Enter a whole number."})
        elif not lo <= v <= hi:
            out.append({"path": f"{at}.{k}", "message": f"Enter a number from {lo} to {hi}."})
    for k, (lo, hi) in _NUMBERS.items():
        v = sc.get(k)
        if v is None:
            continue
        if not _is_number(v):
            out.append({"path": f"{at}.{k}", "message": "Enter a number."})
        elif not lo <= v <= hi:
            out.append({"path": f"{at}.{k}", "message": f"Enter a number from {lo} to {hi}."})
    for k in _FLAGS:
        if sc.get(k) is not None and not isinstance(sc[k], bool):
            out.append({"path": f"{at}.{k}", "message": "Enter true or false."})
    return out


def _runs_problems(body: dict) -> list[dict]:
    out = []
    n = body.get("n_runs")
    if n is not None and (not _is_number(n) or n != int(n) or not 1 <= n <= 10_000):
        out.append({"path": "n_runs", "message": "Enter a whole number from 1 to 10,000."})
    seed = body.get("seed")
    if seed is not None and (not _is_number(seed) or seed != int(seed) or seed < 0):
        out.append({"path": "seed", "message": "Enter a whole number of 0 or more."})
    return out


def _alternatives(body: dict) -> list[dict]:
    alts = body.get("alternatives")
    if not isinstance(alts, list) or not all(isinstance(a, dict) and {"label", "vehicle_id", "scenario"} <= a.keys()
                                             for a in alts):
        _refuse(messages.ALTERNATIVES, [{"path": "alternatives", "message": "Send a list of alternatives."}])
    if not 2 <= len(alts) <= 4:
        _refuse(messages.ALTERNATIVES, [{"path": "alternatives", "message": "Send two to four alternatives."}])
    problems = []
    for i, a in enumerate(alts):
        if not isinstance(a["label"], str) or not a["label"].strip():
            problems.append({"path": f"alternatives.{i}.label", "message": "Enter a label."})
        if not isinstance(a["vehicle_id"], str):
            problems.append({"path": f"alternatives.{i}.vehicle_id", "message": "Choose a vehicle."})
        problems += scenario_problems(a["scenario"], f"alternatives.{i}.scenario")
    problems += _runs_problems(body)
    if problems:
        _refuse(messages.INVALID, problems)
    return alts


# ---------------------------------------------------------------- routes
@router.get("/vehicles")
def vehicles(case: str = "CS-A"):
    """The vehicles of one case study; an unknown case study is refused (422), never an empty list."""
    cases = {"all", *(service.case_of(v) for v in _call(service._model)[2].values())}
    if case not in cases:
        _refuse("Choose a case study from the list.",
                [{"path": "case", "message": "Choose one of: " + ", ".join(sorted(cases)) + "."}])
    return _call(service.vehicles, case)


@router.get("/vehicles/{vehicle_id}")
def vehicle(vehicle_id: str):
    return _call(service.vehicle, vehicle_id)


@router.get("/materials")
def materials():
    """The materials a build-your-own vehicle may use (A-V-14), those already in a bill of materials first."""
    return _call(service.materials)


def _override_problems(body: dict) -> list[dict]:
    """The shape of `bom_overrides` (a list of {component, material, mass_kg}); what the changes mean for the car
    (known names, one cathode chemistry, at most 30% of kerb mass) is the engine's to check (engine/vehicle.build).
    Anything that is not a list is refused, never ignored; an empty list is the catalogue car."""
    ov = body.get("bom_overrides")
    if ov is None:
        return []
    if not isinstance(ov, list):
        return [{"path": "bom_overrides", "message": "Send the changes as a list."}]
    if len(ov) > MAX_OVERRIDES:
        return [{"path": "bom_overrides", "message": f"Change at most {MAX_OVERRIDES} materials at a time."}]
    out = []
    for i, o in enumerate(ov):
        if not isinstance(o, dict):
            out.append({"path": f"bom_overrides.{i}", "message": "Give a component, a material and a mass in kg."})
            continue
        for k, word in (("component", "component"), ("material", "material")):
            if not isinstance(o.get(k), str) or not o[k]:
                out.append({"path": f"bom_overrides.{i}.{k}", "message": f"Choose a {word}."})
        m = o.get("mass_kg")
        if not _is_number(m) or not math.isfinite(m) or m < 0:
            out.append({"path": f"bom_overrides.{i}.mass_kg", "message": "Enter a mass of 0 kg or more."})
    return out


@router.post("/assess")
def assess(body: Annotated[dict, Body()]):
    problems = []
    if not isinstance(body.get("vehicle_id"), str):
        problems.append({"path": "vehicle_id", "message": "Choose a vehicle."})
    problems += scenario_problems(body.get("scenario"))
    if body.get("uncertainty") is not None and not isinstance(body["uncertainty"], bool):
        problems.append({"path": "uncertainty", "message": "Enter true or false."})
    problems += _runs_problems(body)
    problems += _override_problems(body)
    if problems:
        _refuse(messages.VEHICLE_AND_SCENARIO if any(p["path"] in ("vehicle_id", "scenario") for p in problems)
                else messages.INVALID, problems)
    return _call(service.assess, body["vehicle_id"], body["scenario"], None, body.get("uncertainty", True),
                 body.get("n_runs", 1000), bom_overrides=body.get("bom_overrides") or None)


@router.post("/compare")
def compare(body: Annotated[dict, Body()]):
    alts = _alternatives(body)
    return _large(service.compare, alts, body.get("grid_scenarios"), body.get("n_runs", 1000), body.get("seed", 42))


@router.get("/grid/factors")
def grid_factors(state: str | None = None, year_from: int | None = None, year_to: int | None = None,
                 scenario: str = "planned", basis: str = "consumption"):
    return _call(service.grid_factors, state, year_from, year_to, scenario, basis)


@router.post("/map")
def map_(body: Annotated[dict, Body()]):
    if "metric" not in body or "year" not in body:
        _refuse(messages.METRIC_AND_YEAR, [{"path": k, "message": "This value is required."}
                                           for k in ("metric", "year") if k not in body])
    year = body["year"]
    if isinstance(year, bool) or not (isinstance(year, int) or (isinstance(year, str) and year.strip().isdigit())):
        _refuse(messages.YEAR_WHOLE, [{"path": "year", "message": "Enter a whole number."}])
    problems = []
    if not isinstance(body.get("metric"), str):
        problems.append({"path": "metric", "message": "Choose what the map shows."})
    for k in ("alt_vehicle_id", "bev_vehicle_id"):
        if body.get(k) is not None and not isinstance(body[k], str):
            problems.append({"path": k, "message": "Choose a vehicle."})
    if body.get("scenario") is not None:
        problems += [p for p in scenario_problems(body["scenario"]) if not p["message"].startswith("This value")]
    problems += _runs_problems(body)
    if problems:
        _refuse(messages.INVALID, problems)
    return _large(service.map_values, body["metric"], int(year), body.get("alt_vehicle_id"),
                 body.get("bev_vehicle_id"), body.get("scenario"), body.get("n_runs", 1000), body.get("seed", 42))


@router.post("/insights")
def insights(body: Annotated[dict, Body()]):
    alts = _alternatives(body)
    return _large(service.insights, alts, body.get("grid_scenarios"), body.get("n_runs", 1000), body.get("seed", 42))


@router.post("/battery")
def battery_(body: Annotated[dict, Body()]):
    problems = _runs_problems(body)
    for k in ("chemistries", "cell_origins", "eol_options"):
        v = body.get(k)
        if v is not None and not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
            problems.append({"path": k, "message": "Send a list of options from the list."})
    for k in ("eol_mode", "grid_scenario"):
        if body.get(k) is not None and not isinstance(body[k], str):
            problems.append({"path": k, "message": "Choose one of the listed options."})
    d = body.get("second_life_displacement")
    if d is not None and (not _is_number(d) or not 0 <= d <= 1):
        problems.append({"path": "second_life_displacement", "message": "Enter a number from 0 to 1."})
    if problems:
        _refuse(messages.INVALID, problems)
    return _large(service.battery_cases, body.get("chemistries"), body.get("cell_origins"), body.get("eol_options"),
                 body.get("eol_mode", "cff"), body.get("grid_scenario", "planned"), body.get("second_life_displacement"),
                 body.get("n_runs", 1000), body.get("seed", 42))


@router.get("/vehicles/{vehicle_id}/components")
def vehicle_components(vehicle_id: str, reference_year: int = 2026):
    """Supplier footprint summaries: cradle-to-gate kg CO2e per component (exports/pcf.py)."""
    from exports import pcf
    return _call(pcf.components, vehicle_id, reference_year)


@router.get("/export/pcf/{vehicle_id}")
def export_pcf(vehicle_id: str, component: str | None = None, reference_year: int = 2026):
    """N9: PCF summary of a vehicle (cradle to factory gate) or one component (cradle to gate)."""
    from exports import pcf
    out = _call(pcf.pcf, vehicle_id, component, reference_year)
    name = f"pcf_{vehicle_id}{'_' + component if component else ''}.json"
    return JSONResponse(out, headers={"Content-Disposition": f'attachment; filename="{name}"'})
