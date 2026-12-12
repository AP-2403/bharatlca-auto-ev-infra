# BharatLCA-Auto: scalability roadmap

This roadmap expands PDF §7. It has four phases, P0 to P3. For each phase it lists what the current design already
supports and what has to be added. Audience: ICAT, the Ministry of Heavy Industries, and anyone planning to host or
extend the database.

The design scales for three reasons (PDF §7):
- State is a dimension of the data, not a separate model.
- Pipelines are code rather than spreadsheets.
- Every release can be reproduced from its hash.

## Summary

| Phase | When | Expansion (PDF §7) |
|---|---|---|
| P0: Prototype | Dec 2026 | Car and battery; all-state grid; about 10 materials and 8 processes; open release with DOI |
| P1: ICAT pilot | 6–12 months | Two- and three-wheelers (including lead-acid e-rickshaws) and buses; data campaigns ranked by N4, with ACMA, SIAM and steel associations as aggregators; supplier data in PACT/Catena-X formats |
| P2: National reference | 1–3 years | Hosted by ICAT as a GLAD node; PCF verification workflow; links to CCTS, BRSR, ELV-EPR and Battery Pack Aadhaar data; CAFE III life-cycle cross-checks; EU battery and CBAM fields once those rules are final |
| P3: Cross-sector | after P2 | Same schema and AI pipeline reused for other manufacturing sectors |

## P0: Prototype (December 2026)

What is in the repository now:

| Item | Status |
|---|---|
| Vehicles | Four compact cars: petrol-E20, CNG, strong hybrid and BEV (case study A) |
| Battery | LFP and NMC-811 packs per kWh, cell origin, recycling and second life (case study B) |
| Grid | 34 states and union territories, 2025–2045: historical, plus slow, planned and accelerated scenarios; time-of-day and charging profiles |
| Inventory | 49 unit processes and 65 flows. The PDF target was about 10 materials and 8 processes |
| Sources | 69 registered sources, each with tier and licence |
| Methods | Monte Carlo with common random numbers, Sobol indices, data-gap ranking, Brightway 2.5 cross-check |
| Contribution | Five-step add-data flow (Database > Add data), confidential supplier vault, openLCA and PCF exports |
| Release | Versioned releases with data hash. Still to do for P0: the v1.0 tag, the Zenodo DOI and the offline Docker image (`docs/remaining_work.md`) |

## P1: ICAT pilot (6–12 months)

**New vehicle segments: two-wheelers, three-wheelers and buses**

What the design already supports:
- A vehicle is a BOM template plus use-phase parameters.
- A new segment needs no engine change: upload a BOM template for each model through the add-data flow (Database > Add data).
- The use-phase model (PDF Eq. 1) takes energy per km, real-world factor and lifetime as inputs.
- The grid layer already covers every state.

What to add:
- Real-world factors and lifetimes per segment (ICAT/ARAI type-approval data).
- A lead-acid battery inventory for e-rickshaws.
- Duty cycles for buses: Table 4 lists commercial duty cycles under "Framework".
- The L5 e-3W case planned as a stretch for P0.

**Data campaigns ranked by N4**

What the design already supports:
- The data-gap ranking names each input, what to collect and who holds it.
- The ranking is downloadable as CSV (`/quality/gaps.csv`).

What to add:
- A campaign is run per item on the list.
- ACMA (components), SIAM (vehicles) and the steel associations act as aggregators. Each fills the templates for
  its members and submits them through the five steps.

**Supplier data in PACT/Catena-X formats**

What the design already supports:
- The PCF summary export (`/export/pcf/{vehicle}`) uses fields from the PACT data model.
- The supplier vault takes confidential values and publishes only aggregates of at least 5 companies, with no
  single company above 60%.

What to add:
- An import path from PACT and Catena-X documents into the process template.
- Signed contributor tokens and a separate database role for the vault (A-N8-04).

**AI curation at scale**

What to add:
- After the first N3 run on about 20 companies, extend extraction to every listed company's BRSR Core report.
- Keep the gold-set accuracy check in CI for each new document type.

## P2: National reference (1–3 years)

**Hosted by ICAT as a GLAD node**

What the design already supports:
- Every process carries ISO 3166-2 location, reference year, pedigree and source.
- The openLCA JSON-LD export is the exchange format GLAD nodes accept.

What to add:
- Hosting: PostgreSQL, the API and the dashboard, which run in Docker Compose.
- A public release channel.
- Mapping of the flow list to the EF 3.1 elementary flows. This needs the EF 3.1 package.

**PCF verification workflow**

What the design already supports:
- PCF summaries carry their release, data hash and contributing processes.

What to add:
- A verifier role in the add-data flow, with a status for verified PCFs.
- Primary-data share from the supplier's own data. The P0 export sets it to 0 (A-X-05).

**Links to national data systems**

What the design already supports:
- CCTS targets (aluminium notified, steel draft), BRSR Principle 6 and the BWMR and ELV-EPR minimums are already
  loaded from their publications.

What to add:
- Scheduled ETL connectors to the CCTS registry, BRSR filings, the CPCB EPR portals and Battery Pack Aadhaar
  records, as each system opens an interface.

**CAFE III life-cycle cross-checks**

What the design already supports:
- Case study A reports life-cycle GHG per km for the four CAFE III credit classes.

What to add:
- The super-credit and neutrality-factor comparison, from the final CAFE III notification. The draft is still
  needed for P0.

**EU battery passport and CBAM fields**

What to add:
- Extra optional template fields once the EU rules are final: carbon footprint class and recycled-content shares
  for the battery passport; embedded emissions of steel and aluminium for CBAM.
- The recycled-content model (`engine/recycled.py`) already has the share fields needed.

## P3: Cross-sector

What the design already supports:
- Nothing in the templates, integration rules, five-step flow or AI pipeline is specific to vehicles.
- Process templates describe any unit process.
- The source register, pedigree, gap-filling and conflict rules are sector-neutral.
- The BRSR Principle 6 parser already reads company-level data that every listed manufacturer reports.

What to add:
- Sector BOM or recipe templates, for example cement, textiles and electronics.
- Sector-specific plausibility ranges for the checks.
- One case study per sector to validate against.

## Scaling the system itself

| Pressure | Approach |
|---|---|
| More states, years and scenarios | The grid layer is a table keyed by state, year and scenario (Parquet). Adding rows needs no code. |
| More processes | The matrix engine solves sparse systems (SciPy). State and year are parameters, so a new state or year adds data rows, not processes. |
| More contributors | Templates, automatic checks and the four-eyes review spread the work. The audit log records every step. |
| More documents for AI curation | Cache by document hash, throttled batch queue, local open-weight model as fallback (PDF §6.2). |
| Reproducibility | DVC for source documents, committed processed tables, releases with git commit and data hash, and a DOI per major release. |
