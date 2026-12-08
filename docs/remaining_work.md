# BharatLCA-Auto: remaining work to the Grand Finale

Checked against the Round 1 PDF on 8 December 2026 (repo commit 61ff2af).
Deadlines from PDF §6.1:
- Week 6 ends 12 Dec: v1.0 with DOI, and the offline image runs on a clean laptop.
- Week 7 is 13–15 Dec: demo video and three rehearsals.
- Grand Finale: 16–18 Dec.

"Team" means a person has to do it. "Input" means a file or account we don't have yet.

## A. Team actions (no code)

- [ ] **Sign off every source.** Provenance page, 12 sources (359 values); 0 approved so far (PDF §3, approver on
      every value).
- [ ] **Test the openLCA import.** Open openLCA 2.x, go to File → Import → Linked Data, and load the zip from
      About → "Database for openLCA 2.x". Report any error (PDF §7 demo: "export an openLCA package").
- [ ] **Review the assumptions register.** Get an external read of docs/assumptions_register.md from faculty or
      ICAT (PDF §6.3 risk mitigation).
- [ ] **Double-label the N3 gold set.** Two people independently label at least 300 values from at least 20
      documents (PDF §4.5 check 3). Procedure and blank rows: `curation/gold/README.md`,
      `python -m curation.gold template <run>`; then `python -m curation.gold score`.
- [ ] **Record the demo.** Record the demo video and a backup, then do three timed rehearsals of the 8-minute demo
      (Week 7).

## B. Inputs to download or provide

- [ ] **CAFE III draft.** BEE draft CAFE III norms PDF, saved to `data/raw/vehicles/`. Needed for the CS-A policy
      readout (super-credits, E20/CNG neutrality factors).
- [ ] **EF 3.1 package.** EF 3.1 characterisation factors and elementary-flow list (JRC EPLCA, free). Needed for PM,
      acidification, mineral resources and water, and for EF 3.1 flow UUIDs in the openLCA export.
- [ ] **Gemini API key.** Free tier, for N3 extraction. Put `GEMINI_API_KEY=...` in `bharatlca-auto/.env` (git-ignored).
- [ ] **BRSR reports.** About 20 company BRSR reports (steel, aluminium, component makers), as PDFs, for N3, in
      `data/raw/brsr/`.
- [ ] **EXIOBASE.** EXIOBASE 3 (free, Zenodo), India row, for N5 input–output closure.
- [ ] **Zenodo account.** Link a Zenodo account to the GitHub repository, for the v1.0 DOI.
- [x] **DVC remote.** Google Drive folder set up; 50 source files (407 MB) pushed on 8 Dec (see README "Data").
- [ ] **Logistics data.** Indian Railways and MoRTH freight factors for road and rail (Table 4: logistics "Full").
      GLEC as fallback.
- [x] **Diesel pathway data.** Not needed from outside: ICCT (2021) Table A.18, already registered, gives India diesel.

## C. Build: should-have (Week 6)

- [x] **N3 AI curation pipeline** (`curation/`, A-N3-01..09).
  - pdfplumber page selection → Gemini JSON extraction → checks (unit, range, verbatim span, value in span,
    in-report balance) → rule-parser comparison → triangulation (≥2 sources or flag) → review queue → Contribute.
  - Free-tier handling: cache by document hash, throttled queue with backoff and daily cap, rule-parser fallback.
  - Tested with a stand-in model (14 tests). Baseline rule-parser runs on the MSIL and Tata reports: 20 values, all
    checks pass.
  - [ ] **First Gemini run.** Needs the key and the BRSR PDFs, one command per report:
        `python -m curation.pipeline run data/raw/brsr/X.pdf --source-id ID --entity "Company" --fy 2024-25
        --output "t crude steel" --load` (register the source in `data/sources.csv` first).
- [x] **Review queue page** (`/review`) and API (`/review/queue`, `/review/{id}/decision`, `/review/runs`,
      `/review/runs/{id}/replay`, `/review/ready`, `/review/contribute`).
- [ ] **AI-extraction validation.** Scorer built (`curation/gold.py`: precision, recall, abstention, 95% CIs by
      document bootstrap) and wired into validation report section 3. Needs the gold set and the Gemini runs.
- [ ] **Recorded AI extraction run.** Recording and replay built (`curation/runs/`, Replay button on `/review`). The
      runs recorded so far are the rule parser; record the Gemini run once it has been made.
- [x] **Recycled-content override.** Scenarios slider "at least r recycled": battery from the BWMR minimum, steel and
      aluminium from the as-built share (engine/recycled.py, A-N7-15..19).
- [ ] **Logistics stage.** Road and rail, plus distribution to the dealer; coastal and import shipping as
      representative.
- [x] **Diesel powertrain fuel pathway.** 95 g CO2e/MJ WTW, B0, 36 MJ/L (fuels/diesel.py, A-N2-15/16); any diesel
      BOM uploaded through Contribute now runs. No diesel car in CS-A (the PDF's four powertrains).
- [x] **Separate gas reporting.** Fossil, biogenic and land-use GHGs in every Assess result (`ghg_split`, A-U-20).
- [ ] **Other EF 3.1 indicators.** PM, acidification, mineral resources and water. Needs the EF 3.1 input.
- [ ] **CAFE III cross-check.** Life-cycle evidence vs super-credits and neutrality factors in the CS-A readout.
      Needs the CAFE III input.
- [x] **Cut-off rule check.** All 4 cars pass: cut-off lines total about 0.2% of mass and GWP, no energy flow cut off
      (validation/cutoff.py, in the validation report).
- [x] **Supplier footprint summary.** Cradle-to-gate per component, on the Assess page (exports/pcf.py, A-X-04).
- [x] **ICAT ranked list.** CSV download on the Data quality page (`/quality/gaps.csv`), with what to collect and where.
- [x] **Insight generator check.** 209 live sentences re-derived, 0 failures (validation/insights_check.py, in the
      validation report). Fixed: 'a'/'an' before names, likelihood word now matches the rounded percent.
      IN-SYN-01 never fires on live data (no synthetic values in CS-A); it is covered by the unit test.

## D. Build: stretch (the team has asked for all of it)

- [ ] **CS-C body materials.** Body-in-white of equal stiffness and crash performance: steel by route with Green
      Steel Taxonomy bands, primary vs recycled aluminium, GFRP; mass effect on use-phase energy.
- [ ] **e-3W case.** L5 e-3W vs CNG auto.
- [ ] **N5.** Spend-based input–output closure for truncated flows (EXIOBASE).
- [x] **N8.** Confidential supplier vault: aggregates of at least 5 contributors, no one above 60%, sent through the
      Contribute checks (ingestion/vault.py, Contribute page, A-N8-01..04).
- [x] **N9.** PCF summary export (PACT-style fields) per vehicle and per component (`/export/pcf/{vehicle}`, A-X-05).

## E. Release and delivery

- [x] **Data-collection framework document.** docs/data_collection_framework.md (templates, AI curation, the five
      steps). Section 5 describes the built N3 pipeline.
- [x] **Scalability roadmap document.** docs/scalability_roadmap.md (PDF §7, phases P0–P3).
- [x] **Raw data under DVC.** Done (`data/raw.dvc`).
- [x] **DuckDB.** The engine reads the grid Parquet through DuckDB (grid/store.py; SQL over every processed table).
- [ ] **v1.0 release.** Contribute → release, git tag, GitHub release, Zenodo DOI shown on the About page.
- [ ] **Offline Docker image.** Built: dashboard + API on port 8080, seeds itself, warms every demo view in about
      20 s (docker-compose.offline.yml, scripts/offline_bundle.sh; tested on this Mac). Left: run
      `scripts/offline_bundle.sh` once Docker can pull `python:3.12-slim` (the pull timed out on 8 Dec), then the
      clean-laptop test with Wi-Fi off (team).
- [ ] **Final checks.** Full test suite, web build, validation report and register regenerated on the release
      commit.
- [ ] **Demo script.** It must cover:
  - switch states live;
  - move the purchase year and charging time and watch the break-even update;
  - trace a value to its page and approver;
  - replay the AI run;
  - show ICAT's top-3 data gaps;
  - export openLCA.

## Done (for reference)

- Database and engine.
- N1 grid layer, N2 fuel pathways, N4 data-gap ranking, N6 supply-chain switches, N7 end of life.
- CS-A and CS-B.
- Monte Carlo and Sobol.
- Dashboard: Assess, Compare, Battery, Scenarios, State map, Data quality, Contribute, Provenance, About.
- Insight generator.
- Five-step Contribute flow.
- Document hashes.
- Conflicting-sources and gap-filling rules.
- Brightway 2.5 cross-check.
- openLCA export.
- Methodology, validation report and assumptions register.
