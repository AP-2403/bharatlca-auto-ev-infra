# 06 Results, validation, releases and the history of the work

Last verified: 10 Dec 2026 at commit 316e81d.

## Contents
1. History, stage by stage
2. Headline results
3. Validation status
4. Releases and citation
5. What was delivered: dashboard, API, documents
6. Known limitations

## 1 History, stage by stage

All 42 commits with dates and messages are in [08_reference_tables.md](08_reference_tables.md), section 7
(`git show --stat <hash>` shows the files). The work ran from 6 to 10 December 2026.

| Dates | Stage | What was built |
|---|---|---|
| 6 Dec | Day 1 scaffold | Repository layout, frozen contracts (API and JSON schemas), database schema, engine core, API and dashboard shell, synthetic toy data so everything runs end to end |
| 6 Dec | N1 grid | State grid factors for FY 2025-26 from CEA station data; state transmission losses; future grid scenarios; time-of-day charging profiles |
| 6 Dec | N2 fuels | E20 by ethanol feedstock with the land-use-change switch; CNG mix with methane slip |
| 6–8 Dec | Materials, vehicles, engine | Indian steel and aluminium routes, GREET processing chains re-based to India, bills of materials for the four compact cars, battery model, life-cycle stages, Monte Carlo, Sobol, data-gap ranking, end of life (N7), recycled content, logistics stage, diesel pathway, GHG split |
| 8 Dec | Case studies and validation | CS-A, CS-B, CS-C, three-wheeler case; validation report generator; CAFE III cross-check; cut-off check; Brightway cross-check; insight generator and its check |
| 8 Dec | Dashboard | Assess, Compare, Battery, Scenarios, State map, Data quality, Contribute, Provenance, Review queue, About |
| 8 Dec | Data and release plumbing | DVC remote on Google Drive; documents register with hashes; assumptions register; vault (N8); PCF export (N9); openLCA export; v1.0.0 with Zenodo DOI; v1.0.1 (three-wheelers on Compare) |
| 8–9 Dec | N3 AI curation | Page selection, Gemini extraction, checks, rule parser, pipeline, review queue page, 23 Gemini runs recorded; page selection by numbered question (A-N3-10); Endurance BRSR added |
| 9 Dec | Provenance and sign-off | Automatic provenance check (found and fixed two wrong citations); sign-off stored in `data/signoffs.csv`; all 11 real sources (353 values) signed off; pedigree rule A-INT-05 |
| 9 Dec | N5 | EXIOBASE input-output closure, Mumbai price averages, optional stage on Assess |
| 9–10 Dec | EF 3.1 indicators | Particulate matter, acidification, water, minerals; v1.0.2 release and DOI; offline bundle built and checked |
| 10 Dec | Gold set | Labelling tool, 182 values labelled and page-checked, AI extraction scored (commit 316e81d) |

Problems met and how they were solved are recorded in commit messages and in
[../docs/remaining_work.md](../docs/remaining_work.md); notable ones: DVC's default Google sign-in is blocked (own
OAuth client); pydrive2 needs pinned pyOpenSSL; an assurance annex was mistaken for the BRSR table (the numbered
question must start a line); NALCO reports pollutant concentrations not tonnes (Hindalco used); refrigerant leakage
inflated maintenance in the indicator model (replaced parts are run through the matrix instead).

## 2 Headline results

Base case unless stated: Maharashtra, purchase 2026, planned grid, home charging at night, 15 years and 150,000 km,
end-of-life cut-off. Regenerate with `python -m validation.report` and the scripts in `validation/`.

**CS-A, life-cycle emissions** (source: [../docs/methodology.md](../docs/methodology.md) section 4,
[../docs/validation_report.md](../docs/validation_report.md) section 2):

| Car | g CO2e per km | ICCT India review range (mean) |
|---|---|---|
| Maruti Dzire petrol (E20) | 186 | 122–285 (208) |
| Maruti Dzire CNG | 199 | 122–285 (208) |
| Honda City e:HEV (strong hybrid) | 188 | 92–242 (158) |
| Tata Tigor EV | 162 | 90–325 (211) |

Electric vs petrol: −37.9 % in Karnataka, −12.8 % in Maharashtra, −1.4 % in Uttar Pradesh.

**Break-even distance, electric vs petrol** (source: [../docs/demo_script.md](../docs/demo_script.md); Monte Carlo
medians, they move by a few hundred km between runs):

| Setting | Break-even |
|---|---|
| Maharashtra, 2026, night charging | about 88,000 km |
| Jharkhand (coal grid) | about 139,000 km; electric lower in about 21 % of runs |
| Himachal Pradesh (hydro) | about 19,000 km |
| Maharashtra, charging at solar noon | about 46,000 km |
| Maharashtra, bought in 2030, night / noon | about 57,000 / 35,000 km |

**CS-B battery** (validation report): LFP 84 [67–107] vs NMC-811 90 [69–121] kg CO2e per kWh; LFP lower in 67 % of runs.

**Three-wheelers** ([../docs/cs_e3w.md](../docs/cs_e3w.md)): electric 82 vs CNG 147 g CO2e per km in Maharashtra.

**N5 supply-chain closure** ([../docs/n5_io_closure.md](../docs/n5_io_closure.md)): +1.5 t CO2e (Dzire petrol) to
+4.3 t (City hybrid) per car, 37–75 % of production emissions.

**EF 3.1 indicators, Maharashtra 2026, per car life** ([../docs/ef31_indicators.md](../docs/ef31_indicators.md) has
units and method):

| Car | Particulate matter | Acidification | Water | Minerals and metals |
|---|---|---|---|---|
| Dzire petrol | 0.0066 | 138 | 15,141 | 0.18 |
| Dzire CNG | 0.0045 | 62 | 2,373 | 0.18 |
| Tigor EV | 0.0044 | 125 (Jharkhand 156) | 4,260 | 0.15 |
| City e:HEV | 0.0067 | 138 | 14,666 | 0.15 |

Finding: E20's ethanol drives water use and acidification for petrol and hybrid cars; coal power drives the
electric car's acidification.

**Top data gaps** (Data quality page): 1 CNG supply chain, 2 petrol refining and crude supply, 3 real-world energy use.

**CAFE III cross-check** ([../docs/cafe_cross_check.md](../docs/cafe_cross_check.md)): the rule credits an electric
car as 2.24 petrol cars, against a modelled life-cycle saving of 5–44 %.

## 3 Validation status

The proposal (§4.5) sets four checks; full text in [../docs/validation_report.md](../docs/validation_report.md).

| Check | Status |
|---|---|
| 1 Consistency: units, mass, energy and carbon balance | Passed |
| 2 Benchmarks: ICCT and GREET, explain deviations above ±15 % | All within, or reconciled |
| 3 AI extraction: ≥ 300 gold values, precision / recall / abstention with 95 % intervals | Scored on 182 values from 21 documents: precision 80.2 %, recall 100 %; **below the 300 target, single-labelled** |
| 4 Method sensitivity: allocation, end-of-life formula, grid basis | Reported |

Quality gates at commit 316e81d: 251 tests pass (list per file in [08_reference_tables.md](08_reference_tables.md)
section 4); `ruff` clean; 107 sources and 89 documents checked with 0 errors; 207 assumptions, register up to date;
provenance check passes all 353 values; all 11 real sources signed off.

## 4 Releases and citation

| Version | DOI | Contents |
|---|---|---|
| v1.0.0 | 10.5281/zenodo.24971625 | First release |
| v1.0.1 | 10.5281/zenodo.24973759 | Three-wheeler case on Compare |
| v1.0.2 | 10.5281/zenodo.25021793 | EF 3.1 indicators, N5, sign-offs (Grand Finale build) |
| v1.0.3 | 10.5281/zenodo.25188295 | Website, sign-in and roles, add data and review, second steel value, artwork (14 Dec) |

Concept DOI (all versions): 10.5281/zenodo.24971624. Recorded in `CITATION.cff` and `data/release.json`
(`scripts/release_meta.py` writes the latter; the About page shows it). A GitHub release triggers Zenodo through a
webhook. Licence: Apache-2.0 for the code (`pyproject.toml`); data licences per source in `data/sources.csv`.
The gold set and labelling tool (commit 316e81d) are in v1.0.3.

Offline bundle: `dist/bharatlca-auto-offline.tar.gz` (git-ignored, 801 MB, 64-bit Intel/AMD), rebuilt 14 Dec 23:15 IST from v1.0.3
data and the current code, and checked from an empty database (v1.0.3 with its DOI, guest and presenter sign-in, all
data, 247 values waiting in the review queue with their suggestions). Left: the clean-laptop test (see 07).

## 5 What was delivered

- **Dashboard** (`web/`): Assess (one car: stages, hotspots, other indicators, N5 switch); Compare (powertrains
  with uncertainty, break-even, state, year and charging controls; `?case=e-3W` for three-wheelers); Battery (CS-B);
  Scenarios (grid, recycled content, fuels); State map; Data quality (pedigree, synthetic badges, top gaps);
  Contribute (upload → checks → score → approval; vault); Provenance (every value to its source page, automatic check,
  sign-off); Review queue (AI values, replay of recorded runs); About (limitations, release, documents, openLCA
  download).
- **API**: endpoints in [08_reference_tables.md](08_reference_tables.md) section 2; interactive docs at
  http://localhost:8000/docs.
- **Documents**: listed in [08_reference_tables.md](08_reference_tables.md) section 8.

## 6 Known limitations

From [../docs/methodology.md](../docs/methodology.md) section 6 and the About page:

- Background processes outside India (imported cathode, cells, minor materials) keep GREET's US or China data.
- Informal end-of-life metal recovery is provisional (no open Indian study); informal burning is not counted.
- The air-conditioning refrigerant default rests on IPCC 2006 defaults, not Indian measurement.
- Charging profiles are design assumptions; the time-of-day shape is held at the base year.
- EF 3.1 indicators other than climate are representative (ratio method), deterministic, not full inventories.
- N5 prices for the Dzire CNG and Tigor EV are survey averages, not maker price pages.
- Three-wheeler bills of materials are scaled from the cars (none is published).
- The openLCA package has been checked by schema and by rebuilding the LCA from the zip, not yet in the desktop app.
- AI extraction accuracy is measured on 182 values labelled by one person (target: 300, two labellers).
- 18 assumptions are marked provisional or as data gaps in the register.
