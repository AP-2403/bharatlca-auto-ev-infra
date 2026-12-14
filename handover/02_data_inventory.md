# 02 Data inventory: every source and every file, labelled

Last updated: 14 Dec 2026 at commit 05a6919, by hand from the repository files (tables are exact; update them after data changes).

This file lists every data source the project registered, every raw document under `data/raw/` (versioned with DVC, Data Version Control, on a Google Drive remote; not in git), and every other data file in the repository.

## Contents
1. How the data is organised
2. Sources register (`data/sources.csv`)
3. Documents register (`data/documents.csv`)
4. Raw files folder by folder (`data/raw/`)
5. Raw files not in the documents register
6. Other data files in git
7. Adding or replacing a raw file

## 1 How the data is organised

- `data/sources.csv` is the register of sources: one row per publication or dataset. `tier` is the source quality tier (1 = Indian primary or official data, 2 = Indian secondary or peer-reviewed, 3 = international or model data such as GREET; see ../docs/methodology.md section 5). `layer` says which part of the model uses it. `status` says whether it is loaded.
- `data/documents.csv` links a source to its file(s) under `data/raw/` with the SHA-256 hash of each file. `primary` = 1 marks the main file of a source.
- `python scripts/check_sources.py` checks that every registered document exists and its hash matches; `python scripts/build_documents.py --check` checks the documents register is up to date. Both must pass before a commit.
- Raw files are NOT redistributed in git. Licences are in the `licence` column; GREET, EXIOBASE and the EF 3.1 package are downloaded by each user from their publishers under their own terms (see ../README.md, sections Data and Disclosures).
- Values extracted from the raw files are stored as small processed files under `data/processed/` (in git) and as rows of the PostgreSQL database (see 04_database_contents.md).

## 2 Sources register: 107 sources

Columns: id, title, publisher, layer, tier, licence, url, status, owner, notes. `Read by` lists code files that mention the source id.

### Layer: benchmark (2)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `icct-india-lca-2025` | Review of GHG life-cycle assessments of passenger cars in India | ICCT | 2 | citation-only | loaded | 1 | ingestion/etl/vehicles_in.py, validation/cs_a_production.py | rho; benchmark (PDF ref 1): ICCT ID-364 (Anup & Suman 2025); Tables 6-9, 16, 19; sha256 2b41d62a... |
| `icct-global-lca-2021` | A global comparison of the life-cycle GHG emissions of combustion engine and electric passenger cars (Jul 2021) | ICCT | 2 | citation-only | loaded | 1 |  | PDF ref 15: CS-A benchmark; N2 India Tables A.17 (molasses ethanol; petrol) |

### Layer: closure (6)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `exiobase3` | EXIOBASE 3 (IOT 2024 pxp) | EXIOBASE consortium | 3 | CC-BY-SA-4.0 | loaded | 2 | ingestion/etl/exiobase.py, ingestion/etl/indicators.py | N5: India motor-vehicle and electrical-machinery multipliers (ingestion/etl/exiobase.py) |
| `ieefa-ev-localisation-2026` | Beyond battery packs: Localisation in manufacturing EV components | Institute for Energy Economics and Financial Analysis (IEEFA) | 2 | citation-only | loaded | 1 |  | N5: indicative EV cost shares, Figure 1 p.6 (JMK Research) |
| `icra-pv-ev-2020` | ICRA Comment: Passenger Vehicles (February 2020) | ICRA Limited | 2 | citation-only | loaded | 1 |  | N5: ICE engine + gearbox + exhaust 30-35% of raw-material cost, p.3-4; RM ~80% of ex-factory price |
| `pib-gst-2-0-autos-2025` | GST rate rationalisation for automobiles (GST 2.0) from 22 September 2025 | Press Information Bureau (Ministry of Road Transport & Highways) | 1 | public-gov-publication | loaded | 0 |  | N5: GST 18 % small cars, 40 % other cars, 5 % EVs, no cess (A-N5-05) |
| `rbi-handbook-t135-2024` | Handbook of Statistics on Indian Economy: Table 135 exchange rate of the rupee (calendar-year average) | Reserve Bank of India | 1 | public-gov-publication | loaded | 0 |  | N5: 2024 average 90.5274 INR per EUR (A-N5-05) |
| `vehicle-prices-mumbai-2026-12` | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team | 3 | citation-only | loaded | 4 |  | N5: data/prices/vehicle_prices_mumbai.csv; official pages for Dzire LXi and City e:HEV, survey for the rest (A-N5-04) |

### Layer: components (20)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `acma` | Auto component industry data | Automotive Component Manufacturers Association | 2 | citation-only | to_download | 0 |  |  |
| `ieefa-acc-pli` | ACC-PLI battery manufacturing capacity status | IEEFA | 2 | citation-only | to_download | 0 |  | cell origin (PDF ref 4) |
| `greet-2025-rev1` | R&D GREET 2025 Rev1 (GREET1 + GREET2; vehicle BOMs; materials; fuel pathways) | Argonne National Laboratory | 3 | GREET-public | loaded | 1 | ingestion/etl/greet.py | Tier-3 proxy, re-run with Indian electricity (gap-filling level 4); zip sha256 a584c6d74b07147195853576a62e49874f81cf80a69d45f3c7da01b3d723cebc |
| `msil-dzire-brochure-2024` | Maruti Suzuki Dzire brochure (2024) technical specifications | Maruti Suzuki India Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/vehicles_in.py | CS-A petrol-E20 and CNG: kerb weight, MIDC (CMVR Rule 115) fuel efficiency, p.5; sha256 18d02a09...; 2024 is the model generation: the file on record is the brochure edition with artwork dated 25 Aug 2026 (PDF created 3 Nov 2026) |
| `tml-tigor-ev-brochure-2023` | Tata Tigor.ev brochure (MY2023) technical specifications | Tata Motors Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/vehicles_in.py | CS-A BEV: 26 kWh, ARAI range 315 km, p.24-25; sha256 3e97bc5c... |
| `hcil-city-brochure-2026` | Honda City brochure (Dec 2026) incl. City e:HEV specifications | Honda Cars India Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/vehicles_in.py | CS-A strong hybrid: kerb 1294 kg, 27.26 km/L (CMVR Rule 115), p.30; sha256 e0435a4f... |
| `tml-tigor-ev-owner-manual-2024` | Tata Tigor.ev Owner's Manual (Rev04 Mar 2024) technical information | Tata Motors Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/vehicles_in.py | CS-A BEV: kerb 1170-1190 kg, HV battery 75 Ah (24 kWh) 345 V, p.234-235; sha256 bfce455e... |
| `bharatlca-supplier-vault` | BharatLCA-Auto confidential supplier vault (published aggregates of >= 5 contributors) | BharatLCA-Auto contributors | 2 | CC-BY-4.0 | loaded | 0 | ingestion/vault.py | N8: only aggregates leave the vault (ingestion/vault.py) |
| `exide-iar-2025-26` | Exide Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Exide Industries Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `minda-corp-brsr-2025-26` | Minda Corporation Ltd Business Responsibility & Sustainability Report 2025-26 | Minda Corporation Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `amara-raja-iar-2025-26` | Amara Raja Energy & Mobility Ltd Integrated Annual Report 2025-26 (BRSR) | Amara Raja Energy & Mobility Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `minda-corp-ar-2025-26` | Minda Corporation Ltd Annual Report 2025-26 (BRSR) | Minda Corporation Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `amara-raja-brsr-2025-26` | Amara Raja Energy & Mobility Ltd Business Responsibility & Sustainability Report FY 2025-26 | Amara Raja Energy & Mobility Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `uno-minda-iar-2025-26` | Uno Minda Ltd Integrated Annual Report 2025-26 (BRSR) | Uno Minda Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `motherson-ar-2025-26` | Samvardhana Motherson International Ltd Annual Report 2025-26 (BRSR) | Samvardhana Motherson International Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `endurance-ar-2025-26` | Endurance Technologies Ltd Annual Report 2025-26 | Endurance Technologies Ltd | 2 | public-disclosure | superseded | 1 |  | No BRSR inside (placed on the website, p.63): superseded by endurance-brsr-2025-26 |
| `sona-comstar-ar-2025-26` | Sona BLW Precision Forgings Ltd (Sona Comstar) Annual Report 2025-26 (BRSR) | Sona BLW Precision Forgings Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `bharat-forge-iar-2025-26` | Bharat Forge Ltd Integrated Annual Report 2025-26 (BRSR) | Bharat Forge Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `bosch-brsr-2025-26` | Bosch Ltd Business Responsibility & Sustainability Report 2025-26 (stock-exchange filing) | Bosch Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `endurance-brsr-2025-26` | Endurance Technologies Ltd Business Responsibility & Sustainability Report FY 2025-26 | Endurance Technologies Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue); BRSR Core assured |

### Layer: energy (17)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `cea-co2-baseline-v22` | CO2 Baseline Database for the Indian Power Sector v22.0 | Central Electricity Authority | 1 | public-gov-publication | loaded | 2 | ingestion/etl/greet_ethanol.py, ingestion/etl/cea_baseline.py | Latest release (2026). Station-wise data -> state factors (N1). If unreachable use newest obtainable and record it in limitations. |
| `cea-co2-baseline-v21` | CO2 Baseline Database for the Indian Power Sector v21.0 | Central Electricity Authority | 1 | public-gov-publication | to_download | 0 |  | Fallback for v22 |
| `cea-co2-baseline-v20` | CO2 Baseline Database for the Indian Power Sector v20.0 | Central Electricity Authority | 1 | public-gov-publication | to_download | 0 |  | 0.727 tCO2/MWh FY2023-24 as cited in Round 1 |
| `cea-general-review` | CEA General Review (state consumption; T&D losses; inter-state exchange) | Central Electricity Authority | 1 | public-gov-publication | superseded | 0 | ingestion/etl/cea_general_review.py, ingestion/etl/aluminium.py | lambda_s;y and consumption-based mixing |
| `cea-nep` | National Electricity Plan Vol-I Generation (2022-32; notified 18.05.2023) | Central Electricity Authority | 1 | public-gov-publication | loaded | 1 |  | EF 0.548 (2026-27) and 0.430 (2031-32) incl. RE -> planned/accelerated scenarios; sha256 01f0dd82... |
| `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | 1 | public-gov-publication | loaded | 8 | scripts/build_documents.py | pi_h national time-of-day profile (relative shape only; transmission-connected generation); files 14.01.26/14.04.26/14.07.26/14.10.26_NLDC_PSP_*.xls |
| `ppac-ready-reckoner-2025-26` | PPAC Ready Reckoner FY 2025-26 (Tables 3.4 3.7 6.10 6.10A) | Petroleum Planning & Analysis Cell | 1 | public-gov-publication | loaded | 1 | ingestion/etl/ppac.py | N2: ethanol feedstock shares ESY 2022-23..2025-26; EBP %; domestic gas vs LNG; CNG sales; sha256 8ea5494b... |
| `ppac-consumption` | PPAC petroleum consumption and ethanol blending data | Petroleum Planning & Analysis Cell | 1 | public-gov-publication | superseded | 0 |  | E20 share; fuel volumes -> see ppac-ready-reckoner-2025-26 |
| `mopng-satat` | SATAT compressed biogas programme data | Ministry of Petroleum and Natural Gas | 1 | public-gov-publication | to_download | 0 |  | CBG share for CNG pathway (N2) |
| `mopng-gas` | Natural gas production and LNG import statistics | Ministry of Petroleum and Natural Gas | 1 | public-gov-publication | superseded | 0 |  | CNG source mix (N2) -> PPAC RR Table 3.4 |
| `iea-balances` | IEA world energy balances (India) | IEA | 3 | citation-only | to_download | 0 |  | fallback only |
| `cea-re-generation-2026-03` | Monthly Report of Renewable Generation - March 2026 (state-wise; April 2025-March 2026 cumulative) | Central Electricity Authority | 1 | public-gov-publication | loaded | 1 | ingestion/etl/cea_monthly.py | RE excl. large hydro by state for N1; sha256 d6586a7a... |
| `cea-psp-energy-2026-03` | Power Supply Position - Energy (Revised) - March 2026 | Central Electricity Authority | 1 | public-gov-publication | loaded | 1 | ingestion/etl/cea_monthly.py | State energy supplied FY2025-26 for consumption-based factors (N1); sha256 b029cefd... |
| `cea-general-review-2025` | All India Electricity Statistics (General Review 2025) - data for FY 2023-24 | Central Electricity Authority | 1 | public-gov-publication | loaded | 1 | ingestion/etl/cea_general_review.py, ingestion/etl/aluminium.py | Table 6.4 state T&D losses = lambda_s;y in Eq. (1); sha256 f710de8e...; Table 5.5 captive power by industry (N2 captive coal in metals) |
| `cea-ogm-2029-30-v2` | Report on Optimal Generation Capacity Mix for 2029-30 (Version 2.0) | Central Electricity Authority | 1 | public-gov-publication | loaded | 1 |  | EF 0.477 for 2029-30 = consistency check of NEP trajectory; sha256 266a461e... |
| `eu-red-ii-2018-2001` | Directive (EU) 2018/2001 (RED II) Annex III V VIII | European Union | 3 | CC-BY-4.0 | loaded | 1 |  | N2: ethanol pathway default values (Annex V) and ILUC (Annex VIII); LHV (Annex III); EU proxy for India -> geo pedigree 4; sha256 69b9cb44... |
| `ntpc-brsr-2025-26` | NTPC Ltd Business Responsibility and Sustainability Report FY 2025-26 (NSE filing 04 Aug 2026) | NTPC Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/indicators.py | EF 3.1 indicators: stack NOx, SOx, PM, water consumed and Scope 1, p.21 (A-IND-01) |

### Layer: eol (12)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `rvsf-registry` | Registered Vehicle Scrapping Facilities | MoRTH | 1 | public-gov-publication | to_download | 0 |  |  |
| `cpcb-epr-elv` | EPR portal - End-of-Life Vehicles Rules 2025 | CPCB | 1 | public-gov-publication | to_download | 0 |  | N7 defaults |
| `cpcb-epr-battery` | EPR portal - Battery Waste Management Rules 2022 | CPCB | 1 | public-gov-publication | to_download | 0 |  | N7 defaults |
| `mrai` | Recycling industry data | Material Recycling Association of India | 2 | citation-only | to_download | 0 |  |  |
| `icct-eol-india-2026` | End-of-life vehicles in India (ID-424) | ICCT | 2 | citation-only | loaded | 1 | ingestion/etl/eol_n7.py, ingestion/etl/icct_eol.py | EoL material split (PDF ref 5): Figure 5 p.12, 713 kg hatchback; sha256 3b3dc16e... |
| `moefcc-bwmr-2022` | Battery Waste Management Rules, 2022 (S.O. 3984(E), 22.08.2022) | Ministry of Environment Forest and Climate Change | 1 | public-gov-publication | loaded | 1 | ingestion/etl/eol_n7.py | N7 battery defaults: Schedule II (xii) EV four-wheeler collection 70 %; rule 10(4) recovery; rule 4(14) recycled content; principal notification without later amendments; sha256 a3bbaca580f49f61997989284172f9de732d62d9a0bcf4397317d4657a25e300 |
| `moefcc-bwmr-amend-2023` | Battery Waste Management (Amendment) Rules, 2023 (S.O. 4669(E), 25.10.2023) | Ministry of Environment Forest and Climate Change | 1 | public-gov-publication | loaded | 1 | ingestion/etl/eol_n7.py | Clause 11(c): EV four-wheeler row (xi) 80% -> 70% (A-N7-07); clause 11(b): three-wheeler targets; sha256 838b8d53f4342aab069194658e01a309e6a51664d64e95108c288f0dcd83294e |
| `moefcc-bwmr-amend-2024-2` | Battery Waste Management (Second Amendment) Rules, 2024 (S.O. 2374(E), 20.06.2024) | Ministry of Environment Forest and Climate Change | 1 | public-gov-publication | loaded | 1 | ingestion/etl/eol_n7.py | Rule 4(14) recycled-content table re-substituted; EV values 5/10/15/20 % unchanged (A-N7-08); sha256 2d4089926c0008339abc4b9cd800a2df97e831e858b4468b81939b1d5e202219 |
| `moefcc-bwmr-amend-2024-3` | Battery Waste Management (Third Amendment) Rules, 2024 (S.O. 5210(E), 03.12.2024) | Ministry of Environment Forest and Climate Change | 1 | public-gov-publication | loaded | 1 |  | Rule 13 penalties only (Jan Vishwas Act); no LCA-relevant change; sha256 47ce85f9d252126fdc80d270342ae7ecbe1b2a83531c7e68e496ce8e52c65051 |
| `giz-chintan-elv-2012` | The Story of a Dying Car in India: Understanding the Economic and Materials Flow of End-of-Life Vehicles | GIZ IGEP and Chintan Environmental Research and Action Group | 3 | citation-only | loaded | 1 |  | Qualitative informal-sector practices (Tables 2-3: metals sold to kabaris; foam/rubber burned or dumped; oil burned; A/C gas released): A-N7-04 direction, A-N7-09 gaps; no recovery yields; sha256 ca4c381af7f3ae893f5da59454c627fd86fb71ac4e6a776385206569c8e3068a |
| `ipcc-2006-v3-ch7` | 2006 IPCC Guidelines for National Greenhouse Gas Inventories, Vol. 3 Ch. 7: Emissions of Fluorinated Substitutes for Ozone Depleting Substances | IPCC NGGIP | 1 | citation-only | loaded | 1 | ingestion/etl/ipcc_mac.py | Mobile A/C: Table 7.9 (charge, emission factors, end-of-life) and Box 7.4 (Tier 2a MAC example), pp. 7.52-7.57; sha256 8bb3a9c3... |
| `morth-rvsf-rules-2021` | Motor Vehicles (Registration and Functions of Vehicle Scrapping Facility) Rules, 2021 (G.S.R. 653(E), 23.09.2021) | Ministry of Road Transport and Highways | 1 | public-gov-publication | loaded | 1 | ingestion/etl/ipcc_mac.py | Depollution: rule 10(xx) gases drained and collected; rule 13(8)(b) certified de-polluting equipment (A-N7-13); sha256 221c2b23... |

### Layer: geography (1)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `datameet-maps-states` | India state and union territory boundaries (States/Admin2 shapefile) | DataMeet India community | 3 | CC-BY-4.0 | loaded | 2 |  | Display geometry for the State map only; 36 features incl. Ladakh and merged DNH-DD; WGS 84; shp sha256 b61ebc11a7487ce1c340d55fc9d0c1a2b63af1f73191fef691c11693c726130d; licence per repository README (CC BY 4.0 for datasets); official-boundary conformity not stated by the source: verify before publication |

### Layer: gis (1)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `india-state-geojson` | India state boundaries GeoJSON (open) | open source | 2 | to-verify | to_download | 0 |  | MapLibre layer; confirm licence before use |

### Layer: indicators (2)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `ef31-cfs` | EF 3.1 characterisation factors | European Commission JRC | 3 | EF-public | loaded | 2 | ingestion/etl/ef31.py | EF 3.1 flow UUIDs and climate-change factors (ingestion/etl/ef31.py); other indicators need non-GHG inventories |
| `ipcc-ar6-gwp` | IPCC AR6 WG1 Ch7 GWP100 values | IPCC | 3 | citation-only | loaded | 0 | exports/openlca.py | db/seed/cf_ipcc_ar6_gwp100.csv |

### Layer: logistics (7)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `indian-railways-freight` | Freight statistics | Indian Railways | 1 | public-gov-publication | to_download | 0 |  |  |
| `morth-road` | Road transport yearbook | MoRTH | 1 | public-gov-publication | to_download | 0 |  |  |
| `ipa-ports` | Port traffic statistics | Indian Ports Association | 2 | public-gov-publication | to_download | 0 |  | coastal and import shipping |
| `glec` | GLEC framework freight emission factors | Smart Freight Centre | 3 | citation-only | to_download | 0 |  | fallback |
| `india-ghgp-rail-ef-2015` | India Specific Rail Transport Emission Factors for Passenger Travel and Material Transport, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) | 1 | citation-only | loaded | 1 |  | rail freight 0.00996 kg CO2/t-km (2014-15), p.7 (logistics stage) |
| `india-ghgp-road-ef-2015` | India Specific Road Transport Emission Factors, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) | 1 | citation-only | loaded | 1 |  | freight LDV/MDV/HDV kg CO2/km, PDF p.12 (logistics stage) |
| `teri-nonurban-road-2024` | Baseline Study for Non-Urban Road Transport (2024) | The Energy and Resources Institute (TERI) | 2 | citation-only | loaded | 1 |  | truck specific emission factors g CO2/TKM (survey of 45 operators; payload-adjusted 30-39), PDF p.69-71 |

### Layer: manufacturing (3)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `brsr-core` | BRSR Core disclosures (Principle 6) - ~20 steel; aluminium; component companies | SEBI-listed companies | 2 | public-disclosure | to_download | 0 |  | N3 AI curation input; one row per company added later |
| `msil-integrated-report-2025-26` | Maruti Suzuki India Ltd Integrated Annual Report FY 2025-26 (BRSR Principle 6) | Maruti Suzuki India Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/indicators.py, ingestion/etl/brsr.py | BRSR Core (Bureau Veritas reasonable assurance): Scope 1 297556 t + Scope 2 350024 t; 2347792 vehicles -> 276 kg CO2e/vehicle, 3.30 GJ/vehicle, p.164 and p.131; sha256 b4319a11... |
| `tata-motors-integrated-report-2024-25` | Tata Motors Ltd 80th Integrated Annual Report FY 2024-25 (BRSR Principle 6; ESG Databook) | Tata Motors Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/brsr.py | BRSR standalone = CV only (KPMG reasonable assurance) p.229-231: Scope 1 43754 t + Scope 2 131407 t, 0.462 t/vehicle; ESG Databook (TML+TMPVL+TPEML) p.582-584: 935868 vehicles, Scope 1 70746 t, Scope 2 market 214289 t; PV by difference 197 kg CO2e/vehicle (A-M-26); sha256 5e909788... |

### Layer: materials (25)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `mos-jpc` | Steel production by route | Ministry of Steel / Joint Plant Committee | 1 | public-gov-publication | to_download | 0 |  | BF-BOF / coal-DRI / EAF shares |
| `ibm-yearbook` | Indian Minerals Yearbook | Indian Bureau of Mines | 1 | public-gov-publication | to_download | 0 |  | aluminium; copper |
| `ccts-targets` | CCTS greenhouse-gas emission intensity targets (aluminium notified; iron & steel draft) | Bureau of Energy Efficiency / MoEFCC | 1 | public-gov-publication | to_download | 0 |  | N6 switches; label steel as draft |
| `green-steel-taxonomy` | Green Steel Taxonomy | Ministry of Steel | 1 | public-gov-publication | to_download | 0 |  | Bands for CS-C (stretch) |
| `bee-pat` | PAT scheme specific energy consumption norms | Bureau of Energy Efficiency | 1 | public-gov-publication | to_download | 0 |  |  |
| `lse-aluminium-india` | Decarbonising the aluminium sector in India | Grantham Research Institute (LSE) | 2 | citation-only | to_download | 0 | ingestion/etl/aluminium.py | captive coal (PDF ref 3) |
| `ccts-gei-gsr739e-2025` | GHG Emission Intensity Target Rules 2025 (G.S.R. 739(E) 08.10.2025) - Schedule Table 1 aluminium | MoEFCC / BEE | 1 | public-gov-publication | loaded | 1 | ingestion/etl/ccts.py | N6: notified plant GEI baseline 2023-24 + targets; smelter 8 plants 4.21 Mt wmean 16.2 tCO2e/t; refinery 5 plants; sha256 363a9012... |
| `ccts-gei-gsr25e-2026` | GHG Emission Intensity Target (Amendment) Rules (G.S.R. 25(E) 13.01.2026) - secondary aluminium | MoEFCC / BEE | 1 | public-gov-publication | loaded | 1 | ingestion/etl/ccts.py | N6: notified secondary aluminium GEI; sha256 877c7181... |
| `ccts-gei-draft-gsr405e-2025` | Draft GHG Emission Intensity Target Amendment Rules 2025 (G.S.R. 405(E) 23.06.2025) - iron and steel | MoEFCC / BEE | 1 | public-gov-publication | loaded | 1 | ingestion/etl/ccts.py | N6: DRAFT steel GEI for 253 plants (145.7 Mt; wmean 2.40); steel not in notified rules; sha256 d02044d0... |
| `ccts-gei-gsr794e-2026` | GHG Emission Intensity Target (Amendment) Rules 2026 (G.S.R. 794(E) 07.09.2026) | MoEFCC / BEE | 1 | public-gov-publication | loaded | 1 |  | Refinery/textile table substitution only; kept for legal completeness; not parsed |
| `mos-green-steel-taxonomy-2024` | Taxonomy for Green Steel for India (F. No. 1(6)-2024-ID-2 23.12.2024) | Ministry of Steel | 1 | public-gov-publication | loaded | 1 |  | Star bands <1.6 / 1.6-2.0 / 2.0-2.2 tCO2e/tfs; threshold 2.2; scope 1+2+limited 3 (CS-C bands); sha256 63866f7a... |
| `mos-greening-steel-roadmap-2024` | Greening the Steel Sector in India: Roadmap and Action Plan (2024) | Ministry of Steel | 1 | public-gov-publication | loaded | 1 | ingestion/etl/mos_steel.py | Steel by route: Table 1.7 route CO2 intensities 2023-24 (national 2.54 tCO2/tcs); Fig 1.8 route production BOF 61.61 / EAF 31.6 / IF 51.1 Mt; Table 1.2(b) feed mix; sha256 feaa0b01... |
| `lse-aluminium-india-2026` | Decarbonising the aluminium sector in India: implications of the CCTS (policy brief Aug 2026) | Grantham Research Institute LSE | 2 | citation-only | loaded | 1 | ingestion/etl/aluminium.py | Round 1 ref [3]: India primary Al 19.6 tCO2e/t (refining+smelting incl. anode 1.53 and PFC 0.27; scope 1+2); secondary share 27%; sha256 da8db657... |
| `jindal-steel-iar-2025-26` | Jindal Steel Ltd Integrated Report FY 2025-26 (BRSR) | Jindal Steel Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `nalco-ar-2025-26` | National Aluminium Company Ltd 45th Annual Report 2025-26 (BRSR) | National Aluminium Company Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `jsw-steel-iar-2025-26` | JSW Steel Ltd Integrated Annual Report FY 2025-26 (BRSR) | JSW Steel Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `jindal-stainless-brsr-2025-26` | Jindal Stainless Ltd Business Responsibility & Sustainability Report 2025-26 | Jindal Stainless Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `sail-brsr-2025-26` | Steel Authority of India Ltd Business Responsibility & Sustainability Report 2025-26 | Steel Authority of India Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/mos_steel.py | BRSR Principle 6 (N3 AI curation, review queue) |
| `tata-steel-brsr-2025-26` | Tata Steel Ltd Business Responsibility and Sustainability Report FY 2025-26 | Tata Steel Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/indicators.py | BRSR Principle 6 (N3 AI curation, review queue) |
| `hindalco-iar-2025-26` | Hindalco Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Hindalco Industries Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `hindalco-brsr-2025-26` | Hindalco Industries Ltd Business Responsibility & Sustainability Report 2025-26 | Hindalco Industries Ltd | 2 | public-disclosure | loaded | 1 | ingestion/etl/indicators.py | BRSR Principle 6 (N3 AI curation, review queue) |
| `vedanta-iar-2025-26` | Vedanta Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Vedanta Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `tata-steel-iar-2025-26` | Tata Steel Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Tata Steel Ltd | 2 | public-disclosure | loaded | 1 |  | BRSR Principle 6 (N3 AI curation, review queue) |
| `mos-annual-report-2025-26` | Ministry of Steel Annual Report 2025-26 | Ministry of Steel, Government of India | 1 | public-gov-publication | to_download | 1 |  | downloaded; not used yet (steel production statistics) |
| `kelly-2015-lightweighting-si` | Kelly et al. (2015) Impacts of vehicle weight reduction via material substitution on life-cycle GHG emissions, ES&T 49, Supporting Information | Argonne National Laboratory (Environ. Sci. Technol.) | 2 | citation-only | loaded | 1 |  | substitution ratios Table S4 (DOE low-high) for CS-C body materials |

### Layer: test (1)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `synthetic-day1` | Synthetic toy system for Day 1 pipeline test | BharatLCA-Auto team | 3 | CC-BY-4.0 | loaded | 0 |  | NOT real data |

### Layer: use (8)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `icat-arai-type-approval` | Type-approval energy and fuel consumption (MIDC; AIS-039) | ICAT / ARAI | 1 | public-gov-publication | to_download | 0 |  | e_lab and FC |
| `bee-fuel-norms` | Draft Corporate Average Fuel Efficiency standards 2027-32 (CAFE 2027), 25 Sep 2025 | Bureau of Energy Efficiency | 1 | public-gov-publication | loaded | 2 |  | first draft, shown for comparison in the CAFE III cross-check (superseded by mop-cafe-revised-draft-2026) |
| `vahan` | VAHAN registrations by state and fuel | MoRTH | 1 | public-gov-publication | to_download | 0 |  |  |
| `imd-climate-zones` | Climate zones | India Meteorological Department | 1 | public-gov-publication | to_download | 0 |  | rho by climate zone |
| `niti-ethanol-roadmap-2021` | Roadmap for Ethanol Blending in India 2020-25 | NITI Aayog / MoPNG | 1 | public-gov-publication | loaded | 1 |  | E20 fuel-efficiency penalty (6-7% E10-calibrated cars; 1-2% E20-calibrated) for the use phase; no feedstock GHG values; sha256 af6b6d9d... |
| `pib-cafe-notified-2026` | New Corporate Average Fuel Economy (CAFE) norms notified (press release, 30 Sep 2026) | Press Information Bureau, Ministry of Power | 1 | public-gov-publication | loaded | 1 |  | final CAFE 2027-32 norms: 3.996 -> 3.3273 L/100 km, reference weight 1229 kg |
| `mop-cafe-revised-draft-2026` | Draft notification CAFE 2027 (revised), 16 Jul 2026 | Ministry of Power / Bureau of Energy Efficiency | 1 | public-gov-publication | loaded | 1 |  | Tables 1.1-1.4 (targets = notified norms; super credits; CNF); CAFE III cross-check |
| `icct-bs6-2016` | India Bharat Stage VI emission standards (ICCT policy update April 2016) | ICCT | 2 | citation-only | loaded | 1 |  | EF 3.1 indicators: M1 spark-ignition NOx 0.06 g/km (Fig. 2), fuel sulphur 10 ppm (p.8) (A-IND-04) |

### Layer: vehicles (2)

| Source id | Title | Publisher | Tier | Licence | Status | Files | Read by | Notes |
|---|---|---|---|---|---|---|---|---|
| `itf-passenger-lca-india` | Life-Cycle Assessment of Passenger Transport: An Indian Case Study | International Transport Forum (OECD) | 2 | citation-only | loaded | 1 | validation/cs_e3w.py | three-wheeler modelling assumptions (life, km, battery, efficiency), PDF p.19-21 (e-3W case) |
| `wri-e-auto-guidebook` | Enabling the Shift to Electric Auto-Rickshaws (e-auto guidebook) | WRI India | 2 | citation-only | loaded | 1 | validation/cs_e3w.py | e-auto vs ICE auto specifications (kerb weight, battery), Table 1 and Annexure A (e-3W case) |

## 3 Documents register: 89 files

| Source id | Path under data/raw/ | Primary | SHA-256 (first 12) |
|---|---|---|---|
| `cea-co2-baseline-v22` | cea/1._Baseline_Carbon_Dioxide_Emission_Database_Version_22.0.xlsx | 1 | f2341efe03d2 |
| `cea-co2-baseline-v22` | cea/2._User_Guide_–_Version_22.0.pdf | 0 | 723331b2add3 |
| `cea-general-review-2025` | cea/All_India_Electricity_Statistics_961.pdf | 1 | f710de8ee99e |
| `cea-re-generation-2026-03` | cea/Monthly_Report_of_Renewable_Generation_10815.pdf | 1 | d6586a7af868 |
| `cea-nep` | cea/National_Electricity_Plan-Vol-I_Generation(Notified_vide_Extra_ordinary_Gazette_.pdf | 1 | 01f0dd82a2ae |
| `cea-psp-energy-2026-03` | cea/Power_Supply_Position_-_Energy_6779.pdf | 1 | b029cefd1370 |
| `cea-ogm-2029-30-v2` | cea/Report_on_Optimal_Generation_Capacity_Mix_for_the_year_2029-30_(Version_2.0).pdf | 1 | 266a461e13b7 |
| `grid-india-hourly` | grid-india/14.01.26_NLDC_PSP_788.xls | 0 | c935e15fd69d |
| `grid-india-hourly` | grid-india/14.01.26_NLDC_PSP_317.pdf | 0 | 069eefa72b44 |
| `grid-india-hourly` | grid-india/14.04.26_NLDC_PSP_379.xls | 0 | bca1e8ecc47d |
| `grid-india-hourly` | grid-india/14.04.26_NLDC_PSP_684.pdf | 0 | ce8fc9c0eb94 |
| `grid-india-hourly` | grid-india/14.07.26_NLDC_PSP_368.xls | 0 | e624be0b53a8 |
| `grid-india-hourly` | grid-india/14.07.26_NLDC_PSP_225.pdf | 0 | bb5928c33c92 |
| `grid-india-hourly` | grid-india/14.10.26_NLDC_PSP_722.xls | 0 | c8c12746ad3e |
| `grid-india-hourly` | grid-india/14.10.26_NLDC_PSP_891.pdf | 0 | 8c23bb6e10a9 |
| `ppac-ready-reckoner-2025-26` | ppac/PPAC_Ready_Reckoner_FY2025-26.pdf | 1 | 8ea5494bf514 |
| `icct-india-lca-2025` | vehicles/ID-364-–-high-Systematic-LCA-working-paper-A4-70148-DIGITAL.pdf | 1 | 2b41d62a251a |
| `icct-eol-india-2026` | vehicles/ID-424-–-End-of-life-vehicles_working-paper_final-v2.pdf | 1 | 3b3dc16e2e05 |
| `icct-global-lca-2021` | ethanol/Global-LCA-passenger-cars-jul2021_0.pdf | 1 | c09ab087882f |
| `eu-red-ii-2018-2001` | ethanol/CELEX_32018L2001_EN_TXT.pdf | 1 | 69b9cb440e80 |
| `niti-ethanol-roadmap-2021` | ethanol/EthanolBlendingInIndia_compressed.pdf | 1 | af6b6d9dc0f2 |
| `greet-2025-rev1` | greet/RD GREET2025_Rev1.zip | 1 | a584c6d74b07 |
| `ccts-gei-gsr739e-2025` | materials/CCTS_GEI_Rules_GSR739E_2025-10-08.pdf | 1 | 363a9012455d |
| `ccts-gei-gsr25e-2026` | materials/CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf | 1 | 877c71816ee1 |
| `ccts-gei-draft-gsr405e-2025` | materials/CCTS_GEI_Draft_GSR405E_2025-06-23.pdf | 1 | d02044d08663 |
| `ccts-gei-gsr794e-2026` | materials/CCTS_GEI_Amendment_GSR794E_2026-09-07.pdf | 1 | d010098b2649 |
| `mos-green-steel-taxonomy-2024` | materials/MoS_Green_Steel_Taxonomy_2024-12-23.pdf | 1 | 63866f7a5b65 |
| `mos-greening-steel-roadmap-2024` | materials/MoS_Greening_Steel_Roadmap_2024.pdf | 1 | feaa0b01dd65 |
| `lse-aluminium-india-2026` | materials/LSE_Decarbonising_Aluminium_India_2026.pdf | 1 | da8db6575dac |
| `msil-dzire-brochure-2024` | vehicles/Dzire_brochure_Vertical.pdf | 1 | 18d02a096869 |
| `tml-tigor-ev-brochure-2023` | vehicles/tigor-ev-brochure.pdf | 1 | 3e97bc5c4bfb |
| `tml-tigor-ev-owner-manual-2024` | vehicles/tigor-ev-owner-manual.pdf | 1 | bfce455ea1c2 |
| `hcil-city-brochure-2026` | vehicles/New Honda City_1Dec26.pdf | 1 | e0435a4f25a6 |
| `msil-integrated-report-2025-26` | manufacturing/MSIL_IR_2025-26_HR_updated_1.pdf | 1 | b4319a11bf00 |
| `tata-motors-integrated-report-2024-25` | manufacturing/tata-motor-IAR-2024-25.pdf | 1 | 5e90978857f3 |
| `datameet-maps-states` | geo/Admin2.shp | 1 | b61ebc11a748 |
| `datameet-maps-states` | geo/Admin2.dbf | 0 | 4ec2f9b83263 |
| `moefcc-bwmr-2022` | eol/battery-waste-management-rules-2022.pdf | 1 | a3bbaca580f4 |
| `moefcc-bwmr-amend-2023` | eol/AmendBatteryWaste2023.pdf | 1 | 838b8d53f434 |
| `moefcc-bwmr-amend-2024-2` | eol/Final_SO2374_Battery_Waste_Management_Rules_20June24.pdf | 1 | 2d4089926c00 |
| `moefcc-bwmr-amend-2024-3` | eol/Battery-Waste-Management-Third-Amendment-Rules-2024.pdf | 1 | 47ce85f9d252 |
| `giz-chintan-elv-2012` | eol/Economic and materials flow of end of life vehicles.pdf | 1 | ca4c381af7f3 |
| `ipcc-2006-v3-ch7` | eol/V3_7_Ch7_ODS_Substitutes.pdf | 1 | 8bb3a9c3a1ce |
| `morth-rvsf-rules-2021` | eol/GSR 653(E) 23.09.2021 RVSF Rules 2021 (2).pdf | 1 | 221c2b232ea7 |
| `exide-iar-2025-26` | brsr/13ffbe98-aae4-4dca-ba22-aaab9a9c8c1b.pdf | 1 | a433516c93b4 |
| `jindal-steel-iar-2025-26` | brsr/1786963279_Annual_Report_FY26.pdf | 1 | 40bccd957129 |
| `minda-corp-brsr-2025-26` | brsr/178imguf_Minda-AR2026BRSR.pdf | 1 | 83e98f711025 |
| `nalco-ar-2025-26` | brsr/45th-Annual-Report-2025-26.pdf | 1 | 4c9b97844771 |
| `amara-raja-iar-2025-26` | brsr/ARE&M Integrated Annual Report FY26.pdf | 1 | 8e4d8caa8d6b |
| `minda-corp-ar-2025-26` | brsr/AR_30048_MINDACORP_2025_2026_A_20207494_29072026094753.pdf | 1 | 40499fcc4c36 |
| `amara-raja-brsr-2025-26` | brsr/Amara_Raja_Ltd_BRSR FY26.pdf | 1 | 01dd92bc173e |
| `uno-minda-iar-2025-26` | brsr/Integrated Annual Report 2025-26.pdf | 1 | 0aa0518b9dd3 |
| `jsw-steel-iar-2025-26` | brsr/JSWSL-Integrated-Annual-Report-FY-2025-26.pdf | 1 | ad8f58dc6dab |
| `jindal-stainless-brsr-2025-26` | brsr/Jindal-Stainless-2025-26_BRSR.pdf | 1 | a7b4bb380676 |
| `sail-brsr-2025-26` | brsr/SAIL_01092026170118_BRSR_2526.pdf | 1 | 95210e9e8422 |
| `motherson-ar-2025-26` | brsr/SAMIL-AnnualReport-2026.pdf | 1 | 8ba1e96fe46c |
| `endurance-ar-2025-26` | brsr/annual-report-2025-26 (1).pdf | 1 | be493d1e2f71 |
| `sona-comstar-ar-2025-26` | brsr/annual-report-2025-26.pdf | 1 | 60de0eb83b32 |
| `bharat-forge-iar-2025-26` | brsr/annual-report-2026.pdf | 1 | 7167cec0344e |
| `tata-steel-brsr-2025-26` | brsr/brsr.pdf | 1 | d120861756f0 |
| `hindalco-iar-2025-26` | brsr/hindalco-annual-report-2025-26.pdf | 1 | f12bf079a357 |
| `hindalco-brsr-2025-26` | brsr/hindalco-business-responsibility-sustainability-report-2026.pdf | 1 | f7912a75caa5 |
| `vedanta-iar-2025-26` | brsr/integrated-report-and-annual-accounts.pdf | 1 | 39a3a2babb6c |
| `bosch-brsr-2025-26` | brsr/lettertosebrsr2026.pdf | 1 | d9b4cf7f0643 |
| `tata-steel-iar-2025-26` | brsr/tatasteel-iar-2025-26.pdf | 1 | 6cc3e65ac9d0 |
| `mos-annual-report-2025-26` | brsr/Final Annual Report 2025-26 (English Version).pdf | 1 | 8abcc2046db2 |
| `india-ghgp-rail-ef-2015` | logistics/Rail Transport Emission.pdf | 1 | 7cc44c272a46 |
| `bee-fuel-norms` | vehicles/9313987284299285.pdf | 1 | 55ca513e821a |
| `bee-fuel-norms` | vehicles/Fuel Efficiency _ Bureau of Energy Efficiency (BEE), Ministry of Power, Government of India.pdf | 0 | 52d46b0ea9a0 |
| `pib-cafe-notified-2026` | vehicles/Press Release Page _ Press Information Bureau.pdf | 1 | ab95a7c32452 |
| `ef31-cfs` | ef31/EF-v3.1_2.zip | 1 | 18763515dd93 |
| `ef31-cfs` | ef31/EF-LCIAMethod_CF(EF-v3.1).ods | 0 | fe22f508234f |
| `exiobase3` | exiobase/IOT_2024_ixi.zip | 1 | 9a1be7436b03 |
| `exiobase3` | exiobase/IOT_2024_pxp.zip | 0 | f015e6109a54 |
| `india-ghgp-road-ef-2015` | logistics/Road Transport Technical Paper.pdf | 1 | 82c52c2be634 |
| `teri-nonurban-road-2024` | logistics/TERI Baseline Report_LD.pdf | 1 | dac64aecdbaa |
| `itf-passenger-lca-india` | vehicles/e3w/life-cycle-assessment-passenger-transport-india.pdf | 1 | dab78a89ca1e |
| `wri-e-auto-guidebook` | vehicles/e3w/E-auto-guidebook_WRI-India.pdf | 1 | c8260cca827e |
| `mop-cafe-revised-draft-2026` | vehicles/ee9eb7febe38828e495f3abbae3da3de.pdf | 1 | c51c6dbff42d |
| `kelly-2015-lightweighting-si` | materials/es5b03192_si_001.pdf | 1 | 0c53908f29bf |
| `endurance-brsr-2025-26` | brsr/Business-Responsibility-and-Sustainability-Report-for-FY-2025-26.pdf | 1 | 654aedf36230 |
| `ieefa-ev-localisation-2026` | costs/ieefa-beyond-battery-packs-2026.pdf | 1 | 400b4fc8ca12 |
| `icra-pv-ev-2020` | costs/icra-passenger-vehicles-ev-2020.pdf | 1 | 7bf3e518f88c |
| `vehicle-prices-mumbai-2026-12` | vehicles/prices/New Honda City 2026 Price in India for December 2026 _ Honda Cars India.pdf | 1 | 04f237b2d169 |
| `vehicle-prices-mumbai-2026-12` | vehicles/prices/dzire-petrol-price-2026-12-09-a.png | 0 | 079107716798 |
| `vehicle-prices-mumbai-2026-12` | vehicles/prices/dzire-petrol-price-2026-12-09-b.png | 0 | ee13ff111b30 |
| `vehicle-prices-mumbai-2026-12` | vehicles/prices/dzire-petrol-price-2026-12-09-c.png | 0 | f78d2a43ae3f |
| `ntpc-brsr-2025-26` | brsr/NTPC_04082026185539_20260804_STEX_INTIMATIONBRSR_Signed.pdf | 1 | 36a8dc8299af |
| `icct-bs6-2016` | vehicles/India BS VI Policy Update vF.pdf | 1 | 72f23ae8673c |

## 4 Raw files folder by folder

456 files in total. Size in MB. `Source` is the id in the sources register; a blank means the file is not in the documents register (section 5).

### `data/raw/(top level)` (3 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| .gitkeep | 0.00 |  |  |  |  |
| India-hybrids-wp-FINAL.pdf | 0.99 |  |  |  |  |
| powering-india-mobility-future.pdf | 3.48 |  |  |  |  |

### `data/raw/brsr` (29 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| brsr/13ffbe98-aae4-4dca-ba22-aaab9a9c8c1b.pdf | 31.16 | `exide-iar-2025-26` | Exide Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Exide Industries Ltd |  |
| brsr/1786963279_Annual_Report_FY26.pdf | 13.22 | `jindal-steel-iar-2025-26` | Jindal Steel Ltd Integrated Report FY 2025-26 (BRSR) | Jindal Steel Ltd |  |
| brsr/178imguf_Minda-AR2026BRSR.pdf | 0.43 | `minda-corp-brsr-2025-26` | Minda Corporation Ltd Business Responsibility & Sustainability Report 2025-26 | Minda Corporation Ltd |  |
| brsr/45th-Annual-Report-2025-26.pdf | 19.73 | `nalco-ar-2025-26` | National Aluminium Company Ltd 45th Annual Report 2025-26 (BRSR) | National Aluminium Company Ltd |  |
| brsr/ARE&M Integrated Annual Report FY26.pdf | 19.93 | `amara-raja-iar-2025-26` | Amara Raja Energy & Mobility Ltd Integrated Annual Report 2025-26 (BRSR) | Amara Raja Energy & Mobility Ltd |  |
| brsr/AR_30048_MINDACORP_2025_2026_A_20207494_29072026094753.pdf | 20.21 | `minda-corp-ar-2025-26` | Minda Corporation Ltd Annual Report 2025-26 (BRSR) | Minda Corporation Ltd |  |
| brsr/Amara_Raja_Ltd_BRSR FY26.pdf | 1.26 | `amara-raja-brsr-2025-26` | Amara Raja Energy & Mobility Ltd Business Responsibility & Sustainability Report FY 2025-26 | Amara Raja Energy & Mobility Ltd |  |
| brsr/Audited-Financial-Results-31-03-2026-Endurance-Technologies-Limited.pdf | 9.73 |  |  |  |  |
| brsr/Business-Responsibility-and-Sustainability-Report-for-FY-2025-26.pdf | 0.61 | `endurance-brsr-2025-26` | Endurance Technologies Ltd Business Responsibility & Sustainability Report FY 2025-26 | Endurance Technologies Ltd |  |
| brsr/ENDURANCE_21072026141437_2026_07_21_-_SE_intimation__AGM_Notice_AR_and_BRSR.pdf | 19.04 |  |  |  |  |
| brsr/Environment-Health-and-Safety-Policy.pdf | 0.11 |  |  |  |  |
| brsr/Environmental-Social-and-Governance-Charter.pdf | 0.20 |  |  |  |  |
| brsr/Familisarisation-programme-FY-2025-26.pdf | 0.25 |  |  |  |  |
| brsr/Final Annual Report 2025-26 (English Version).pdf | 4.45 | `mos-annual-report-2025-26` | Ministry of Steel Annual Report 2025-26 | Ministry of Steel, Government of India |  |
| brsr/Integrated Annual Report 2025-26.pdf | 25.06 | `uno-minda-iar-2025-26` | Uno Minda Ltd Integrated Annual Report 2025-26 (BRSR) | Uno Minda Ltd |  |
| brsr/JSWSL-Integrated-Annual-Report-FY-2025-26.pdf | 27.85 | `jsw-steel-iar-2025-26` | JSW Steel Ltd Integrated Annual Report FY 2025-26 (BRSR) | JSW Steel Ltd |  |
| brsr/Jindal-Stainless-2025-26_BRSR.pdf | 1.21 | `jindal-stainless-brsr-2025-26` | Jindal Stainless Ltd Business Responsibility & Sustainability Report 2025-26 | Jindal Stainless Ltd |  |
| brsr/NTPC_04082026185539_20260804_STEX_INTIMATIONBRSR_Signed.pdf | 2.05 | `ntpc-brsr-2025-26` | NTPC Ltd Business Responsibility and Sustainability Report FY 2025-26 (NSE filing 04 Aug 2026) | NTPC Ltd | ingestion/etl/indicators.py |
| brsr/SAIL_01092026170118_BRSR_2526.pdf | 1.26 | `sail-brsr-2025-26` | Steel Authority of India Ltd Business Responsibility & Sustainability Report 2025-26 | Steel Authority of India Ltd |  ingestion/etl/mos_steel.py |
| brsr/SAMIL-AnnualReport-2026.pdf | 40.39 | `motherson-ar-2025-26` | Samvardhana Motherson International Ltd Annual Report 2025-26 (BRSR) | Samvardhana Motherson International Ltd |  |
| brsr/annual-report-2025-26 (1).pdf | 17.99 | `endurance-ar-2025-26` | Endurance Technologies Ltd Annual Report 2025-26 | Endurance Technologies Ltd |  |
| brsr/annual-report-2025-26.pdf | 13.04 | `sona-comstar-ar-2025-26` | Sona BLW Precision Forgings Ltd (Sona Comstar) Annual Report 2025-26 (BRSR) | Sona BLW Precision Forgings Ltd |  |
| brsr/annual-report-2026.pdf | 9.47 | `bharat-forge-iar-2025-26` | Bharat Forge Ltd Integrated Annual Report 2025-26 (BRSR) | Bharat Forge Ltd |  |
| brsr/brsr.pdf | 0.55 | `tata-steel-brsr-2025-26` | Tata Steel Ltd Business Responsibility and Sustainability Report FY 2025-26 | Tata Steel Ltd | ingestion/etl/indicators.py |
| brsr/hindalco-annual-report-2025-26.pdf | 109.14 | `hindalco-iar-2025-26` | Hindalco Industries Ltd Integrated Annual Report 2025-26 (BRSR) | Hindalco Industries Ltd |  |
| brsr/hindalco-business-responsibility-sustainability-report-2026.pdf | 0.87 | `hindalco-brsr-2025-26` | Hindalco Industries Ltd Business Responsibility & Sustainability Report 2025-26 | Hindalco Industries Ltd | ingestion/etl/indicators.py |
| brsr/integrated-report-and-annual-accounts.pdf | 39.16 | `vedanta-iar-2025-26` | Vedanta Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Vedanta Ltd |  |
| brsr/lettertosebrsr2026.pdf | 3.39 | `bosch-brsr-2025-26` | Bosch Ltd Business Responsibility & Sustainability Report 2025-26 (stock-exchange filing) | Bosch Ltd |  |
| brsr/tatasteel-iar-2025-26.pdf | 34.57 | `tata-steel-iar-2025-26` | Tata Steel Ltd Integrated Report and Annual Accounts 2025-26 (BRSR) | Tata Steel Ltd |  |

### `data/raw/cea` (7 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| cea/1._Baseline_Carbon_Dioxide_Emission_Database_Version_22.0.xlsx | 1.01 | `cea-co2-baseline-v22` | CO2 Baseline Database for the Indian Power Sector v22.0 | Central Electricity Authority | ingestion/etl/cea_baseline.py |
| cea/2._User_Guide_–_Version_22.0.pdf | 0.84 | `cea-co2-baseline-v22` | CO2 Baseline Database for the Indian Power Sector v22.0 | Central Electricity Authority | ingestion/etl/greet_ethanol.py |
| cea/All_India_Electricity_Statistics_961.pdf | 12.15 | `cea-general-review-2025` | All India Electricity Statistics (General Review 2025) - data for FY 2023-24 | Central Electricity Authority | ingestion/etl/cea_general_review.py |
| cea/Monthly_Report_of_Renewable_Generation_10815.pdf | 1.63 | `cea-re-generation-2026-03` | Monthly Report of Renewable Generation - March 2026 (state-wise; April 2025-March 2026 cumulative) | Central Electricity Authority | ingestion/etl/cea_monthly.py |
| cea/National_Electricity_Plan-Vol-I_Generation(Notified_vide_Extra_ordinary_Gazette_.pdf | 19.38 | `cea-nep` | National Electricity Plan Vol-I Generation (2022-32; notified 18.05.2023) | Central Electricity Authority |  |
| cea/Power_Supply_Position_-_Energy_6779.pdf | 0.71 | `cea-psp-energy-2026-03` | Power Supply Position - Energy (Revised) - March 2026 | Central Electricity Authority | ingestion/etl/cea_monthly.py |
| cea/Report_on_Optimal_Generation_Capacity_Mix_for_the_year_2029-30_(Version_2.0).pdf | 3.56 | `cea-ogm-2029-30-v2` | Report on Optimal Generation Capacity Mix for 2029-30 (Version 2.0) | Central Electricity Authority |  |

### `data/raw/costs` (2 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| costs/icra-passenger-vehicles-ev-2020.pdf | 0.52 | `icra-pv-ev-2020` | ICRA Comment: Passenger Vehicles (February 2020) | ICRA Limited |  |
| costs/ieefa-beyond-battery-packs-2026.pdf | 13.41 | `ieefa-ev-localisation-2026` | Beyond battery packs: Localisation in manufacturing EV components | Institute for Energy Economics and Financial Analysis (IEEFA) |  |

### `data/raw/ef31` (346 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| ef31/EF-LCIAMethod_CF(EF-v3.1).ods | 22.27 | `ef31-cfs` | EF 3.1 characterisation factors | European Commission JRC | ingestion/etl/ef31.py, ingestion/etl/indicators.py |
| ef31/EF-v3.1_2.zip | 206.91 | `ef31-cfs` | EF 3.1 characterisation factors | European Commission JRC | ingestion/etl/ef31.py |

The other 344 files in this folder are the unpacked contents of the package above (not registered one by one). By type: .svg 199, .xml 89, .gif 15, .html 13, .pdf 8, .jpg 6, .xsd 6, .zip 3, .png 2, .txt 1, .mf 1, .css 1. By subfolder: `ef31/eILCD-SDK_v2.1.1/doc` 236, `ef31/eILCD-SDK_v2.1.1/ILCD` 96, `ef31/eILCD-SDK_v2.1.1/schemas` 6, `ef31/ILCD_Format_1.1_Documentation.zip` 1, `ef31/JRC130796_01.pdf` 1, `ef31/Look@eILCD (LED).zip` 1, `ef31/eILCD-SDK_v2.1.1/CHANGES.txt` 1, `ef31/eILCD-SDK_v2.1.1/META-INF` 1, `ef31/eILCD-SDK_v2.1.1_0.zip` 1.

### `data/raw/eol` (7 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| eol/AmendBatteryWaste2023.pdf | 0.48 | `moefcc-bwmr-amend-2023` | Battery Waste Management (Amendment) Rules, 2023 (S.O. 4669(E), 25.10.2023) | Ministry of Environment Forest and Climate Change | ingestion/etl/eol_n7.py |
| eol/Battery-Waste-Management-Third-Amendment-Rules-2024.pdf | 0.61 | `moefcc-bwmr-amend-2024-3` | Battery Waste Management (Third Amendment) Rules, 2024 (S.O. 5210(E), 03.12.2024) | Ministry of Environment Forest and Climate Change |  |
| eol/Economic and materials flow of end of life vehicles.pdf | 1.95 | `giz-chintan-elv-2012` | The Story of a Dying Car in India: Understanding the Economic and Materials Flow of End-of-Life Vehicles | GIZ IGEP and Chintan Environmental Research and Action Group |  |
| eol/Final_SO2374_Battery_Waste_Management_Rules_20June24.pdf | 0.73 | `moefcc-bwmr-amend-2024-2` | Battery Waste Management (Second Amendment) Rules, 2024 (S.O. 2374(E), 20.06.2024) | Ministry of Environment Forest and Climate Change | ingestion/etl/eol_n7.py |
| eol/GSR 653(E) 23.09.2021 RVSF Rules 2021 (2).pdf | 1.67 | `morth-rvsf-rules-2021` | Motor Vehicles (Registration and Functions of Vehicle Scrapping Facility) Rules, 2021 (G.S.R. 653(E), 23.09.2021) | Ministry of Road Transport and Highways | ingestion/etl/ipcc_mac.py |
| eol/V3_7_Ch7_ODS_Substitutes.pdf | 1.04 | `ipcc-2006-v3-ch7` | 2006 IPCC Guidelines for National Greenhouse Gas Inventories, Vol. 3 Ch. 7: Emissions of Fluorinated Substitutes for Ozone Depleting Substances | IPCC NGGIP | ingestion/etl/ipcc_mac.py |
| eol/battery-waste-management-rules-2022.pdf | 0.62 | `moefcc-bwmr-2022` | Battery Waste Management Rules, 2022 (S.O. 3984(E), 22.08.2022) | Ministry of Environment Forest and Climate Change | ingestion/etl/eol_n7.py |

### `data/raw/ethanol` (3 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| ethanol/CELEX_32018L2001_EN_TXT.pdf | 1.32 | `eu-red-ii-2018-2001` | Directive (EU) 2018/2001 (RED II) Annex III V VIII | European Union |  |
| ethanol/EthanolBlendingInIndia_compressed.pdf | 3.58 | `niti-ethanol-roadmap-2021` | Roadmap for Ethanol Blending in India 2020-25 | NITI Aayog / MoPNG |  |
| ethanol/Global-LCA-passenger-cars-jul2021_0.pdf | 2.17 | `icct-global-lca-2021` | A global comparison of the life-cycle GHG emissions of combustion engine and electric passenger cars (Jul 2021) | ICCT |  |

### `data/raw/exiobase` (5 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| exiobase/Changelog.txt | 0.01 |  |  |  |  |
| exiobase/IOT_2024_ixi.zip | 285.17 | `exiobase3` | EXIOBASE 3 (IOT 2024 pxp) | EXIOBASE consortium | ingestion/etl/exiobase.py, ingestion/etl/indicators.py |
| exiobase/IOT_2024_pxp.zip | 280.49 | `exiobase3` | EXIOBASE 3 (IOT 2024 pxp) | EXIOBASE consortium | ingestion/etl/exiobase.py |
| exiobase/LICENSE.txt | 0.00 |  |  |  |  |
| exiobase/hashes.csv | 0.01 |  |  |  |  |

### `data/raw/geo` (5 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| geo/Admin2.cpg | 0.00 |  |  |  |  |
| geo/Admin2.dbf | 0.00 | `datameet-maps-states` | India state and union territory boundaries (States/Admin2 shapefile) | DataMeet India community |  |
| geo/Admin2.prj | 0.00 |  |  |  |  |
| geo/Admin2.shp | 17.14 | `datameet-maps-states` | India state and union territory boundaries (States/Admin2 shapefile) | DataMeet India community |  |
| geo/Admin2.shx | 0.00 |  |  |  |  |

### `data/raw/greet` (3 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| greet/RD GREET2025_Rev1.zip | 62.51 | `greet-2025-rev1` | R&D GREET 2025 Rev1 (GREET1 + GREET2; vehicle BOMs; materials; fuel pathways) | Argonne National Laboratory | ingestion/etl/greet.py |
| greet/extracted/GREET1_2025_Rev1.xlsm | 28.22 |  |  |  | ingestion/etl/indicators.py, ingestion/etl/greet.py |
| greet/extracted/GREET2_2025_Rev1.xlsm | 6.65 |  |  |  | ingestion/etl/greet.py |

### `data/raw/grid-india` (8 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| grid-india/14.01.26_NLDC_PSP_317.pdf | 1.74 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.01.26_NLDC_PSP_788.xls | 0.30 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.04.26_NLDC_PSP_379.xls | 0.28 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.04.26_NLDC_PSP_684.pdf | 1.66 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.07.26_NLDC_PSP_225.pdf | 1.74 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.07.26_NLDC_PSP_368.xls | 0.29 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.10.26_NLDC_PSP_722.xls | 0.30 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |
| grid-india/14.10.26_NLDC_PSP_891.pdf | 1.67 | `grid-india-hourly` | NLDC daily Power Supply Position reports ('TimeSeries' 15-min SCADA by source) - data days 14 Jan/Apr/Jul/Oct 2026 | Grid Controller of India | scripts/build_documents.py |

### `data/raw/logistics` (3 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| logistics/Rail Transport Emission.pdf | 2.49 | `india-ghgp-rail-ef-2015` | India Specific Rail Transport Emission Factors for Passenger Travel and Material Transport, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) |  |
| logistics/Road Transport Technical Paper.pdf | 4.93 | `india-ghgp-road-ef-2015` | India Specific Road Transport Emission Factors, v1.0 (2015) | India GHG Program (WRI India, CII, TERI) |  |
| logistics/TERI Baseline Report_LD.pdf | 3.76 | `teri-nonurban-road-2024` | Baseline Study for Non-Urban Road Transport (2024) | The Energy and Resources Institute (TERI) |  |

### `data/raw/manufacturing` (2 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| manufacturing/MSIL_IR_2025-26_HR_updated_1.pdf | 24.81 | `msil-integrated-report-2025-26` | Maruti Suzuki India Ltd Integrated Annual Report FY 2025-26 (BRSR Principle 6) | Maruti Suzuki India Ltd | ingestion/etl/indicators.py, ingestion/etl/brsr.py |
| manufacturing/tata-motor-IAR-2024-25.pdf | 50.71 | `tata-motors-integrated-report-2024-25` | Tata Motors Ltd 80th Integrated Annual Report FY 2024-25 (BRSR Principle 6; ESG Databook) | Tata Motors Ltd | ingestion/etl/brsr.py |

### `data/raw/materials` (8 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| materials/CCTS_GEI_Amendment_GSR25E_2026-01-13.pdf | 1.24 | `ccts-gei-gsr25e-2026` | GHG Emission Intensity Target (Amendment) Rules (G.S.R. 25(E) 13.01.2026) - secondary aluminium | MoEFCC / BEE | ingestion/etl/ccts.py, ingestion/etl/aluminium.py |
| materials/CCTS_GEI_Amendment_GSR794E_2026-09-07.pdf | 1.28 | `ccts-gei-gsr794e-2026` | GHG Emission Intensity Target (Amendment) Rules 2026 (G.S.R. 794(E) 07.09.2026) | MoEFCC / BEE | ingestion/etl/ccts.py |
| materials/CCTS_GEI_Draft_GSR405E_2025-06-23.pdf | 3.04 | `ccts-gei-draft-gsr405e-2025` | Draft GHG Emission Intensity Target Amendment Rules 2025 (G.S.R. 405(E) 23.06.2025) - iron and steel | MoEFCC / BEE | ingestion/etl/ccts.py |
| materials/CCTS_GEI_Rules_GSR739E_2025-10-08.pdf | 2.40 | `ccts-gei-gsr739e-2025` | GHG Emission Intensity Target Rules 2025 (G.S.R. 739(E) 08.10.2025) - Schedule Table 1 aluminium | MoEFCC / BEE | ingestion/etl/ccts.py, ingestion/etl/aluminium.py |
| materials/LSE_Decarbonising_Aluminium_India_2026.pdf | 2.35 | `lse-aluminium-india-2026` | Decarbonising the aluminium sector in India: implications of the CCTS (policy brief Aug 2026) | Grantham Research Institute LSE | ingestion/etl/aluminium.py |
| materials/MoS_Green_Steel_Taxonomy_2024-12-23.pdf | 1.89 | `mos-green-steel-taxonomy-2024` | Taxonomy for Green Steel for India (F. No. 1(6)-2024-ID-2 23.12.2024) | Ministry of Steel |  |
| materials/MoS_Greening_Steel_Roadmap_2024.pdf | 66.97 | `mos-greening-steel-roadmap-2024` | Greening the Steel Sector in India: Roadmap and Action Plan (2024) | Ministry of Steel | ingestion/etl/mos_steel.py |
| materials/es5b03192_si_001.pdf | 1.15 | `kelly-2015-lightweighting-si` | Kelly et al. (2015) Impacts of vehicle weight reduction via material substitution on life-cycle GHG emissions, ES&T 49, Supporting Information | Argonne National Laboratory (Environ. Sci. Technol.) |  |

### `data/raw/ppac` (1 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| ppac/PPAC_Ready_Reckoner_FY2025-26.pdf | 8.31 | `ppac-ready-reckoner-2025-26` | PPAC Ready Reckoner FY 2025-26 (Tables 3.4 3.7 6.10 6.10A) | Petroleum Planning & Analysis Cell | ingestion/etl/ppac.py |

### `data/raw/vehicles` (24 files)

| File | MB | Source | What it is | Publisher | Read by |
|---|---|---|---|---|---|
| vehicles/9313987284299285.pdf | 1.46 | `bee-fuel-norms` | Draft Corporate Average Fuel Efficiency standards 2027-32 (CAFE 2027), 25 Sep 2025 | Bureau of Energy Efficiency |  |
| vehicles/Dzire_brochure_Vertical.pdf | 5.47 | `msil-dzire-brochure-2024` | Maruti Suzuki Dzire brochure (2024) technical specifications | Maruti Suzuki India Ltd | ingestion/etl/vehicles_in.py |
| vehicles/Fuel Efficiency _ Bureau of Energy Efficiency (BEE), Ministry of Power, Government of India.pdf | 0.08 | `bee-fuel-norms` | Draft Corporate Average Fuel Efficiency standards 2027-32 (CAFE 2027), 25 Sep 2025 | Bureau of Energy Efficiency |  |
| vehicles/ID-364-–-high-Systematic-LCA-working-paper-A4-70148-DIGITAL.pdf | 1.46 | `icct-india-lca-2025` | Review of GHG life-cycle assessments of passenger cars in India | ICCT | ingestion/etl/vehicles_in.py, validation/cs_a_production.py |
| vehicles/ID-424-–-End-of-life-vehicles_working-paper_final-v2.pdf | 1.45 | `icct-eol-india-2026` | End-of-life vehicles in India (ID-424) | ICCT | ingestion/etl/icct_eol.py |
| vehicles/India BS VI Policy Update vF.pdf | 0.18 | `icct-bs6-2016` | India Bharat Stage VI emission standards (ICCT policy update April 2016) | ICCT |  |
| vehicles/New Honda City_1Dec26.pdf | 22.79 | `hcil-city-brochure-2026` | Honda City brochure (Dec 2026) incl. City e:HEV specifications | Honda Cars India Ltd | ingestion/etl/vehicles_in.py |
| vehicles/Press Release Page _ Press Information Bureau.pdf | 0.28 | `pib-cafe-notified-2026` | New Corporate Average Fuel Economy (CAFE) norms notified (press release, 30 Sep 2026) | Press Information Bureau, Ministry of Power |  |
| vehicles/e3w/E-auto-guidebook_WRI-India.pdf | 55.29 | `wri-e-auto-guidebook` | Enabling the Shift to Electric Auto-Rickshaws (e-auto guidebook) | WRI India | validation/cs_e3w.py |
| vehicles/e3w/life-cycle-assessment-passenger-transport-india.pdf | 3.69 | `itf-passenger-lca-india` | Life-Cycle Assessment of Passenger Transport: An Indian Case Study | International Transport Forum (OECD) | validation/cs_e3w.py |
| vehicles/ee9eb7febe38828e495f3abbae3da3de.pdf | 0.74 | `mop-cafe-revised-draft-2026` | Draft notification CAFE 2027 (revised), 16 Jul 2026 | Ministry of Power / Bureau of Energy Efficiency | validation/cafe_check.py |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range 2.pdf | 0.44 |  |  |  |  |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range 3.pdf | 0.28 |  |  |  |  |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range.pdf | 0.44 |  |  |  |  |
| vehicles/prices/DZire-brochure_.pdf | 27.51 |  |  |  |  |
| vehicles/prices/Discover Maruti Suzuki Arena Car Range- Hatchback, Sedan, SUV_MUV Cars and Van.pdf | 2.58 |  |  |  |  |
| vehicles/prices/New Honda City 2026 Price in India for December 2026 _ Honda Cars India.pdf | 5.12 | `vehicle-prices-mumbai-2026-12` | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team |  |
| vehicles/prices/New Honda City_1Dec26 (1).pdf | 22.79 |  |  |  |  |
| vehicles/prices/dzire-petrol-price-2026-12-09-a.png | 0.50 | `vehicle-prices-mumbai-2026-12` | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team |  |
| vehicles/prices/dzire-petrol-price-2026-12-09-b.png | 0.49 | `vehicle-prices-mumbai-2026-12` | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team |  |
| vehicles/prices/dzire-petrol-price-2026-12-09-c.png | 0.22 | `vehicle-prices-mumbai-2026-12` | Ex-showroom prices of the CS-A cars in Mumbai (maker price pages and team survey) | BharatLCA-Auto team |  |
| vehicles/prices/tigor-ev-brochure (1).pdf | 2.81 |  |  |  |  |
| vehicles/tigor-ev-brochure.pdf | 2.81 | `tml-tigor-ev-brochure-2023` | Tata Tigor.ev brochure (MY2023) technical specifications | Tata Motors Ltd | ingestion/etl/vehicles_in.py |
| vehicles/tigor-ev-owner-manual.pdf | 34.28 | `tml-tigor-ev-owner-manual-2024` | Tata Tigor.ev Owner's Manual (Rev04 Mar 2024) technical information | Tata Motors Ltd | ingestion/etl/vehicles_in.py |

## 5 Raw files not in the documents register

367 files are under `data/raw/` without a row in `data/documents.csv`; 344 of them are unpacked package contents (section 4). The remaining 23 are listed here: they are either supporting files or documents downloaded but not used by any calculation. Check before relying on them.

| File | MB | Mentioned in code |
|---|---|---|
| .gitkeep | 0.00 |  |
| India-hybrids-wp-FINAL.pdf | 0.99 |  |
| powering-india-mobility-future.pdf | 3.48 |  |
| brsr/Audited-Financial-Results-31-03-2026-Endurance-Technologies-Limited.pdf | 9.73 |  |
| brsr/ENDURANCE_21072026141437_2026_07_21_-_SE_intimation__AGM_Notice_AR_and_BRSR.pdf | 19.04 |  |
| brsr/Environment-Health-and-Safety-Policy.pdf | 0.11 |  |
| brsr/Environmental-Social-and-Governance-Charter.pdf | 0.20 |  |
| brsr/Familisarisation-programme-FY-2025-26.pdf | 0.25 |  |
| exiobase/Changelog.txt | 0.01 |  |
| exiobase/LICENSE.txt | 0.00 |  |
| exiobase/hashes.csv | 0.01 |  |
| geo/Admin2.cpg | 0.00 |  |
| geo/Admin2.prj | 0.00 |  |
| geo/Admin2.shx | 0.00 |  |
| greet/extracted/GREET1_2025_Rev1.xlsm | 28.22 | ingestion/etl/indicators.py, ingestion/etl/greet.py |
| greet/extracted/GREET2_2025_Rev1.xlsm | 6.65 | ingestion/etl/greet.py |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range 2.pdf | 0.44 |  |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range 3.pdf | 0.28 |  |
| vehicles/prices/Click to Drive_ Explore Tata's Electric Vehicle Range.pdf | 0.44 |  |
| vehicles/prices/DZire-brochure_.pdf | 27.51 |  |
| vehicles/prices/Discover Maruti Suzuki Arena Car Range- Hatchback, Sedan, SUV_MUV Cars and Van.pdf | 2.58 |  |
| vehicles/prices/New Honda City_1Dec26 (1).pdf | 22.79 |  |
| vehicles/prices/tigor-ev-brochure (1).pdf | 2.81 |  |

Sources with no file in the documents register (33): these are web pages, datasets read by API, synthetic placeholders or sources registered but not downloaded.

| Source id | Title | Status | URL |
|---|---|---|---|
| `cea-co2-baseline-v21` | CO2 Baseline Database for the Indian Power Sector v21.0 | to_download | https://cea.nic.in/wp-content/uploads/baseline/2025/12/User_Guide_V_21.0.pdf |
| `cea-co2-baseline-v20` | CO2 Baseline Database for the Indian Power Sector v20.0 | to_download | https://cea.nic.in |
| `cea-general-review` | CEA General Review (state consumption; T&D losses; inter-state exchange) | superseded | https://cea.nic.in |
| `ppac-consumption` | PPAC petroleum consumption and ethanol blending data | superseded |  |
| `mopng-satat` | SATAT compressed biogas programme data | to_download |  |
| `mopng-gas` | Natural gas production and LNG import statistics | superseded |  |
| `mos-jpc` | Steel production by route | to_download |  |
| `ibm-yearbook` | Indian Minerals Yearbook | to_download |  |
| `ccts-targets` | CCTS greenhouse-gas emission intensity targets (aluminium notified; iron & steel draft) | to_download |  |
| `green-steel-taxonomy` | Green Steel Taxonomy | to_download |  |
| `bee-pat` | PAT scheme specific energy consumption norms | to_download |  |
| `brsr-core` | BRSR Core disclosures (Principle 6) - ~20 steel; aluminium; component companies | to_download |  |
| `acma` | Auto component industry data | to_download |  |
| `icat-arai-type-approval` | Type-approval energy and fuel consumption (MIDC; AIS-039) | to_download |  |
| `vahan` | VAHAN registrations by state and fuel | to_download | https://vahan.parivahan.gov.in |
| `imd-climate-zones` | Climate zones | to_download |  |
| `indian-railways-freight` | Freight statistics | to_download |  |
| `morth-road` | Road transport yearbook | to_download |  |
| `ipa-ports` | Port traffic statistics | to_download |  |
| `rvsf-registry` | Registered Vehicle Scrapping Facilities | to_download |  |
| `cpcb-epr-elv` | EPR portal - End-of-Life Vehicles Rules 2025 | to_download |  |
| `cpcb-epr-battery` | EPR portal - Battery Waste Management Rules 2022 | to_download |  |
| `mrai` | Recycling industry data | to_download |  |
| `lse-aluminium-india` | Decarbonising the aluminium sector in India | to_download | https://www.lse.ac.uk/granthaminstitute/wp-content/uploads/2026/08/Decarbonising-the-aluminium-sector-in-India.pdf |
| `ieefa-acc-pli` | ACC-PLI battery manufacturing capacity status | to_download | https://ieefa.org/articles/only-28-target-capacity-delivered-yet-under-indias-battery-manufacturing-incentive-scheme |
| `ipcc-ar6-gwp` | IPCC AR6 WG1 Ch7 GWP100 values | loaded |  |
| `glec` | GLEC framework freight emission factors | to_download |  |
| `iea-balances` | IEA world energy balances (India) | to_download |  |
| `india-state-geojson` | India state boundaries GeoJSON (open) | to_download |  |
| `synthetic-day1` | Synthetic toy system for Day 1 pipeline test | loaded |  |
| `bharatlca-supplier-vault` | BharatLCA-Auto confidential supplier vault (published aggregates of >= 5 contributors) | loaded |  |
| `pib-gst-2-0-autos-2025` | GST rate rationalisation for automobiles (GST 2.0) from 22 September 2025 | loaded | https://pib.gov.in/PressReleasePage.aspx?PRID=2165916 |
| `rbi-handbook-t135-2024` | Handbook of Statistics on Indian Economy: Table 135 exchange rate of the rupee (calendar-year average) | loaded | https://rbi.org.in/Scripts/PublicationsView.aspx?id=23309 |

## 6 Other data files in git

| File | Content | Produced or read by |
|---|---|---|
| `curation/batch.csv` | 23 rows; columns: path, source_id, entity, fy, output | curation/pipeline.py, curation/label_tool.py |
| `curation/gold/README.md` | 2 kB md | validation/report.py |
| `curation/gold/gold.csv` | 350 rows; columns: doc_sha256, source_id, page, quantity, period, unit, value_a, value_b, value, note | curation/gold.py, curation/label_tool.py, ingestion/etl/mos_steel.py, validation/report.py |
| `curation/gold/labeller_a_raw.csv` | 350 rows; columns: doc_sha256, source_id, page, quantity, period, unit, value_a, value_b, value, note, labelled | validation/report.py |
| `data/documents.csv` | 89 rows; columns: source_id, path, primary, sha256 | ingestion/provenance_check.py, scripts/build_documents.py |
| `data/gap_cost_class.csv` | 23 rows; columns: group_pattern, cost_class, suggested_source, rationale, rel, comp, temp, geo, tech | engine/sensitivity.py |
| `data/n5_coverage.csv` | 200 rows; columns: product, covered, basis | ingestion/etl/exiobase.py, validation/n5_io_closure.py |
| `data/prices/vehicle_prices_mumbai.csv` | 11 rows; columns: vehicle_id, variant, price_inr, kind, source_id, ref, observed_on, note | engine/io_closure.py, validation/n5_io_closure.py |
| `data/processed/.gitkeep` | 0 kB |  |
| `data/processed/cea_national.parquet` | 8 kB parquet | ingestion/etl/cea_baseline.py |
| `data/processed/cea_psp_energy.parquet` | 4 kB parquet | ingestion/etl/cea_monthly.py |
| `data/processed/cea_re_generation.parquet` | 6 kB parquet | ingestion/etl/cea_monthly.py |
| `data/processed/cea_stations.parquet` | 89 kB parquet | ingestion/etl/cea_baseline.py |
| `data/processed/cea_td_losses.parquet` | 5 kB parquet | ingestion/etl/cea_general_review.py |
| `data/processed/charging_profile.parquet` | 2 kB parquet | grid/tod_profiles.py |
| `data/processed/ef31_flows.json` | keys: source_id, file, sha256, method, flows | ingestion/etl/ef31.py, exports/openlca.py |
| `data/processed/exiobase2024_in_motor_vehicles.csv` | 4484 rows; columns: region, product, a_eur_per_eur, total_kgco2e_per_eur, kgco2e_per_eur_of_vehicle | ingestion/etl/exiobase.py, validation/n5_io_closure.py |
| `data/processed/exiobase2024_in_multipliers.csv` | 200 rows; columns: region, product, output_meur, direct_kgco2e_per_eur, total_kgco2e_per_eur, covered_paths_kgco2e_per_eur, covered | engine/io_closure.py, ingestion/etl/exiobase.py |
| `data/processed/exiobase2024_pollutant_intensities.csv` | 600 rows; columns: region, product, nox_per_eur, sox_per_eur, pm25_per_eur, pm10_per_eur, nh3_per_eur, water_blue_per_eur, co2_fossil_per_eur | ingestion/etl/exiobase.py, ingestion/etl/indicators.py |
| `data/processed/gaps_CS-A.json` | keys: case_study, built_at, seconds, n_params, groups, ranking | api/service.py, scripts/build_gaps.py |
| `data/processed/gaps_CS-B.json` | keys: case_study, built_at, seconds, n_params, groups, ranking | api/service.py, scripts/build_gaps.py |
| `data/processed/greet_fuel_factors.parquet` | 4 kB parquet | ingestion/etl/greet_ethanol.py |
| `data/processed/grid_india_15min.parquet` | 21 kB parquet | ingestion/etl/grid_india_psp.py |
| `data/processed/grid_state_year.parquet` | 40 kB parquet | grid/scenarios.py |
| `data/processed/indicator_factors.json` | keys: characterisation, composition, fuel_class, logistics_class, process_class, ratios, ttw, vehicle_operation | engine/indicators.py, ingestion/etl/indicators.py |
| `data/processed/provenance_check.json` | keys: checked_at, sources | ingestion/provenance_check.py |
| `data/processed/snapshot/eol_n7.check_bwmr.json` | keys: collection, four_wheeler, recovery, recycled_content, recycled_content_2024, recycling, row_xi_80_to_70 |  |
| `data/processed/snapshot/eol_n7.check_icct.json` | keys: epr, recyclability |  |
| `data/processed/snapshot/eol_n7.disposal_kwh.json` | json |  |
| `data/processed/snapshot/greet_battery.electricity.json` | keys: cathode-lfp, cathode-nmc811, cells, graphite |  |
| `data/processed/snapshot/greet_battery.greet_grid_kg_per_kwh.json` | keys: China, US |  |
| `data/processed/snapshot/greet_battery.recycling.json` | keys: LFP, NMC811, virgin |  |
| `data/processed/snapshot/greet_car.pack__LFP.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__LFP_EV.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__LFP_EV_by_label=True.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__NMC622_EV.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__NMC622_HEV.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__NMC811.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.pack__NMC811_EV.json` | keys: composition, wh_per_kg |  |
| `data/processed/snapshot/greet_car.replacements__EV.json` | keys: fluids, lead_acid, li_ion, lifetime_km, tyre_sets |  |
| `data/processed/snapshot/greet_car.replacements__HEV.json` | keys: fluids, lead_acid, li_ion, lifetime_km, tyre_sets |  |
| `data/processed/snapshot/greet_car.replacements__ICEV.json` | keys: fluids, lead_acid, li_ion, lifetime_km, tyre_sets |  |
| `data/processed/snapshot/greet_ethanol.fuel_factors.json` | keys: biomass, coal_co2_in, coal_in, coal_upstream, ng_upstream, ng_us |  |
| `data/processed/snapshot/ipcc_mac.check.json` | keys: charge, depollution, developing_high, drain_gases, eta_zero, first_fill, no_recovery, residual, table_7_9_mac |  |
| `data/processed/snapshot/ppac.read_blend.json` | keys: 2024-25, 2025-26 |  |
| `data/processed/snapshot/ppac.read_feedstock_shares.json` | keys: __df__ |  |
| `data/processed/snapshot/ppac.read_gas_balance.json` | keys: __df__ |  |
| `data/processed/tod_profile.parquet` | 6 kB parquet | grid/tod_profiles.py |
| `data/release.json` | keys: version, git_tag, date, data_hash, doi, repository | api/routers/meta.py, scripts/release_meta.py |
| `data/signoffs.csv` | 11 rows; columns: source_id, reviewer, approved_at, values_approved, fingerprint, note | api/hosted.py, db/seed/seed.py, ingestion/signoffs.py, scripts/neon_load.py |
| `data/sources.csv` | 107 rows; columns: id, title, publisher, layer, tier, licence, url, status, owner, notes | api/routers/meta.py, db/seed/seed.py, integration/conflicts.py, ingestion/etl/cea_baseline.py (+5 more) |
| `data/templates/aluminium_in_2023.json` | keys: template_version, submitter, sources, flows, processes | ingestion/etl/aluminium.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/brsr_assembly_in.json` | keys: template_version, submitter, sources, flows, processes | ingestion/etl/brsr.py, validation/cs_a_production.py |
| `data/templates/greet_materials_in_2023.json` | keys: template_version, submitter, sources, flows, processes | ingestion/etl/greet.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/manufacturing_in_2023.json` | keys: template_version, submitter, sources, flows, processes | ingestion/etl/manufacturing.py, validation/cs_a_production.py |
| `data/templates/material_catalogue_in_2023.json` | keys: template_version, submitter, sources, flows, processes | ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/steel_routes_mos2024.json` | keys: template_version, submitter, sources, flows, processes (the BF-BOF exchange also carries `candidates`, A-M-27) | ingestion/etl/mos_steel.py, ingestion/etl/catalogue.py, validation/cs_a_production.py, validation/cs_c_body.py |
| `data/templates/vehicles/compact-city-ehev.json` | keys: template_version, submitter, vehicle, bom | ingestion/etl/bom_cs_a.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/vehicles/compact-dzire-cng.json` | keys: template_version, submitter, vehicle, bom | ingestion/etl/bom_cs_a.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/vehicles/compact-dzire-petrol.json` | keys: template_version, submitter, vehicle, bom | ingestion/etl/bom_cs_a.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/vehicles/compact-tigor-bev.json` | keys: template_version, submitter, vehicle, bom | ingestion/etl/bom_cs_a.py, ingestion/etl/catalogue.py, validation/cs_a_production.py |
| `data/templates/vehicles_e3w/e3w-auto-cng.json` | keys: template_version, submitter, vehicle, bom | validation/cs_e3w.py, api/service.py |
| `data/templates/vehicles_e3w/e3w-treo-bev.json` | keys: template_version, submitter, vehicle, bom | validation/cs_e3w.py, api/service.py |
| `db/seed/cf_ipcc_ar6_gwp100.csv` | 9 rows; columns: impact_category_id, flow_id, value, note | db/seed/seed.py, engine/from_templates.py, ingestion/etl/ef31.py, ingestion/etl/aluminium.py (+2 more) |
| `db/seed/sample_synthetic.json` | keys: template_version, submitter, sources, flows, processes | db/seed/seed.py |
| `docs/assumptions_register.csv` | 280 rows; columns: id, family, status, text, file | api/routers/meta.py, scripts/build_assumptions.py |
| `fuels/pathways.csv` | 20 rows; columns: pathway, component, value_g_per_mj, low, high, source_id, locator, rel, comp, temp, geo, tech, note | fuels/e20.py, ingestion/etl/greet_ethanol.py, ingestion/etl/indicators.py, engine/uncertainty.py, api/service.py |

`curation/runs/` holds 26 recorded extraction runs (JSON, listed in 08_reference_tables.md). `data/raw.dvc` is the DVC pointer to the raw folder.

## 7 Adding or replacing a raw file

1. Save the file under the right `data/raw/<topic>/` folder.
2. Add or update its row in `data/sources.csv` (id, title, publisher, layer, tier, licence, url, status).
3. Run `docker compose run --rm -T api python scripts/build_documents.py` to refresh `data/documents.csv` (hashes), then `python scripts/check_sources.py`.
4. Write or extend the ETL (extract-transform-load) module in `ingestion/etl/` that reads it, with numbered assumptions in the module docstring, then `python scripts/build_assumptions.py`.
5. `dvc add data/raw && dvc push`, and commit `data/raw.dvc` with the registers. Never commit files under `data/raw/`.
