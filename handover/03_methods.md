# 03 Methods: how every number is calculated

Last verified: 10 Dec 2026 at commit 316e81d.

This is a guide to the methods with pointers to the code and to the numbered assumptions (ids `A-<family>-<n>`, full
text in [../docs/assumptions_register.md](../docs/assumptions_register.md); 207 entries, families counted in
[08_reference_tables.md](08_reference_tables.md) section 3). The authoritative method text is
[../docs/methodology.md](../docs/methodology.md); where the two differ, the methodology and the code win.

## Contents
1. Goal and scope
2. The LCA engine
3. Life-cycle stages
4. N1: the state grid layer
5. N2: fuel pathways
6. Uncertainty, comparison and break-even
7. N4: data-gap ranking
8. N5: input-output closure
9. EF 3.1 indicators beyond climate
10. Data integration: conflicts, gap-filling, pedigree
11. Provenance check and sign-off
12. ETL modules: from documents to values
13. N3: AI extraction (summary)
14. Case studies
15. Contribution pipeline, vault, exports, insights

## 1 Goal and scope

| Item | Choice |
|---|---|
| Standards | ISO 14040/14044, ISO 14067; attributional |
| Functional unit | 1 vehicle-km of a defined compact car over 15 years and 1.5 lakh (150,000) km; also per vehicle and per kWh of battery (A-U-01) |
| Boundary | Cradle to grave: materials, components and battery, assembly, logistics, use (energy, fuel, maintenance), end of life |
| Cut-off | Flows below 1 % of mass, energy and GWP, under 5 % in total (checked by `validation/cutoff.py`) |
| End-of-life allocation | Cut-off by default; Circular Footprint Formula (CFF) as an option (A-U-08, A-N7-06) |
| Impact method | GWP100 (global warming potential over 100 years), IPCC AR6 factors (`db/seed/cf_ipcc_ar6_gwp100.csv`) |
| Other indicators | EF 3.1 particulate matter, acidification, water use, minerals and metals (section 9) |

## 2 The LCA engine

- Matrix formulation: scaling vector `s = A⁻¹ f`, impacts `h = C B s` (`engine/lca.py`). `A` is the technology matrix
  built from processes and their exchanges, `B` the emissions, `C` the characterisation factors.
- Processes carry a state code and a year; a scenario rebuilds only the affected columns (`engine/scenario.py`).
- The system is built from the templates (`engine/from_templates.py`) or from the database (`engine/from_db.py`).
- Independent check: the same system solved with Brightway 2.5 (`engine/bw.py`, `tests/test_bw.py`) agrees to
  machine precision (validation report, section 1).

## 3 Life-cycle stages

`GHG_life = production + distribution + use + maintenance + n_rep × traction battery + end of life`
(`engine/lifecycle.py`).

| Stage | Method | Code | Assumptions |
|---|---|---|---|
| Production | Bill of materials (BOM) × material routes from the catalogue, plus car-plant energy and battery cells and pack. Indian steel by route (Ministry of Steel), aluminium calibrated to Carbon Credit Trading Scheme (CCTS) intensities, GREET 2025 processing chains with electricity re-based to India; imported battery materials keep GREET values on the exporter's grid; plant energy from company BRSR Scope 1 and 2 per vehicle | `engine/vehicle.py`, `engine/battery.py` | A-M-01..26, A-V-*, A-B-* |
| Distribution | The maker's own Scope 3 Category 4 per car where disclosed (Maruti: 225 kg CO2e); otherwise inbound road freight, car carrier, rail and sea for imported cells (about 125 kg) | `engine/logistics.py` | A-L-01..06 |
| Use, battery-electric | Eq. (1): yearly distance × lab energy × real-world factor ÷ charging efficiency × hourly charging profile × state grid factor for that year × time-of-day profile ÷ (1 − transmission loss); station factor × 1.063 for fuel upstream | `engine/usephase.py`, `grid/` | A-U-02, A-U-03, A-U-11, A-N1-* |
| Use, petrol/CNG/hybrid | Fuel use × real-world factor × well-to-wheel factor; E20 = 14.1 % ethanol by energy with the feedstock mix; CNG with domestic/LNG split and 0.5 % methane slip | `engine/usephase.py`, `fuels/` | A-U-04, A-U-05, A-N2-* |
| Maintenance | GREET lifetime replacements of tyres, 12 V batteries, fluids; air-conditioning refrigerant leakage (IPCC 2006 defaults) | `engine/lifecycle.py` | A-U-06, A-N7-10..12 |
| Battery replacement | Expected replacements: 0 | `engine/lifecycle.py` | A-U-07 |
| End of life (N7) | Share treated formally = the End-of-Life Vehicle Rules 2025 minimum for that year; dismantling energy from GREET; refrigerant vented unless recovered; under CFF, recovered metals credited; batteries collected at the Battery Waste Management Rules minimum | `engine/eol.py` | A-N7-01..09, A-N7-13 |
| Recycled content | Battery recycled content at the legal minimum for the purchase year; a slider sets a floor for battery, steel and aluminium | `engine/recycled.py` | A-N7-15..19 |

Every result also splits greenhouse gases into fossil, biogenic and land-use (A-U-20, A-N2-14). Only the use-phase
grid changes with time; fuels and background processes stay at the base year (A-U-09).

## 4 N1: the state grid layer (`grid/`)

- **State factors** (`grid/state_factors.py`, ETL `ingestion/etl/cea_baseline.py`, `cea_monthly.py`): station-level
  CO2 from the Central Electricity Authority (CEA) CO2 Baseline Database v22 gives a consumption-based factor per
  state, with imports at the national pool mix (A-N1-01..05).
- **Losses** (`ingestion/etl/cea_general_review.py`): state transmission and distribution loss from the CEA General
  Review (A-N1-06, A-N1-07).
- **Future grids** (`grid/scenarios.py`): slow, planned and accelerated trajectories from CEA / National Electricity
  Plan data, shown side by side, never sampled (A-N1-08..10).
- **Time of day** (`grid/tod_profiles.py`, ETL `ingestion/etl/grid_india_psp.py`): a national 15-minute profile from
  Grid-India data; charging profiles (home night, workplace solar noon, and others) are design assumptions
  (A-N1-11..13).
- Storage: Parquet files in `data/processed/`, read through DuckDB (`grid/store.py`).

## 5 N2: fuel pathways (`fuels/`)

- `fuels/e20.py`: petrol blended with ethanol; feedstock mix from Petroleum Planning & Analysis Cell (PPAC) data,
  per-feedstock pathways from GREET, indirect land-use change (ILUC) as a switch (A-N2-01..04, A-N2-10..13).
- `fuels/cng.py`: domestic gas and imported LNG split, methane slip (A-N2-05..).
- `fuels/diesel.py`: 95 g CO2e/MJ well-to-wheel (A-N2-15, A-N2-16).
- `fuels/captive_power.py`: captive power plants for material makers.
- Parameters: `fuels/pathways.csv`.

## 6 Uncertainty, comparison and break-even (`engine/uncertainty.py`)

- Each exchange has five pedigree scores (reliability, completeness, temporal, geographic, technological; 1 best,
  5 worst). `integration/pedigree.py` converts them to a log-normal geometric standard deviation.
- Monte Carlo: 1,000 runs with common random numbers, so every alternative in a comparison sees the same draws.
  The real-world factor is triangular (A-U-15); fuel pathway rows are log-normal (A-U-16); the grid is a scenario.
- Outputs: median, 90 % interval, probability that A is lower than B, and the break-even distance (the distance at
  which the electric car's higher production emissions are paid back).

## 7 N4: data-gap ranking (`engine/sensitivity.py`, `engine/gaprank.py`)

Morris screening, then Sobol total-order indices (SALib, N = 512) on grouped parameters. Eq. (2):

`Priority = Sobol total index × (mean pedigree score − 1) / 4 ÷ cost class`

Cost classes (1 public data to 5 measurement campaign) are in `data/gap_cost_class.csv` (A-G-01..05). Current top
three for the compact-car case: CNG supply chain, petrol refining, real-world energy use. Shown on the Data quality
page; CSV at `/quality/gaps.csv`.

## 8 N5: input-output closure (`engine/io_closure.py`, `ingestion/etl/exiobase.py`)

Process-based LCA leaves out services, capital goods and other small paths. N5 estimates them from EXIOBASE 3
(input-output tables for 2024, product-by-product): total multiplier `m = f (I − A)⁻¹` by power series; the part
already covered by the process model is removed path by path (`data/n5_coverage.csv`), leaving 0.274 kg CO2e per
euro for India's motor-vehicle industry. It is multiplied by the car's price without tax
(`data/prices/vehicle_prices_mumbai.csv`, Mumbai ex-showroom averages; GST rates 18 %, 40 % and 5 % by car type;
RBI rate 90.5274 rupees per euro). Result: +1.5 t (Dzire petrol) to +4.3 t (City hybrid) CO2e per car. Off by
default (scenario flag `io_closure`; stage `supply_chain_io`). Assumptions A-N5-01..06;
document [../docs/n5_io_closure.md](../docs/n5_io_closure.md).

## 9 EF 3.1 indicators beyond climate (`engine/indicators.py`, `ingestion/etl/indicators.py`)

Four indicators of the EU Environmental Footprint method 3.1: particulate matter, acidification, water use (AWARE
factors, India 29.4), minerals and metals. Method: for each process class, the ratio of pollutant to CO2 from Indian
company reports (NTPC for power, Tata Steel, Hindalco, a Maruti-based assembly composite) or from EXIOBASE, applied
to the process's CO2; use phase from grid CO2 × NTPC ratios (electric) or fuel-chain ratios plus exhaust limits
(BS VI NOx 0.06 g/km) and GREET brake and tyre wear; minerals from the element content of the bill of materials.
Deterministic only (no Monte Carlo). Factors: `data/processed/indicator_factors.json`. Assumptions A-IND-01..08;
document [../docs/ef31_indicators.md](../docs/ef31_indicators.md).

## 10 Data integration (`integration/`)

- **Conflicting sources** (`conflicts.py`): all values are kept; the best mean pedigree score is used and the spread
  is added to its uncertainty (A-INT-01, A-INT-02).
- **Gap-filling levels** (`gapfill.py`): 1 Indian value at matching state and year; 2 adjusted in time or place;
  3 company disclosure through N3; 4 international proxy with Indian energy; 5 flagged estimate. A result whose
  supply chain contains level 5 is refused as a headline (A-INT-03, A-INT-04).
- **Pedigree rule** (A-INT-05): a value from a tier-3 (international) source cannot score better than 3 on
  geography; synthetic data is exempt.
- `units.py` (unit conversion with pint), `validate.py` (schema checks), `geo.py` (state codes).

## 11 Provenance check and sign-off

- Every exchange points to a provenance record: source, document hash, page, quoted span, extractor, approver.
- `python -m ingestion.provenance_check` (A-PV-01) compares every database value with its template and looks for
  the quoted numbers on the cited PDF page; output `data/processed/provenance_check.json`. All 353 pass.
- Sign-off (`ingestion/signoffs.py`, A-PV-02): a reviewer approves a whole source on the Provenance page; the
  approval is stored in `data/signoffs.csv` with a fingerprint of that source's values and re-applied when the
  database is seeded, only while the fingerprint still matches. Synthetic sources cannot be signed off (the API
  answers 409).

## 12 ETL modules: from documents to values (`ingestion/etl/`)

Each reader checks the SHA-256 of its source file and the quoted text before using a value, and fails loudly if the
document changed. One-line descriptions of all of them are in [08_reference_tables.md](08_reference_tables.md),
section 1. By topic:

| Topic | Modules |
|---|---|
| Grid | `cea_baseline.py`, `cea_monthly.py`, `cea_general_review.py`, `grid_india_psp.py` |
| Materials | `mos_steel.py` (Ministry of Steel), `aluminium.py`, `ccts.py`, `greet.py`, `catalogue.py` |
| Vehicles and batteries | `vehicles_in.py`, `bom_cs_a.py`, `greet_car.py`, `greet_battery.py`, `manufacturing.py`, `brsr.py` |
| Fuels | `ppac.py`, `greet_ethanol.py` |
| End of life | `eol_n7.py`, `icct_eol.py`, `ipcc_mac.py` |
| Other | `ef31.py` (EF 3.1 package), `exiobase.py` (N5 and pollutants), `indicators.py`, `geo_states.py` |

`ingestion/snapshot.py` stores what the readers return in `data/processed/snapshot/`, so a clone without raw
documents still runs.

## 13 N3: AI extraction (summary)

Page selection with pdfplumber → one Gemini call per table with a fixed output schema → automatic checks (unit,
range, verbatim quote, value inside the quote, in-report balance) → comparison with a rule-based parser →
review queue → approval. Detail, results and the gold set: [05_ai_extraction_and_gold_set.md](05_ai_extraction_and_gold_set.md).

## 14 Case studies (`validation/`)

| Case | Script | Document |
|---|---|---|
| CS-A compact car, four powertrains, three states, two purchase years | `cs_a_lifecycle.py`, `cs_a_production.py` | validation report section 2 |
| CS-B battery pack per kWh | `cs_b_battery.py` | validation report |
| CS-C body materials | `cs_c_body.py` | [../docs/cs_c_body_materials.md](../docs/cs_c_body_materials.md) |
| Electric three-wheeler vs CNG auto | `cs_e3w.py` | [../docs/cs_e3w.md](../docs/cs_e3w.md) |
| CAFE III (fuel-economy rule) cross-check | `cafe_check.py` | [../docs/cafe_cross_check.md](../docs/cafe_cross_check.md) |
| Cut-off rule, insight sentences | `cutoff.py`, `insights_check.py` | validation report section 1 |

## 15 Contribution pipeline, vault, exports, insights

- **Contribute** (`ingestion/contribute.py`, Database > Add data): download a template, fill it, upload; schema and unit
  checks, a data-quality score, approval, inclusion in the next release (A-C-*).
- **Vault, N8** (`ingestion/vault.py`): suppliers' confidential entries; only aggregates of at least 5 contributors
  with none above 60 % are released (A-N8-01..04).
- **openLCA export** (`exports/openlca.py`): JSON-LD zip of processes and flows with EF 3.1 flow UUIDs (A-X-*).
- **PCF export, N9** (`exports/pcf.py`): product carbon footprint summary per vehicle and component (A-X-04, A-X-05).
- **Insights** (`insights/rules.py`): rule-based plain-language sentences from a Compare result; checked by
  `validation/insights_check.py` (A-I-*).
