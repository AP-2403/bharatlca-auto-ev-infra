# BharatLCA-Auto: methodology

Team D4C (TM-3B66757FA4B), Techfest 2026-27 IIT Bombay, Green Auto India. Version 0.9 (draft for v1.0), 7 December 2026.

This document states how BharatLCA-Auto computes life-cycle results for Indian cars, following Part B of our
Round 1 submission (§4 LCA framework). Every modelling choice carries an assumption ID (A-…). The full
register, generated from the code where each assumption is applied, is in
[assumptions_register.md](assumptions_register.md) (the count is at the top of that file; CSV: [assumptions_register.csv](assumptions_register.csv)).
Sources are listed in [data/sources.csv](../data/sources.csv) (tier 1 to 3, licence checked in CI).

## 1 Goal and scope (PDF §4.1)

| Item | Choice |
|---|---|
| Standards | ISO 14040/14044; carbon footprint per ISO 14067. Attributional; marginal views only as labelled sensitivities. |
| Functional unit | 1 vehicle-km of a defined compact car over 15 years and 1.5 lakh km (adjustable); also per vehicle and per kWh of battery (A-U-01). |
| Boundary | Cradle to grave: materials, components and battery, assembly, logistics (inbound, distribution to the dealer, import shipping), use (energy, fuel, maintenance), end of life. |
| Cut-off | Flows below 1 % of mass, energy and GWP, summing to under 5 %. Unidentified 'other' mass must stay below 1 % per vehicle (A-M-18). |
| Allocation | System expansion where defensible, otherwise physical. End of life: cut-off by default, Circular Footprint Formula (CFF) as an option (A-U-08, A-N7-06). |
| Impact method | GWP100, IPCC AR6 (CH4 29.8, N2O 273, HFC-134a 1,530, CF4 7,380, SF6 25,200), headline indicator. |
| Other indicators | EF 3.1 particulate matter, acidification, water use (AWARE, India factor) and minerals and metals, representative (PDF Table 4): pollutant-to-CO2 ratios from Indian BRSRs (power, steel, aluminium, assembly) and EXIOBASE 3, BS VI and GREET vehicle operation, BOM element content; deterministic (A-IND-01..08, [ef31_indicators.md](ef31_indicators.md)). |

## 2 Calculation engine (PDF §4.3)

Results use the matrix formulation s = A⁻¹f, h = CBs (engine/lca.py). Processes carry a state and a year; a
scenario rebuilds only the affected columns. The life cycle of one vehicle (engine/lifecycle.py) is

    GHG_life = production + distribution + use + maintenance + n_rep x traction battery + end of life

**Production** (engine/vehicle.py). Bill of materials × catalogue material routes, plus OEM plant energy and
traction-battery cells and pack. Indian material routes: crude steel by route from the Ministry of Steel
(A-M-01..03), primary and secondary aluminium calibrated to CCTS gate-to-gate intensities (A-M-04..08), the GREET
2025 automotive steel, aluminium, plastics and copper processing chains with their final electricity re-based
to India (A-M-09..15). Imported battery materials and cells keep GREET values on the exporting country's grid
(A-M-16, A-M-20). OEM plant energy comes from company BRSR Scope 1 and 2 per vehicle (A-M-23..26).

**Distribution (logistics)** (engine/logistics.py). The OEM's own Scope 3 Category 4 disclosure per vehicle where
there is one: Maruti Suzuki FY 2025-26, 522,056 t CO2e (GLEC) over 2.32 million vehicles dispatched = 225 kg CO2e
per car (gap-filling level 1, A-L-01). Otherwise bottom-up: inbound parts by road at TERI's payload-adjusted truck
factors (30-39 g CO2/t-km, x 1.225 well-to-wheel), plant to dealer by car carrier (India GHG Program HDV
0.7375 kg CO2/km shared by 7.06 cars per trip) and by rail (India GHG Program 0.00996 kg CO2/t-km) at the OEM's
rail share, and imported cells by sea (GREET bulk carrier 2.0 g CO2e/t-km, up to 5x for container freight)
(A-L-02..06). About 125 kg CO2e per car bottom-up; the gap to Maruti's 225 kg is the method difference between a
disclosed company total and a modelled single car.

**Use phase, BEV**, Eq. (1):

    GHG_use = Σ_y d_y · e_lab · ρ / η_ch · Σ_h w_h · EF_s,y · π_h / (1 − λ_s,y)

with e_lab the wall-socket energy (A-V-04), ρ the real-world factor from the ICCT India review (A-U-02), w_h the
charging profile (home night by default, A-U-11, A-N1-13), EF_s,y the state consumption-based factor from the CEA
CO2 Baseline Database v22 with imports at the national pool mix (A-N1-01..05), π_h the national time-of-day
profile from Grid-India SCADA (A-N1-11, A-N1-12), and λ the CEA T&D loss (A-N1-06, A-N1-07). The station factor
is multiplied by the life-cycle factor 1.063 for the fuel upstream (A-U-03). Future grids follow CEA/NEP
trajectories as slow, planned and accelerated scenarios, reported side by side (A-N1-08..10).

**Use phase, ICE, CNG and hybrid**: GHG_use = Σ_y d_y · FC · ρ · [(1 − b) WTW_fossil + b WTW_bio,p], with E20 at 14.1 %
ethanol by energy and the PPAC feedstock mix including ILUC (A-U-04, A-N2-01..04, A-N2-10..13), CNG at the PPAC
domestic/LNG split with 0.5 % downstream methane slip (A-U-05, A-N2-05).

**Maintenance**: GREET lifetime replacements of tyres, 12 V batteries and fluids, scaled to the lifetime
(A-U-06), plus mobile air-conditioning refrigerant: 0.7 kg HFC-134a, first-fill loss 0.5 % and 20 % of the
charge per year topped up at service, the IPCC 2006 developing-country defaults (A-N7-10..12). Expected
traction-battery replacements: 0 (A-U-07).

**End of life (N7)** (engine/eol.py). The share of cars treated formally by RVSFs equals the ELV Rules 2025
steel EPR minimum in the end-of-life year (8 % to FY 2029-30, 13 % to 2034-35, 18 % after; A-N7-01). Formal
dismantling and shredding uses GREET's vehicle-disposal electricity (A-N7-02). The remaining A/C charge is
vented unless recovered: 0 % informally, 50 % at an RVSF, whose rules require gases to be drained and
collected (A-N7-13). Under the CFF option, recovered steel and aluminium are credited against BF-BOF steel and
primary aluminium with A = 0.2 (A-N7-03, A-N7-06), and BEV traction batteries are collected at the BWMR 2022
minimum of 70 % and recycled hydrometallurgically (A-N7-05, A-N7-07). Informal metal recovery is provisional at
95 % (A-N7-04).

**Recycled content** (engine/recycled.py). Traction batteries contain at least the BWMR rule 4(14) minimum for the
purchase year (5 % from FY 2027-28, rising to 20 % from 2030-31), counted on cell mass. The recycled share carries the
hydrometallurgical recycling burden instead of virgin production: the full difference under cut-off, A = 0.2 of it
under the CFF (A-N7-15, A-N7-17). The Scenarios slider sets a floor, "at least r recycled", for the battery and for
steel (scrap EAF) and aluminium (secondary ingot); r = 0 is the default, as India has no minimum for vehicle metals
(A-N7-16, A-N7-18, A-N7-19).

**GHG split** (PDF §4.1). Every result reports fossil, biogenic and land-use GHGs separately; they sum to the
total in every Monte Carlo run. Land use is the ethanol ILUC term (and any LCI land-use CO2), biogenic is biogenic
methane (CBG slip at the non-fossil CH4 GWP of 27.0), and fossil is the rest, N2O and F-gases included (A-U-20,
A-N2-14).

**Time.** Only the use-phase grid is time-explicit; fuels and all background processes stay at the base year
(A-U-09).

## 3 Uncertainty and data-gap ranking (PDF §4.4)

**Monte Carlo** (engine/uncertainty.py). Each exchange's pedigree scores are converted to a log-normal geometric
standard deviation; n = 1,000 runs with common random numbers, so every alternative in a comparison sees the same
draws. Real-world factor ρ is triangular (A-U-15); fuel pathway rows are log-normal (A-U-16). The grid is a
scenario, not sampled (A-U-17). BOM masses, lab energy, lifetime and km are declared inputs (A-U-20), and so is the
A/C refrigerant (A-N7-14). Results are the median, the 90 % interval and P(A < B).

**Data-gap ranking**, Eq. (2) (engine/sensitivity.py). Morris screening on all parameters, then Sobol total
indices (Saltelli/Jansen, N = 512) on grouped parameters (A-G-01, A-G-04, A-G-05):

    Priority_i = S_T,i · (DQI_i − 1) / 4 / κ_i

with DQI the mean pedigree score of the group (1 best, 5 worst) and κ its collection-cost class (1 public data
to 5 measurement campaign; data/gap_cost_class.csv, A-G-02). This is a screening heuristic, not a formal
value-of-information estimate. Current top three gaps:

| Case | Rank 1 | Rank 2 | Rank 3 |
|---|---|---|---|
| A, four cars (147 parameters, 33 groups) | CNG pathway (GAIL, ONGC, PNGRB data) | petrol pathway (refinery GHG) | real-world factor ρ (fleet campaign) |
| B, battery packs (131 parameters, 20 groups) | NMC-811 cathode supplier data | cell manufacturing | second-life displacement |

## 4 Validation (PDF §4.5)

Full results, including the consistency checks and the method sensitivities (allocation, end-of-life formula,
grid basis), are in [validation_report.md](validation_report.md), generated by `python -m validation.report`.

**Case study A** (validation/cs_a_lifecycle.py): Dzire petrol-E20, Dzire CNG, City strong hybrid and Tigor BEV in
Karnataka, Maharashtra and Uttar Pradesh (chosen by grid factor, A-U-10), purchase years 2026 and 2030.

| Car (Maharashtra 2026, planned grid) | g CO2e/km | ICCT India review range (mean) | |
|---|---|---|---|
| Dzire petrol-E20 | 186 | ICE sedan 122-285 (208) | within |
| Dzire CNG | 199 | ICE sedan 122-285 (208) | within |
| City e:HEV | 188 | HEV sedan 92-242 (158) | within |
| Tigor BEV | 162 | BEV sedan 90-325 (211) | within |

BEV against petrol: −37.9 % in Karnataka, −12.8 % in Maharashtra, −1.4 % in Uttar Pradesh (2026, planned grid);
ICCT reports −26 % to +14 % for sedans and up to −38 % for hatchbacks.

**Case study B** (validation/cs_b_battery.py): LFP against NMC-811, imported cells, cut-off: 84 [67-107] and
90 [69-121] kg CO2e/kWh, P(LFP lower) = 67 %. Our GREET-default NMC622 pack is +28 % above GREET's 67.2
kg CO2e/kWh; at GREET's energy density and on GREET's US grid for cells the gap is +2 %, within the ±15 % target.

## 5 Data quality and provenance

Every exchange stores its source, the quoted page or span it rests on, and a pedigree score. ETL connectors
verify the SHA-256 of each source file and the exact quoted text before a value is used, and fail loudly if a
source changes (ingestion/etl/). Values that are provisional or name a data gap are marked in the register
(18 of 135). Each source is signed off by a reviewer on the Provenance page.

Values read by the AI-assisted extraction (N3) wait in the review queue until a signed-in person decides them. To
make that decision quick and explainable, written rules suggest the five pedigree scores, a decision and a note
for each value and give the reason for each (curation/assist.py, A-N3-11 and A-N3-12). The rules use only the
checks already run, the same quantity one year earlier in the same report and any second number the report gives
for the same quantity. The reviewer can change every score, and can ask a question about one value: the language
model answers from that value's record and the recorded page text, may propose a change, and applies nothing
(A-N3-14). An approval made from the suggestions is recorded under the reviewer's account and marked as assisted
in the audit log (A-N3-13). The rules never approve by themselves.

The approved values of one company and year become a process template that a second admin approves before
release: for a vehicle maker the plant-gate process per vehicle (A-N3-08), for a steel maker a crude-steel process
of that company, (Scope 1 + Scope 2) per tonne of crude steel (A-N3-15). The steel maker's process is a company
average over all its routes and includes purchased electricity, so it sits beside the Ministry of Steel route
values and does not replace them. One template uses the values of one document; where two documents of a company
report different boundaries, the reviewer chooses which to send (A-N3-16).

Conflicting sources for the same exchange are kept side by side: the value with the best mean pedigree score is
used (ties to the lower source tier) and the spread of the logarithms of all values is added to its uncertainty
(integration/conflicts.py, A-INT-01, A-INT-02). Every process carries its gap-filling level (1 Indian value at
matching state and year, 2 adjusted in time or place, 3 N3 disclosure, 4 international proxy with Indian energy,
5 flagged ML estimate). An integration check refuses a level better than the data allow, a product with several
suppliers is taken from the best level, then the same state, then the nearest year, and any result whose supply
chain contains a level-5 estimate is refused as a headline result (integration/gapfill.py, A-INT-03, A-INT-04).

## 6 Limitations

- Background processes outside India (imported cathode, cells, minor materials) keep GREET's US or China data
  (A-M-16, A-M-17).
- Informal end-of-life metal recovery is provisional: the only quantitative Indian study (Sharma & Pandey 2020) is
  paywalled (A-N7-04). Informal burning of oil, foam and rubber is not counted (A-N7-09).
- The A/C refrigerant default (about 4 t CO2e per car over 15 years) rests on IPCC 2006 defaults, not Indian
  measurement; the Table 7.9 low end gives about 1.8 t (A-N7-14).
- Charging profiles are design assumptions (A-N1-13); the time-of-day shape is held at the base year (A-N1-11).
- The openLCA export keeps BharatLCA flow UUIDs until EF 3.1 reference flows are loaded (A-X-01); it has been
  checked by rebuilding the LCA from the zip, and must still be test-imported in openLCA 2.x.
- AI-assisted curation (N3) is scored on 182 gold values from 21 reports labelled by one person (precision 80.2 %,
  recall 100 %); the target of 300 double-labelled values is not yet met.
- The EF 3.1 indicators beyond GWP100 are representative: ratios to CO2, not measured process inventories; no Monte
  Carlo; magnet rare earths, graphite and electronics metals are not characterised (A-IND-01..08).
- N5 (input-output closure) is spend-based and grows with price; it is an option, off by default (A-N5-01..06).
