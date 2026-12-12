# 08 Reference tables (generated)

Last generated: 10 Dec 2026 at commit 316e81d, by a script from the repository files and the live database (tables are exact; regenerate after data changes).

## Contents
1. Repository map: every Python module
2. API endpoints
3. Assumption families
4. Tests
5. Recorded AI extraction runs
6. Gold set by document
7. Commit history
8. Documentation files

## 1 Repository map: every Python module

First line of each module's docstring.

### `api/`

| File | What it does | Lines |
|---|---|---|
| `api/main.py` | FastAPI service implementing contracts/api/openapi.yaml. | 531 |
| `api/offline.py` | Offline demo app (Round 1 PDF §6.1 Week 6: "build the offline Docker image"; §6.3: "Offline Docker build, cached results"): the API under /api and the built dashboard (web/dist, built with VITE_API_BASE=/api) on one port, so the demo needs no network and no separate web server. | 31 |
| `api/service.py` | Computation behind the Assess / Compare / grid endpoints (contracts/api/openapi.yaml). | 510 |

### `db/`

| File | What it does | Lines |
|---|---|---|
| `db/connect.py` | Database connection helpers. | 25 |
| `db/seed/seed.py` | Seed reference data: impact categories, characterisation factors, grid scenarios. | 105 |

### `engine/`

| File | What it does | Lines |
|---|---|---|
| `engine/battery.py` | CS-B battery pack, per kWh of capacity (Round 1 PDF §4.6): | 229 |
| `engine/bw.py` | The engine's matrices as a Brightway 2.5 datapackage, solved by bw2calc (PDF §6: "Brightway 2.5 (bw2calc)"). | 119 |
| `engine/eol.py` | N7 vehicle end of life, basic version (Round 1 PDF §2 N7, §4.1 "End-of-life: cut-off by default, Circular Footprint Formula as an option"). Inputs and assumptions A-N7-01..06: ingestion/etl/eol_n7.py. | 90 |
| `engine/from_db.py` | Read the data store into an engine System (Data store -> Computation layer). | 32 |
| `engine/from_templates.py` | Build an engine System straight from process templates (no database): same unit normalisation as ingestion/templates_loader.py. Used by ETL self-checks and DB-free tests; the database path (engine/from_db.py) stays the reference and is tested to give identical results. | 45 |
| `engine/gaprank.py` | N4 data-gap ranking, Round 1 PDF Eq. (2): | 44 |
| `engine/indicators.py` | EF 3.1 indicators beyond GWP100: particulate matter, acidification, water use, minerals and metals (Round 1 PDF §4.1; Table 4 'Representative'). Factors: data/processed/indicator_factors.json (ingestion/etl/indicators.py, assumptions A-IND-01..08). Deterministic, at the modes of the same run that gives the GWP100 result. | 122 |
| `engine/io_closure.py` | N5: spend-based input-output closure of the truncated supply chain (Round 1 PDF Table 3 'Stretch'; refs [19] Suh et al. 2004 tiered hybrid, [20] EXIOBASE 3). | 105 |
| `engine/lca.py` | Matrix LCA (PDF §4.3): s = A^-1 f, g = B s, h = C g  [Heijungs & Suh 2002]. | 192 |
| `engine/lifecycle.py` | Vehicle life cycle (Round 1 PDF §4.3): production + use phase + maintenance + battery replacement (+ end of life, N7). | 142 |
| `engine/logistics.py` | Logistics stage: inbound parts, distribution to the dealer and import shipping (Round 1 PDF Table 4, logistics "Full": road and rail plus distribution to the dealer; coastal and import shipping as representative). Reported as the contract stage 'distribution' (kg CO2e per vehicle). | 103 |
| `engine/recycled.py` | Recycled content (Round 1 PDF §3 Scenarios "recycled content"; §4.3 "battery recovery and recycled content at regulatory minimums"; contract Scenario.recycled_content: share 0-1, null = regulatory minimum). | 127 |
| `engine/scenario.py` | Scenario -> use-phase inputs (API contract schema 'Scenario'; Round 1 PDF §4.3 "Key default assumptions (all adjustable)"). Reads the N1 grid layer (data/processed, Parquet) and the N2 fuel pathways; defaults and their assumptions are in engine/lifecycle.py (A-U-01..09) and validation/cs_a_lifecycle.py (A-U-10..12). | 264 |
| `engine/sensitivity.py` | Global sensitivity and the N4 data-gap ranking for CS-A and CS-B (Round 1 PDF §4.4, Eq. 2). | 338 |
| `engine/uncertainty.py` | Monte Carlo for the vehicle life cycle (Round 1 PDF §4.4). | 192 |
| `engine/usephase.py` | Use-phase models, exactly as in Round 1 PDF §4.3. | 124 |
| `engine/vehicle.py` | Vehicle production (cradle-to-gate) from a BOM: materials + Li-ion cell manufacturing + assembly (PDF §4.3, CS-A). | 57 |

### `integration/`

| File | What it does | Lines |
|---|---|---|
| `integration/conflicts.py` | Conflicting sources (Round 1 PDF §5, Integration): "Conflicting sources are kept side by side; the higher-quality value is used and the spread feeds the uncertainty." | 91 |
| `integration/gapfill.py` | Gap-filling order (Round 1 PDF §5, Integration): | 103 |
| `integration/geo.py` | State codes per ISO 3166-2:IN (PDF §3, §5). | 101 |
| `integration/pedigree.py` | Pedigree score (1 best ... 5 worst) -> lognormal uncertainty (PDF §3, §4.4). | 71 |
| `integration/units.py` | Unit normalisation with pint (PDF §5: every value converted to SI / reference units). | 50 |
| `integration/validate.py` | Integration checks run on every incoming template (PDF §5, step 2 of adding a dataset). | 172 |

### `ingestion/`

| File | What it does | Lines |
|---|---|---|
| `ingestion/contribute.py` | Adding a dataset in five steps (Round 1 PDF §5), every step logged in audit_log, no code change: | 533 |
| `ingestion/etl/aluminium.py` | Aluminium, India, FY 2023-24: primary (refining + smelting on captive coal power) and secondary. Round 1 PDF Table 4 'primary and secondary aluminium' (Full); Table 3 N2 'captive coal in metals'; N6 CCTS. | 184 |
| `ingestion/etl/bom_cs_a.py` | CS-A vehicle + BOM templates: Indian OEM specifications (tier 2) x GREET BOM structure (tier 3). | 143 |
| `ingestion/etl/brsr.py` | ETL connector: OEM BRSR (Business Responsibility & Sustainability Report) Principle 6 -> vehicle assembly per car. | 260 |
| `ingestion/etl/catalogue.py` | Material catalogue: one production process for every BOM material flow (Round 1 PDF Table 4 scope, §5 gap-filling). | 551 |
| `ingestion/etl/ccts.py` | ETL connector: CCTS Greenhouse Gases Emission Intensity (GEI) Target Rules (MoEFCC, Gazette of India). | 115 |
| `ingestion/etl/cea_baseline.py` | ETL connector: CEA CO2 Baseline Database for the Indian Power Sector (N1 input). | 189 |
| `ingestion/etl/cea_general_review.py` | ETL connector: CEA All India Electricity Statistics (General Review 2025, data for FY 2023-24). | 124 |
| `ingestion/etl/cea_monthly.py` | ETL connector: CEA monthly reports, March 2026 issues (N1 inputs). | 186 |
| `ingestion/etl/ef31.py` | ETL connector: EF 3.1 reference package (European Commission JRC, EPLCA) -> elementary-flow UUIDs and the EF 3.1 climate-change factors for the flows BharatLCA-Auto uses. | 108 |
| `ingestion/etl/eol_n7.py` | N7 Indian end of life, basic version (Round 1 PDF §2 N7: "Reuse, recycling, energy recovery and disposal; formal vs. informal share; ELV and battery EPR minimums as defaults; cut-off vs. Circular Footprint Formula toggle"). | 204 |
| `ingestion/etl/exiobase.py` | ETL connector: EXIOBASE 3 (IOT 2024, product x product) for N5, spend-based input-output closure of truncated flows (Round 1 PDF Table 3 'Stretch: N5'; refs [19] Suh et al. 2004, [20] Stadler et al. 2018). | 205 |
| `ingestion/etl/geo_states.py` | State boundaries for the State map (PDF §3 'State map'): DataMeet India 'States/Admin2' shapefile -> simplified GeoJSON keyed by ISO 3166-2:IN codes (integration/geo.py), written to web/public/geo/india_states.json. | 178 |
| `ingestion/etl/greet.py` | ETL connector: GREET 2025 Rev1 (Argonne) materials, RE-RUN WITH INDIAN ELECTRICITY (gap-filling level 4). | 284 |
| `ingestion/etl/greet_battery.py` | Electricity in the Li-ion chain, from GREET 2025 Rev1 (GREET2), for CS-B cell-origin scenarios (Round 1 PDF §4.6: "imported cells vs. domestic assembly with imported materials vs. a 2030 fully domestic chain"). | 172 |
| `ingestion/etl/greet_car.py` | ETL connector: GREET 2025 Rev1 GREET2 'Car' sheet -> vehicle BOM structure per powertrain (tier-3 proxy). | 263 |
| `ingestion/etl/greet_ethanol.py` | Grain ethanol RE-RUN WITH INDIAN ENERGY (gap-filling level 4), GREET 2025 Rev1 + CEA. | 196 |
| `ingestion/etl/grid_india_psp.py` | ETL connector: Grid-India (NLDC) daily Power Supply Position reports, 'TimeSeries' sheet (N1 pi_h input). | 119 |
| `ingestion/etl/icct_eol.py` | ETL connector: ICCT working paper ID-424 'Evaluating India's end-of-life vehicle ecosystem' (2026), Figure 5. | 70 |
| `ingestion/etl/indicators.py` | ETL: factors for the four EF 3.1 indicators beyond GWP100 (Round 1 PDF §4.1 "PM, acidification, mineral resources and water per EF 3.1"; Table 4 'Representative'). Writes data/processed/indicator_factors.json, read by engine/indicators.py. No signed-off value changes: the factors live beside the GHG inventory, not in it. | 301 |
| `ingestion/etl/ipcc_mac.py` | Mobile air-conditioning (MAC) refrigerant, IPCC 2006 Guidelines Vol. 3 Ch. 7 (ODS substitutes), Table 7.9 and Box 7.4 (Tier 2a example for MAC). Closes the use-phase part of data gap A-N7-09 and adds end-of-life venting. | 125 |
| `ingestion/etl/manufacturing.py` | Manufacturing processes: vehicle assembly and Li-ion cell manufacturing (Round 1 PDF Table 4 'Processes'; Table 5 Manufacturing: "BRSR plant energy and emission intensities; unit-process models (2)", fallback literature). | 166 |
| `ingestion/etl/mos_steel.py` | ETL connector: Ministry of Steel, "Greening the Steel Sector in India: Roadmap and Action Plan" (2024). | 177 |
| `ingestion/etl/ppac.py` | ETL connector: PPAC Ready Reckoner FY 2025-26 (N2 fuel pathway activity data). | 159 |
| `ingestion/etl/vehicles_in.py` | ETL connector: Indian compact-car specifications from OEM disclosures (Round 1 PDF Table 5, components tier 2). | 160 |
| `ingestion/provenance_check.py` | Automatic pre-sign-off check of every provenance record (PDF §3: every value has a human approver). | 230 |
| `ingestion/signoffs.py` | Human sign-offs kept with the data (PDF §3: every value has an approver), so they survive a database rebuild. | 63 |
| `ingestion/snapshot.py` | Snapshots of the ETL readers the running app uses, so a clean clone runs without data/raw. | 94 |
| `ingestion/templates_loader.py` | Load a filled process template into PostgreSQL (ingestion path 1 of 3, PDF §3). | 192 |
| `ingestion/vault.py` | N8 (stretch): confidential supplier-data vault (Round 1 PDF Table 3: "a confidential supplier-data vault (publish only aggregates of >= 5 contributors)"; §3: "confidential supplier data stays in a separate vault"). | 170 |

### `grid/`

| File | What it does | Lines |
|---|---|---|
| `grid/scenarios.py` | N1 future grid: slow / planned / accelerated trajectories (Round 1 PDF §4.3: "Future grids follow CEA/NEP trajectories as slow, planned and accelerated scenarios, reported side by side"). | 108 |
| `grid/state_factors.py` | N1 India grid layer: annual state grid emission factors (Round 1 PDF Table 3, Eq. (1) EF_s,y). | 174 |
| `grid/store.py` | Grid-layer store: the N1 Parquet tables in data/processed read through DuckDB (Round 1 PDF §6.2 stack table: "Parquet/DuckDB for grid data"). | 55 |
| `grid/tod_profiles.py` | N1 time-of-day layer: national ToD profile pi_h and charging profiles w_h (Eq. (1), Round 1 PDF Table 3: "time-of-day charging profiles (home night, workplace solar-noon, depot)"). | 109 |

### `fuels/`

| File | What it does | Lines |
|---|---|---|
| `fuels/captive_power.py` | N2: captive coal power in metals (Round 1 PDF Table 3: "captive coal in metals"). | 80 |
| `fuels/cng.py` | N2 fuel pathways: CNG from domestic gas / LNG / CBG, with methane slip. (Round 1 PDF Table 3: "CNG from domestic gas / LNG / CBG with methane slip".) | 61 |
| `fuels/diesel.py` | N2 fuel pathways: diesel (Round 1 PDF Table 4, Energy "Full": "petrol-E20, diesel, CNG"). | 27 |
| `fuels/e20.py` | N2 fuel pathways: petrol-ethanol blends by feedstock, with a land-use-change (LUC) toggle. (Round 1 PDF Table 3: "E20 by feedstock (maize, FCI rice, cane juice, molasses) + LUC toggle".) | 113 |

### `curation/`

| File | What it does | Lines |
|---|---|---|
| `curation/checks.py` | N3 checks and triangulation (PDF Fig. 2 steps 3-4: "units, ranges, verbatim span"; "≥2 sources or flag"). | 244 |
| `curation/extract.py` | N3 ingest and extract (PDF Fig. 2 steps 1-2; §6.2 "Working within Gemini free-tier rate limits"). | 238 |
| `curation/gold.py` | N3 accuracy on the gold set (PDF §4.3 item 3: "a held-out gold set of ≥300 values from ≥20 documents, double-labelled. We report precision, recall and abstention before human review, with 95% confidence intervals"). | 166 |
| `curation/label_tool.py` | Gold-set labelling helper (N3): a local page that shows each gold page of each report beside its blank rows. | 139 |
| `curation/pipeline.py` | N3 verified AI curation, end to end (PDF Fig. 2): ingest -> extract -> check -> triangulate -> review queue. | 263 |
| `curation/queue.py` | N3 review queue (PDF Fig. 2 step 5 "Approve: human sign-off, DQI set"; dashboard /review). | 245 |
| `curation/spec.py` | N3 extraction spec: what is extracted from a BRSR report, in which units, and what is plausible (PDF §3 N3, Fig. 2). | 137 |

### `insights/`

| File | What it does | Lines |
|---|---|---|
| `insights/rules.py` | Insight generator (Round 1 PDF §3): plain-language sentences from rule templates, no LLM, so every sentence is traceable. Each insight carries the rule id and the exact numbers it was filled from (contract schema `Insight`). | 166 |

### `exports/`

| File | What it does | Lines |
|---|---|---|
| `exports/openlca.py` | openLCA JSON-LD export of the current release (Round 1 PDF Fig. 1 "API & exports", §1.2 "openLCA/Brightway export" for researchers). | 292 |
| `exports/pcf.py` | N9 (stretch): product carbon footprint (PCF) summary export, and supplier footprint summaries (PDF §1.2: OEMs and suppliers need "supplier footprint summaries"; §4.1: "cradle-to-gate for supplier footprints"). | 148 |

### `validation/`

| File | What it does | Lines |
|---|---|---|
| `validation/cafe_check.py` | CAFE III cross-check (Round 1 PDF, CS-A readout: life-cycle evidence vs super-credits and neutrality factors). | 189 |
| `validation/cs_a_lifecycle.py` | CS-A life cycle (Round 1 PDF §4.6): petrol-E20 vs CNG vs strong hybrid vs BEV, in three contrasting states, for 2026 and 2030 purchases, grid scenarios side by side; g CO2e/km, break-even km, hotspots. Benchmark (PDF §4.5 item 2): the ICCT India review (Anup & Suman 2025), which reports BEVs up to 38 % lower than petrol cars; de | 142 |
| `validation/cs_a_production.py` | CS-A vehicle production (cradle-to-gate) for the four compact cars, compared with the Indian literature ranges in the ICCT review (Anup & Suman 2025, source icct-india-lca-2025):   Table 20  vehicle production excl. battery, kg CO2e per kg vehicle (sedan): ICE 2.8-4.7, HEV 4.3, BEV 3.3   Table 18  battery production, kg CO2e per | 88 |
| `validation/cs_b_battery.py` | CS-B battery pack (Round 1 PDF §4.6): per kWh, LFP vs NMC-811; imported cells vs domestic assembly with imported materials vs a 2030 fully domestic chain; recycling vs second life. Monte Carlo n = 1000 on common random numbers (PDF §4.4); end of life by cut-off (default) and by the Circular Footprint Formula (option, PDF §4.1). | 111 |
| `validation/cs_c_body.py` | CS-C body materials (Round 1 PDF, stretch case study): body-in-white of equal stiffness and crash performance in mild steel by Indian route (with Green Steel Taxonomy bands), AHSS, primary vs recycled wrought aluminium and GFRP; production emissions against the use-phase saving from the lighter car, for the four CS-A cars. | 270 |
| `validation/cs_e3w.py` | e-3W case (Round 1 PDF, stretch case study: "L5 e-3W vs CNG auto"): an electric L5M passenger three-wheeler against a CNG auto-rickshaw, life cycle per vehicle-km and per passenger-km, in the CS-A states, paired Monte Carlo. | 254 |
| `validation/cutoff.py` | Cut-off rule check (Round 1 PDF §4.1: "Cut-off: flows below 1 % of mass, energy and GWP, summing to under 5 %"). | 63 |
| `validation/ef31_indicators.py` | EF 3.1 indicators beyond GWP100 for the CS-A cars (engine/indicators.py; ingestion/etl/indicators.py, A-IND-01..08). Writes docs/ef31_indicators.md. | 127 |
| `validation/insights_check.py` | Insight generator check against live results (Round 1 PDF §3 insight generator; checklist "check every sentence template against live results"). | 153 |
| `validation/n5_io_closure.py` | N5 result page: spend-based input-output closure of the truncated supply chain for the CS-A cars (engine/io_closure.py, ingestion/etl/exiobase.py). Writes docs/n5_io_closure.md. | 137 |
| `validation/report.py` | Validation report (Round 1 PDF §4.5, §6.1 Week 6: "write the validation report"), generated from the live model. | 385 |

### `scripts/`

| File | What it does | Lines |
|---|---|---|
| `scripts/build_assumptions.py` | Build the assumptions register (Round 1 PDF §6 deliverable: "the methodology document with the full assumptions register") from the module docstrings, where each assumption lives next to the code that applies it. | 108 |
| `scripts/build_documents.py` | Document register (PDF §3: every exchange links to a provenance record with the document hash). | 110 |
| `scripts/build_templates.py` | Generate the Excel data-entry templates from the frozen JSON Schemas (PDF §5 step 1). | 108 |
| `scripts/check_sources.py` | CI guard for the source register (PDF §5 'Licensing': no licensed database is redistributed). | 41 |
| `scripts/offline_start.py` | Start the offline demo (docker-compose.offline.yml): wait for PostgreSQL, seed the CS-A catalogue on first start, then serve the dashboard and API on port 8080 and warm the result caches in the background so the first clicks of the demo are instant (PDF §6.3: "Offline Docker build, cached results"). | 93 |
| `scripts/release_meta.py` | Release metadata committed with the code (data/release.json): version, git tag, data hash and the Zenodo DOI. | 41 |

### `tests/`

| File | What it does | Lines |
|---|---|---|
| `tests/test_api_assess.py` | API: /vehicles, /assess, /compare, /grid/factors against the contract (deterministic n = 1 and Monte Carlo). | 83 |
| `tests/test_assumptions.py` | The assumptions register (docs/) is generated from the docstrings: ids unique, file up to date. | 14 |
| `tests/test_battery.py` | CS-B battery pack (engine/battery.py, ingestion/etl/greet_battery.py, validation/cs_b_battery.py): GREET extraction, per-kWh consistency with the LCA engine, cell-origin arithmetic, end-of-life options, vehicle wiring and the GREET benchmark. | 147 |
| `tests/test_brsr.py` | BRSR Principle 6 rule-based parser -> OEM plant-gate assembly per vehicle (Round 1 PDF Table 5, N3 fallback). | 58 |
| `tests/test_bw.py` | engine/bw.py: bw2calc (Brightway 2.5) gives the engine's results (PDF §6), deterministic and in distribution. | 41 |
| `tests/test_cafe_check.py` | CAFE III cross-check (validation/cafe_check.py): CAFE accounting per car, from the draft notification. | 25 |
| `tests/test_captive_power.py` | N2 captive power in metals: CEA General Review Table 5.5 parser and industry factors. | 48 |
| `tests/test_catalogue.py` | Material catalogue (ingestion/etl/catalogue.py): one producer per BOM material, GREET re-run checks, cut-off rule, database load = in-memory solve. | 126 |
| `tests/test_ccts.py` | CCTS GEI target rules parser (N6 / materials calibration). Skipped without the raw PDFs. | 35 |
| `tests/test_cea_baseline.py` | CEA CO2 Baseline Database v22 connector (N1 input). | 43 |
| `tests/test_contribute.py` | Adding a dataset in five steps (PDF §5, ingestion/contribute.py): process (JSON), vehicle BOM (Excel) and grid (Excel) submissions go template -> checks -> data-quality score -> reviewer approval -> release, every step is in the audit log, and the released data reaches the engine without a code change. | 179 |
| `tests/test_cs_c_body.py` | CS-C body materials (validation/cs_c_body.py): elasticities, taxonomy bands, the per-car arithmetic. | 34 |
| `tests/test_cs_e3w.py` | e-3W case (validation/cs_e3w.py): BOMs match the kerb masses, the deterministic run is consistent, ITF benchmark. | 68 |
| `tests/test_curation.py` | N3 verified AI curation (curation/): page selection, checks, triangulation, the Gemini client (no network: a fake transport), cache and throttle, replay, gold-set scoring, and the review queue with its API. | 433 |
| `tests/test_cutoff.py` | PDF §4.1 cut-off rule on the CS-A vehicles (validation/cutoff.py). | 15 |
| `tests/test_diesel.py` | Diesel fuel pathway (fuels/diesel.py, PDF Table 4 Energy 'Full'): ICCT (2021) Table A.18 India diesel, B0. | 36 |
| `tests/test_e2e_db.py` | Day 1 'done when': sample data loads end to end through the schema. | 89 |
| `tests/test_engine.py` | Engine vs hand calculation (PDF §6.1 Week 2 check: 'the engine matches a hand-calculated test system'). | 72 |
| `tests/test_eol.py` | N7 basic end of life (engine/eol.py, ingestion/etl/eol_n7.py): source spans, EPR trajectory, hand calculation of each term, cut-off vs CFF, Monte Carlo wiring and the Sobol model. | 124 |
| `tests/test_export_openlca.py` | openLCA JSON-LD export (exports/openlca.py): every reference resolves inside the zip, and an LCA rebuilt from the zip alone (default providers, impact factors) reproduces the engine's vehicle production results (A-X-03). | 115 |
| `tests/test_fuels_n2.py` | N2 fuel pathways: E20 by feedstock with LUC toggle; CNG mix with methane slip. | 54 |
| `tests/test_gapfill_conflicts.py` | PDF §5 Integration: conflicting sources kept side by side (integration/conflicts.py) and the gap-filling order (integration/gapfill.py), in the engine, the checks, the loader and the API. | 138 |
| `tests/test_ghg_split.py` | PDF §4.1: fossil, biogenic and land-use GHGs reported separately (A-U-20, A-N2-14). | 40 |
| `tests/test_greet.py` | GREET 2025 re-run with Indian electricity (gap-filling level 4, Round 1 PDF §5) -> template -> database. | 77 |
| `tests/test_greet_ethanol.py` | Grain ethanol re-run with Indian energy (Round 1 PDF §5 level 4) -> fuels/pathways.csv. | 42 |
| `tests/test_grid_n1.py` | N1 grid layer: CEA monthly report parsers and state factor model. | 91 |
| `tests/test_grid_scenarios.py` | N1 future grid scenarios. | 54 |
| `tests/test_grid_store.py` | grid/store.py: the grid Parquet tables read through DuckDB give the same data as pandas. | 25 |
| `tests/test_grid_tod.py` | N1 time-of-day profile pi_h and charging profiles w_h. | 67 |
| `tests/test_indicators.py` | EF 3.1 indicators beyond GWP100 (engine/indicators.py, ingestion/etl/indicators.py): characterisation equals a hand calculation, BRSR ratios equal the printed figures, every process has a class, the use phase follows the GWP use stage, minerals come from the BOM, and the per-km result is the lifetime result / km. | 74 |
| `tests/test_insights.py` | Insight generator (PDF §3, insights/rules.py): rule templates, no LLM; every number in a sentence comes from its inputs (traceability). | 96 |
| `tests/test_integration.py` |  | 75 |
| `tests/test_io_closure.py` | N5 spend-based input-output closure (engine/io_closure.py, ingestion/etl/exiobase.py): the power series equals the Leontief inverse, covered paths drop exactly the uncovered rows, the per-car closure equals a hand calculation, GST rules, and the scenario switch adds exactly the closure and nothing when off. | 62 |
| `tests/test_label_tool.py` |  | 41 |
| `tests/test_lifecycle.py` | CS-A life cycle (engine/lifecycle.py, validation/cs_a_lifecycle.py): use phase, maintenance, ICCT benchmark. | 85 |
| `tests/test_logistics.py` | Logistics stage (engine/logistics.py, A-L-01..06). | 37 |
| `tests/test_materials_db.py` | Materials templates (steel by route, aluminium) -> integration checks -> Postgres -> matrix LCA. | 62 |
| `tests/test_mos_steel.py` | Steel by route (Ministry of Steel roadmap 2024) -> filled process template -> database. | 60 |
| `tests/test_offline.py` | api/offline.py: dashboard and API on one port for the offline image. | 31 |
| `tests/test_pcf.py` | N9 PCF summary export and supplier footprint summaries (exports/pcf.py). | 52 |
| `tests/test_ppac.py` | PPAC Ready Reckoner FY 2025-26 parser (N2 activity data). Skipped without the raw PDF. | 27 |
| `tests/test_provenance.py` | Provenance (PDF §3): document hashes are stamped on every value, processes and exchanges can be browsed and traced, and a reviewer's per-source sign-off sets the approver on every value of that source (logged). | 112 |
| `tests/test_recycled.py` | engine/recycled.py: recycled content (PDF §3 Scenarios; BWMR rule 4(14) battery minimum as default). | 71 |
| `tests/test_sensitivity.py` | N4 data-gap ranking (PDF §4.4, Eq. 2; engine/sensitivity.py) and the grid pedigree badge (A-N1-15). | 115 |
| `tests/test_snapshot.py` | ingestion/snapshot.py: live result written, committed snapshot returned when the raw file is missing. | 33 |
| `tests/test_state_map.py` | State map (PDF §3): boundary ETL (ingestion/etl/geo_states.py) and POST /map. | 50 |
| `tests/test_uncertainty.py` | Monte Carlo (PDF §4.4, engine/uncertainty.py): n = 1 equals the deterministic engine, the fuel linearisation equals a direct recalculation, the vectorised break-even equals engine.usephase.breakeven_km, common random numbers, and the PDF's "1,000 Monte Carlo runs finish in under 60 s". | 119 |
| `tests/test_usephase_gaprank.py` |  | 64 |
| `tests/test_validation_report.py` | Validation report (validation/report.py): method sensitivities behave as documented. | 33 |
| `tests/test_vault.py` | N8 confidential supplier vault (ingestion/vault.py): aggregates of >= 5 contributors only, no dominant one. | 83 |
| `tests/test_vehicle_production.py` | Manufacturing processes + vehicle production from BOM (engine/vehicle.py) for CS-A, in memory and via Postgres. | 81 |
| `tests/test_vehicles_cs_a.py` | CS-A vehicles: OEM specifications (tier 2) x GREET BOM structure (tier 3) -> BOM templates -> checks -> DB. | 116 |

`web/src/pages/` (dashboard, React + TypeScript): About.tsx, Assess.tsx, Battery.tsx, Compare.tsx, Contribute.tsx, Provenance.tsx, Quality.tsx, Review.tsx, Scenarios.tsx, StateMap.tsx. `contracts/` holds the frozen API contract (`contracts/api/openapi.yaml`) and JSON schemas.

## 2 API endpoints (`api/main.py`)

| Method | Path | Function | Docstring |
|---|---|---|---|
| GET | `/health` | health |  |
| GET | `/meta/release` | release |  |
| GET | `/sources` | sources | The source register (data/sources.csv, PDF Table 5), attributed on the About page. |
| GET | `/files/{name}` | doc_file | Methodology, validation report and assumptions register (docs/). |
| GET | `/states` | states |  |
| GET | `/provenance/exchange/{exchange_id}` | trace |  |
| GET | `/provenance/processes` | provenance_processes | Processes in the data store whose id or name contains q (case-insensitive), for the Provenance page. |
| GET | `/provenance/process/{process_id}` | provenance_process | One process with every exchange, its source and pedigree (one click further: /provenance/exchange/{id}). |
| GET | `/provenance/signoff` | signoff_status | Human approval of every value (PDF §3): per source, how many provenance records a reviewer has signed off. |
| POST | `/provenance/signoff` | signoff | Reviewer signs off every not-yet-approved value of one source after checking them on this page. |
| GET | `/quality/summary` | quality_summary |  |
| GET | `/vehicles` | vehicles |  |
| GET | `/vehicles/{vehicle_id}` | vehicle |  |
| POST | `/assess` | assess |  |
| POST | `/compare` | compare |  |
| GET | `/grid/factors` | grid_factors |  |
| POST | `/map` | map_ |  |
| POST | `/insights` | insights |  |
| POST | `/battery` | battery_ |  |
| GET | `/quality/gaps` | quality_gaps |  |
| GET | `/quality/gaps.csv` | quality_gaps_csv | N4 for ICAT: the ranked data-collection list as a spreadsheet (Eq. 2 with what to collect and where). |
| GET | `/vehicles/{vehicle_id}/components` | vehicle_components | Supplier footprint summaries: cradle-to-gate kg CO2e per component (exports/pcf.py). |
| GET | `/export/pcf/{vehicle_id}` | export_pcf | N9: PCF summary of a vehicle (cradle to factory gate) or one component (cradle to gate). |
| GET | `/templates/{kind}` | template_file | Step 1: the blank Excel template (contracts/templates/*.xlsx, generated from the frozen JSON Schemas). |
| POST | `/contribute` | contribute |  |
| GET | `/contribute` | contributions |  |
| GET | `/contribute/{submission_id}` | contribution |  |
| POST | `/contribute/{submission_id}/decision` | contribution_decision |  |
| GET | `/releases` | releases |  |
| POST | `/releases` | make_release |  |
| POST | `/vault/entries` | vault_submit | Store one confidential supplier value; only a receipt comes back. No route returns individual entries. |
| GET | `/vault/aggregates` | vault_aggregates | Aggregates per product, metric and year; values only where >= 5 contributors and no dominant one. |
| POST | `/vault/aggregates/contribute` | vault_to_contribute | Send one publishable aggregate into the five-step Contribute flow as a process template. |
| GET | `/review/queue` | review_queue | AI-extracted values with their checks; status pending / approved / rejected / re_extract / all. |
| POST | `/review/{item_id}/decision` | review_decision | Human sign-off: approve (pedigree required; not on a failed check; a flag needs a note), reject, re_extract. |
| GET | `/review/runs` | review_runs | Recorded extraction runs (curation/runs): what was sent, every check, the values abstained on. |
| GET | `/review/runs/{run_id}/replay` | review_replay | Replay a recorded run: the same recorded outputs, checks re-run now (no PDF, no API key, no model call). |
| GET | `/review/ready` | review_ready | Company-years whose approved values are enough for a process template (A-N3-08). |
| POST | `/review/contribute` | review_to_contribute | Approved values of one company-year -> process template -> the five Contribute steps. |
| GET | `/export/openlca` | export_openlca | openLCA JSON-LD zip of the current release (exports/openlca.py). |

## 3 Assumption families (207 assumptions)

Ids are `A-<family>-<number>`; each is stated in the docstring of the module that applies it and collected into `../docs/assumptions_register.md` by `scripts/build_assumptions.py`.

| Family | Topic | Count |
|---|---|---|
| A-M | Materials and processes (catalogue) | 26 |
| A-U | Use phase and life cycle | 20 |
| A-N7 | N7 end of life | 19 |
| A-N2 | N2 fuel pathways | 16 |
| A-N1 | N1 grid layer | 15 |
| A-V | Vehicles and bills of materials | 13 |
| A-B | Case study B: battery | 12 |
| A-N3 | N3 verified AI curation | 10 |
| A-E3W | e-3W case | 9 |
| A-IND | EF 3.1 indicators beyond GWP100 (PM, acidification, water, minerals and metals) | 8 |
| A-G | Uncertainty and data-gap ranking | 7 |
| A-CSC | Case study C: body materials | 7 |
| A-L | Logistics stage | 7 |
| A-N5 | N5 input-output closure (EXIOBASE) | 6 |
| A-INT | Integration: conflicting sources and gap-filling | 5 |
| A-X | Exports (openLCA JSON-LD) | 5 |
| A-I | Insight generator | 4 |
| A-N8 | N8 confidential supplier vault | 4 |
| A-CAFE | CAFE III cross-check | 4 |
| A-EOL | End-of-life material split | 2 |
| A-C | Contribute: adding a dataset | 2 |
| A-GEO | State map geometry (display only) | 2 |
| A-EF | EF 3.1 reference package | 2 |
| A-PV | Provenance check and sign-off | 2 |

## 4 Tests (52 files, 243 test functions; parametrised cases bring the collected total to 251)

Run: `docker compose run --rm -T api python -m pytest -q` (about 10 minutes).

| File | Test functions | Covers |
|---|---|---|
| `tests/test_api_assess.py` | 5 | API: /vehicles, /assess, /compare, /grid/factors against the contract (deterministic n = 1 and Monte Carlo). |
| `tests/test_assumptions.py` | 1 | The assumptions register (docs/) is generated from the docstrings: ids unique, file up to date. |
| `tests/test_battery.py` | 10 | CS-B battery pack (engine/battery.py, ingestion/etl/greet_battery.py, validation/cs_b_battery.py): GREET |
| `tests/test_brsr.py` | 4 | BRSR Principle 6 rule-based parser -> OEM plant-gate assembly per vehicle (Round 1 PDF Table 5, N3 fallback). |
| `tests/test_bw.py` | 3 | engine/bw.py: bw2calc (Brightway 2.5) gives the engine's results (PDF §6), deterministic and in distribution. |
| `tests/test_cafe_check.py` | 3 | CAFE III cross-check (validation/cafe_check.py): CAFE accounting per car, from the draft notification. |
| `tests/test_captive_power.py` | 3 | N2 captive power in metals: CEA General Review Table 5.5 parser and industry factors. |
| `tests/test_catalogue.py` | 6 | Material catalogue (ingestion/etl/catalogue.py): one producer per BOM material, GREET re-run checks, cut-off rule, |
| `tests/test_ccts.py` | 3 | CCTS GEI target rules parser (N6 / materials calibration). Skipped without the raw PDFs. |
| `tests/test_cea_baseline.py` | 5 | CEA CO2 Baseline Database v22 connector (N1 input). |
| `tests/test_contribute.py` | 4 | Adding a dataset in five steps (PDF §5, ingestion/contribute.py): process (JSON), vehicle BOM (Excel) and grid |
| `tests/test_cs_c_body.py` | 3 | CS-C body materials (validation/cs_c_body.py): elasticities, taxonomy bands, the per-car arithmetic. |
| `tests/test_cs_e3w.py` | 4 | e-3W case (validation/cs_e3w.py): BOMs match the kerb masses, the deterministic run is consistent, ITF benchmark. |
| `tests/test_curation.py` | 19 | N3 verified AI curation (curation/): page selection, checks, triangulation, the Gemini client (no network: a fake |
| `tests/test_cutoff.py` | 1 | PDF §4.1 cut-off rule on the CS-A vehicles (validation/cutoff.py). |
| `tests/test_diesel.py` | 3 | Diesel fuel pathway (fuels/diesel.py, PDF Table 4 Energy 'Full'): ICCT (2021) Table A.18 India diesel, B0. |
| `tests/test_e2e_db.py` | 3 | Day 1 'done when': sample data loads end to end through the schema. |
| `tests/test_engine.py` | 6 | Engine vs hand calculation (PDF §6.1 Week 2 check: 'the engine matches a hand-calculated test system'). |
| `tests/test_eol.py` | 9 | N7 basic end of life (engine/eol.py, ingestion/etl/eol_n7.py): source spans, EPR trajectory, hand calculation of |
| `tests/test_export_openlca.py` | 4 | openLCA JSON-LD export (exports/openlca.py): every reference resolves inside the zip, and an LCA rebuilt from the |
| `tests/test_fuels_n2.py` | 6 | N2 fuel pathways: E20 by feedstock with LUC toggle; CNG mix with methane slip. |
| `tests/test_gapfill_conflicts.py` | 8 | PDF §5 Integration: conflicting sources kept side by side (integration/conflicts.py) and the gap-filling order |
| `tests/test_ghg_split.py` | 3 | PDF §4.1: fossil, biogenic and land-use GHGs reported separately (A-U-20, A-N2-14). |
| `tests/test_greet.py` | 5 | GREET 2025 re-run with Indian electricity (gap-filling level 4, Round 1 PDF §5) -> template -> database. |
| `tests/test_greet_ethanol.py` | 3 | Grain ethanol re-run with Indian energy (Round 1 PDF §5 level 4) -> fuels/pathways.csv. |
| `tests/test_grid_n1.py` | 9 | N1 grid layer: CEA monthly report parsers and state factor model. |
| `tests/test_grid_scenarios.py` | 4 | N1 future grid scenarios. |
| `tests/test_grid_store.py` | 2 | grid/store.py: the grid Parquet tables read through DuckDB give the same data as pandas. |
| `tests/test_grid_tod.py` | 4 | N1 time-of-day profile pi_h and charging profiles w_h. |
| `tests/test_indicators.py` | 6 | EF 3.1 indicators beyond GWP100 (engine/indicators.py, ingestion/etl/indicators.py): characterisation equals a hand |
| `tests/test_insights.py` | 5 | Insight generator (PDF §3, insights/rules.py): rule templates, no LLM; every number in a sentence comes from its |
| `tests/test_integration.py` | 7 |  |
| `tests/test_io_closure.py` | 4 | N5 spend-based input-output closure (engine/io_closure.py, ingestion/etl/exiobase.py): the power series equals the |
| `tests/test_label_tool.py` | 2 |  |
| `tests/test_lifecycle.py` | 6 | CS-A life cycle (engine/lifecycle.py, validation/cs_a_lifecycle.py): use phase, maintenance, ICCT benchmark. |
| `tests/test_logistics.py` | 4 | Logistics stage (engine/logistics.py, A-L-01..06). |
| `tests/test_materials_db.py` | 3 | Materials templates (steel by route, aluminium) -> integration checks -> Postgres -> matrix LCA. |
| `tests/test_mos_steel.py` | 3 | Steel by route (Ministry of Steel roadmap 2024) -> filled process template -> database. |
| `tests/test_offline.py` | 2 | api/offline.py: dashboard and API on one port for the offline image. |
| `tests/test_pcf.py` | 3 | N9 PCF summary export and supplier footprint summaries (exports/pcf.py). |
| `tests/test_ppac.py` | 3 | PPAC Ready Reckoner FY 2025-26 parser (N2 activity data). Skipped without the raw PDF. |
| `tests/test_provenance.py` | 4 | Provenance (PDF §3): document hashes are stamped on every value, processes and exchanges can be browsed and traced, |
| `tests/test_recycled.py` | 4 | engine/recycled.py: recycled content (PDF §3 Scenarios; BWMR rule 4(14) battery minimum as default). |
| `tests/test_sensitivity.py` | 8 | N4 data-gap ranking (PDF §4.4, Eq. 2; engine/sensitivity.py) and the grid pedigree badge (A-N1-15). |
| `tests/test_snapshot.py` | 2 | ingestion/snapshot.py: live result written, committed snapshot returned when the raw file is missing. |
| `tests/test_state_map.py` | 3 | State map (PDF §3): boundary ETL (ingestion/etl/geo_states.py) and POST /map. |
| `tests/test_uncertainty.py` | 6 | Monte Carlo (PDF §4.4, engine/uncertainty.py): n = 1 equals the deterministic engine, the fuel linearisation equals |
| `tests/test_usephase_gaprank.py` | 8 |  |
| `tests/test_validation_report.py` | 2 | Validation report (validation/report.py): method sensitivities behave as documented. |
| `tests/test_vault.py` | 5 | N8 confidential supplier vault (ingestion/vault.py): aggregates of >= 5 contributors only, no dominant one. |
| `tests/test_vehicle_production.py` | 4 | Manufacturing processes + vehicle production from BOM (engine/vehicle.py) for CS-A, in memory and via Postgres. |
| `tests/test_vehicles_cs_a.py` | 6 | CS-A vehicles: OEM specifications (tier 2) x GREET BOM structure (tier 3) -> BOM templates -> checks -> DB. |

## 5 Recorded AI extraction runs (26)

Files in `curation/runs/`. Replay any run on the Review queue page (`/tools/review`) or via `/review/runs/{run_id}/replay`.

| Run id | Document | Extractor | Tables (pages) | Summary |
|---|---|---|---|---|
| 20261208T071406-msil-integrated-report-2025-26-rule | msil-integrated-report-2025-26 | rule:brsr-p6-v1 | BRSR P6 Q1 p.163, BRSR P6 Q7 p.164 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 0, "flagged": 0, "clean": 10, "abstained": 0} |
| 20261208T071552-tata-motors-integrated-report-2024-25-rule | tata-motors-integrated-report-2024-25 | rule:brsr-p6-v1 | BRSR P6 Q1 p.229, BRSR P6 Q7 p.231, BRSR P6 Q7 p.236 | {"units": 3, "calls": 3, "values": 10, "hard_failed": 0, "flagged": 0, "clean": 10, "abstained": 0} |
| 20261208T080549-exide-iar-2025-26-gemini | exide-iar-2025-26 | gemini | BRSR P6 Q1 p.160, BRSR P6 Q7 p.160, BRSR P6 Q1 p.161, BRSR P6 Q7 p.163 | {"units": 4, "calls": 4, "values": 12, "hard_failed": 6, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T080732-jindal-steel-iar-2025-26-gemini | jindal-steel-iar-2025-26 | gemini | BRSR P6 Q7 p.70, BRSR P6 Q7 p.71, BRSR P6 Q7 p.72, BRSR P6 Q7 p.73, BRSR P6 Q7 p.74, BRSR P6 Q1 p.140, BRSR P6 Q7 p.141 | {"units": 7, "calls": 7, "values": 15, "hard_failed": 15, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261208T080738-minda-corp-brsr-2025-26-gemini | minda-corp-brsr-2025-26 | gemini | BRSR P6 Q1 p.35, BRSR P6 Q7 p.37 | {"units": 2, "calls": 2, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |
| 20261208T080839-nalco-ar-2025-26-gemini | nalco-ar-2025-26 | gemini | BRSR P6 Q1 p.102, BRSR P6 Q7 p.105 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 4, "flagged": 6, "clean": 0, "abstained": 0} |
| 20261208T080958-amara-raja-iar-2025-26-gemini | amara-raja-iar-2025-26 | gemini | BRSR P6 Q1 p.168, BRSR P6 Q1 p.169, BRSR P6 Q7 p.170, BRSR P6 Q7 p.171, BRSR P6 Q7 p.175 | {"units": 5, "calls": 5, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |
| 20261208T081049-minda-corp-ar-2025-26-gemini | minda-corp-ar-2025-26 | gemini | BRSR P6 Q1 p.203, BRSR P6 Q7 p.205 | {"units": 2, "calls": 2, "values": 6, "hard_failed": 2, "flagged": 4, "clean": 0, "abstained": 4} |
| 20261208T081127-amara-raja-brsr-2025-26-gemini | amara-raja-brsr-2025-26 | gemini | BRSR P6 Q1 p.37, BRSR P6 Q1 p.38, BRSR P6 Q7 p.39, BRSR P6 Q7 p.40, BRSR P6 Q7 p.44 | {"units": 5, "calls": 5, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |
| 20261208T081503-jsw-steel-iar-2025-26-gemini | jsw-steel-iar-2025-26 | gemini | BRSR P6 Q1 p.178, BRSR P6 Q7 p.178 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 0, "flagged": 0, "clean": 10, "abstained": 0} |
| 20261208T081525-jindal-stainless-brsr-2025-26-gemini | jindal-stainless-brsr-2025-26 | gemini | BRSR P6 Q1 p.45, BRSR P6 Q7 p.48 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 2, "flagged": 8, "clean": 0, "abstained": 0} |
| 20261208T081551-sail-brsr-2025-26-gemini | sail-brsr-2025-26 | gemini | BRSR P6 Q1 p.33, BRSR P6 Q1 p.34, BRSR P6 Q7 p.37 | {"units": 3, "calls": 3, "values": 10, "hard_failed": 10, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261208T081736-motherson-ar-2025-26-gemini | motherson-ar-2025-26 | gemini | BRSR P6 Q1 p.207, BRSR P6 Q7 p.210 | {"units": 2, "calls": 2, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |
| 20261208T082150-sona-comstar-ar-2025-26-gemini | sona-comstar-ar-2025-26 | gemini | BRSR P6 Q1 p.100, BRSR P6 Q7 p.101, BRSR P6 Q1 p.106, BRSR P6 Q7 p.106 | {"units": 4, "calls": 4, "values": 10, "hard_failed": 4, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T082339-bharat-forge-iar-2025-26-gemini | bharat-forge-iar-2025-26 | gemini | BRSR P6 Q1 p.87, BRSR P6 Q7 p.88, BRSR P6 Q1 p.94, BRSR P6 Q7 p.94 | {"units": 4, "calls": 4, "values": 10, "hard_failed": 4, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T082406-tata-steel-brsr-2025-26-gemini | tata-steel-brsr-2025-26 | gemini | BRSR P6 Q1 p.44, BRSR P6 Q7 p.47 | {"units": 2, "calls": 2, "values": 28, "hard_failed": 22, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T082802-hindalco-iar-2025-26-gemini | hindalco-iar-2025-26 | gemini | BRSR P6 Q1 p.155, BRSR P6 Q7 p.155, BRSR P6 Q7 p.161, BRSR P6 Q7 p.162, BRSR P6 Q1 p.254, BRSR P6 Q7 p.255 | {"units": 6, "calls": 6, "values": 14, "hard_failed": 14, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261208T082820-hindalco-brsr-2025-26-gemini | hindalco-brsr-2025-26 | gemini | BRSR P6 Q1 p.19, BRSR P6 Q7 p.20 | {"units": 2, "calls": 2, "values": 14, "hard_failed": 14, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261208T083039-vedanta-iar-2025-26-gemini | vedanta-iar-2025-26 | gemini | BRSR P6 Q1 p.204, BRSR P6 Q7 p.205 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 10, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261208T083104-bosch-brsr-2025-26-gemini | bosch-brsr-2025-26 | gemini | BRSR P6 Q1 p.26, BRSR P6 Q7 p.28, BRSR P6 Q7 p.29 | {"units": 3, "calls": 3, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |
| 20261208T083258-tata-steel-iar-2025-26-gemini | tata-steel-iar-2025-26 | gemini | BRSR P6 Q1 p.115, BRSR P6 Q7 p.118 | {"units": 2, "calls": 2, "values": 22, "hard_failed": 16, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T083432-msil-integrated-report-2025-26-gemini | msil-integrated-report-2025-26 | gemini | BRSR P6 Q1 p.163, BRSR P6 Q7 p.164 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 2, "flagged": 0, "clean": 8, "abstained": 0} |
| 20261208T083654-tata-motors-integrated-report-2024-25-gemini | tata-motors-integrated-report-2024-25 | gemini | BRSR P6 Q1 p.229, BRSR P6 Q7 p.231, BRSR P6 Q7 p.236 | {"units": 3, "calls": 3, "values": 10, "hard_failed": 0, "flagged": 0, "clean": 10, "abstained": 0} |
| 20261208T125906-uno-minda-iar-2025-26-gemini | uno-minda-iar-2025-26 | gemini | BRSR P6 Q1 p.304, BRSR P6 Q7 p.307 | {"units": 2, "calls": 2, "values": 10, "hard_failed": 4, "flagged": 0, "clean": 6, "abstained": 0} |
| 20261208T130100-endurance-ar-2025-26-gemini | endurance-ar-2025-26 | gemini |  | {"units": 0, "calls": 0, "values": 0, "hard_failed": 0, "flagged": 0, "clean": 0, "abstained": 0} |
| 20261209T155652-endurance-brsr-2025-26-gemini | endurance-brsr-2025-26 | gemini | BRSR P6 Q7 p.19, BRSR P6 Q1 p.51, BRSR P6 Q7 p.53, BRSR P6 Q1 p.54, BRSR P6 Q7 p.54 | {"units": 5, "calls": 5, "values": 6, "hard_failed": 0, "flagged": 6, "clean": 0, "abstained": 4} |

## 6 Gold set by document (350 rows, 182 values, 21 documents)

| Document | Rows | Values | PDF pages | Notes recorded |
|---|---|---|---|---|
| exide-iar-2025-26 | 20 | 10 | 160, 161, 163 | cleared at merge: entered value was the renewable subtotal (A+B+C); total is on p.161 |
| jindal-steel-iar-2025-26 | 40 | 10 | 70, 71, 72, 73, 74, 140, 141 | cleared at merge: narrative chapter, not the BRSR table (same quantity on p.141) / cleared at merge: same value labelled on p.141 / printed unit says tonnes but values are million t: p.72 gives 3,56,27,169.20 / 6,86,519.60 t |
| minda-corp-brsr-2025-26 | 10 | 6 | 35, 37 |  |
| nalco-ar-2025-26 | 10 | 10 | 102, 105 |  |
| amara-raja-iar-2025-26 | 26 | 6 | 168, 169, 170, 171, 175 | corrected on page check: 19.57/19.15 is per rupee of turnover; physical-output row printed as "-" on the next page |
| minda-corp-ar-2025-26 | 10 | 6 | 203, 205 |  |
| amara-raja-brsr-2025-26 | 26 | 6 | 37, 38, 39, 40, 44 | corrected on page check: 19.57/19.15 is per rupee of turnover; physical-output row printed as "-" on the next page |
| jsw-steel-iar-2025-26 | 10 | 10 | 178 |  |
| jindal-stainless-brsr-2025-26 | 10 | 10 | 45, 48 |  |
| sail-brsr-2025-26 | 14 | 10 | 33, 34, 37 |  |
| motherson-ar-2025-26 | 10 | 6 | 207, 210 |  |
| sona-comstar-ar-2025-26 | 20 | 10 | 100, 101, 106 |  |
| bharat-forge-iar-2025-26 | 20 | 10 | 87, 88, 94 |  |
| tata-steel-brsr-2025-26 | 10 | 10 | 44, 47 |  |
| hindalco-iar-2025-26 | 32 | 10 | 155, 161, 162, 254, 255 |  |
| hindalco-brsr-2025-26 | 10 | 10 | 19, 20 |  |
| vedanta-iar-2025-26 | 10 | 10 | 204, 205 |  |
| bosch-brsr-2025-26 | 16 | 6 | 26, 28, 29 |  |
| tata-steel-iar-2025-26 | 10 | 10 | 115, 118 |  |
| uno-minda-iar-2025-26 | 10 | 10 | 304, 307 |  |
| endurance-brsr-2025-26 | 26 | 6 | 19, 51, 53, 54 |  |

## 7 Commit history (41 commits)

`git show --stat <hash>` lists the files of each.

| # | Commit | Date | Message | Tag |
|---|---|---|---|---|
| 1 | `ebc3147` | 2026-12-06 | Day 1: scaffold, frozen contracts, schema, engine core, API and dashboard shell |  |
| 2 | `e64984d` | 2026-12-06 | N1: state grid factors FY2025-26 from CEA data |  |
| 3 | `3c32bbd` | 2026-12-06 | N1: state T&D losses (lambda) from CEA General Review 2025 |  |
| 4 | `cd91ee5` | 2026-12-06 | N1: future grid scenarios and time-of-day charging profiles |  |
| 5 | `b3de2d5` | 2026-12-06 | N2: E20 feedstock pathways with LUC toggle, CNG mix with methane slip |  |
| 6 | `4fc4ffb` | 2026-12-06 | N2: captive coal power in metals (CEA General Review Table 5.5) |  |
| 7 | `32acc8a` | 2026-12-06 | sources: merge duplicate icct-global-lca-2021 row; RED II as tier 3 CC-BY-4.0 (fixes check_sources CI) |  |
| 8 | `6c16df9` | 2026-12-06 | Materials: CCTS GEI, steel by route (MoS 2024), aluminium (CCTS + captive), GREET 2025 re-run with Indian electricity |  |
| 9 | `572c5f8` | 2026-12-06 | N2: grain ethanol re-run with Indian energy (GREET 2025 dry mill + CEA coal/grid) |  |
| 10 | `5f72892` | 2026-12-06 | CS-A vehicles: OEM specs (Dzire petrol/CNG, City e:HEV, Tigor EV) x GREET2 Car BOM structure |  |
| 11 | `61ff2af` | 2026-12-07 | Life cycle engine, Contribute flow, provenance, openLCA export, integration rules, Brightway check |  |
| 12 | `75a3538` | 2026-12-08 | Commit derived data so a clean clone runs: data/processed + snapshots of run-time ETL readers; remaining-work checklist |  |
| 13 | `04e1804` | 2026-12-08 | README: current status, link to the remaining-work checklist and docs, data section |  |
| 14 | `ccb9bd8` | 2026-12-08 | Raw source documents under DVC (Google Drive remote): data/raw.dvc, 50 files, 407 MB |  |
| 15 | `2ca615e` | 2026-12-08 | Recycled content: battery at the BWMR minimum by default, Scenarios slider as a floor for battery, steel and aluminium |  |
| 16 | `2318c62` | 2026-12-08 | Fossil, biogenic and land-use GHGs reported separately (ghg_split); CBG slip at the non-fossil CH4 GWP |  |
| 17 | `cd99e7f` | 2026-12-08 | Cut-off rule check (PDF §4.1): all CS-A cars pass, ~0.2 % of mass and GWP; in the validation report |  |
| 18 | `82276a8` | 2026-12-08 | N9 PCF summary export, supplier footprints per component (cradle to gate), ICAT data-gap list as CSV |  |
| 19 | `e35fa67` | 2026-12-08 | N8 confidential supplier vault: separate schema, aggregates of >= 5 contributors with dominance rule, Contribute route and card |  |
| 20 | `cef744b` | 2026-12-08 | Data-collection framework and scalability roadmap documents (PDF §6.1, §7); vault electricity uses nearest grid year |  |
| 21 | `7e5c4aa` | 2026-12-08 | Grid layer read through DuckDB (grid/store.py), as the PDF stack table says |  |
| 22 | `a9be209` | 2026-12-08 | Insight generator checked against live results (209 sentences, 0 failures); likelihood word from the shown percent; a/an agreement |  |
| 23 | `990c1f2` | 2026-12-08 | Offline demo image: dashboard and API on one port, self-seeding, warmed results; .dockerignore keeps raw data and credentials out |  |
| 24 | `5553db4` | 2026-12-08 | Diesel fuel pathway (ICCT 2021 Table A.18 India diesel, B0): use phase, Monte Carlo, GHG split, data-quality badge |  |
| 25 | `492f638` | 2026-12-08 | README: assumptions register count (151) |  |
| 26 | `1c0ac9b` | 2026-12-08 | N3 verified AI curation: BRSR P6 page selection, Gemini extraction (cached, throttled), checks, triangulation, review queue page and API, recorded runs with replay, gold-set scorer |  |
| 27 | `50b6792` | 2026-12-08 | v1.0.0: N3 Gemini runs on 23 reports, CAFE III cross-check, EF 3.1 flow UUIDs, release metadata |  |
| 28 | `7165e87` | 2026-12-08 | Logistics stage, CS-C body materials, e-3W vs CNG auto, CAFE revised draft; v1.0.0 release record | v1.0.0 |
| 29 | `eeb2438` | 2026-12-08 | Record Zenodo DOI 10.5281/zenodo.24971625 for v1.0.0 (About page, CITATION.cff, README badge) |  |
| 30 | `e361e35` | 2026-12-08 | e-3W on the Compare page: case selector, vehicle profiles applied by the API |  |
| 31 | `3625472` | 2026-12-08 | v1.0.1 release record (CITATION.cff, data/release.json; README badge on the concept DOI) | v1.0.1 |
| 32 | `8aadd38` | 2026-12-08 | Record Zenodo DOI 10.5281/zenodo.24973759 for v1.0.1 |  |
| 33 | `46924c1` | 2026-12-08 | N3: find BRSR Principle 6 by its numbered Q1/Q7 question (Uno Minda), re-run Uno Minda and Endurance |  |
| 34 | `d42d095` | 2026-12-09 | Sign-off support, demo readiness and citation fixes |  |
| 35 | `5f971e7` | 2026-12-09 | N3: Endurance BRSR FY 2025-26 extracted; N5 cost-share sources registered |  |
| 36 | `468f482` | 2026-12-09 | N5: spend-based input-output closure of the truncated supply chain (EXIOBASE 3 India) |  |
| 37 | `7188689` | 2026-12-09 | Pedigree must agree with the source (A-INT-05); synthetic label; documents regenerated |  |
| 38 | `e763ace` | 2026-12-09 | Sign-off of every source: 11 sources, 353 values (data/signoffs.csv) |  |
| 39 | `5c14295` | 2026-12-10 | EF 3.1 indicators beyond GWP100: particulate matter, acidification, water use, minerals and metals; v1.0.2 | v1.0.2 |
| 40 | `467c5aa` | 2026-12-10 | v1.0.2 DOI 10.5281/zenodo.25021793 (Zenodo); final offline bundle noted |  |
| 41 | `316e81d` | 2026-12-10 | N3 gold set labelled: 182 values from 21 reports, AI extraction scored |  |

## 8 Documentation files (`docs/`)

| File | Title | Lines |
|---|---|---|
| [assumptions_register.csv](../docs/assumptions_register.csv) | CSV form of the register | 208 |
| [assumptions_register.md](../docs/assumptions_register.md) | BharatLCA-Auto: assumptions register | 332 |
| [cafe_cross_check.md](../docs/cafe_cross_check.md) | CAFE III cross-check: life-cycle evidence vs super credits and neutrality factors | 61 |
| [cs_c_body_materials.md](../docs/cs_c_body_materials.md) | CS-C body materials: lighter body-in-white vs its production emissions | 127 |
| [cs_e3w.md](../docs/cs_e3w.md) | e-3W case: L5 electric three-wheeler vs CNG auto-rickshaw | 61 |
| [data_collection_framework.md](../docs/data_collection_framework.md) | BharatLCA-Auto: data-collection framework | 190 |
| [demo_script.md](../docs/demo_script.md) | BharatLCA-Auto: Grand Finale demo script (8 minutes) | 52 |
| [ef31_indicators.md](../docs/ef31_indicators.md) | EF 3.1 indicators beyond climate change | 135 |
| [methodology.md](../docs/methodology.md) | BharatLCA-Auto: methodology | 163 |
| [n5_io_closure.md](../docs/n5_io_closure.md) | N5: closing the truncated supply chain with EXIOBASE India | 54 |
| [remaining_work.md](../docs/remaining_work.md) | BharatLCA-Auto: remaining work to the Grand Finale | 152 |
| [scalability_roadmap.md](../docs/scalability_roadmap.md) | BharatLCA-Auto: scalability roadmap | 149 |
| [validation_report.md](../docs/validation_report.md) | BharatLCA-Auto: validation report | 189 |
