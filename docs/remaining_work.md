# BharatLCA-Auto: remaining work to the Grand Finale

Checked against the Round 1 PDF on 8 December 2026 (repo commit 61ff2af).
Deadlines from PDF §6.1:
- Week 6 ends 12 Dec: v1.0 with DOI, and the offline image runs on a clean laptop.
- Week 7 is 13–15 Dec: demo video and three rehearsals.
- Grand Finale: 16–18 Dec.

Updated 14 December 2026: the app is live at <https://bharatlca-auto-ev-infra.vercel.app> (docs/deploy.md), with
sign-in, Google sign-in for the team and the artwork. The data now has a worked conflicting-sources example
(BF-BOF steel, A-M-27); the data-gap rankings and the result documents were regenerated after it. Release v1.0.3 was
published the same day (DOI 10.5281/zenodo.25188295) and the review queue was loaded on the hosted database
(247 values, all pending; it is empty after every reload, see section C).

"Team" means a person has to do it. "Input" means a file or account we don't have yet.

## A. Team actions (no code)

- [x] **Sign off every source.** Done on 9 Dec: 11 sources, 353 values, recorded in `data/signoffs.csv`.
      How: Provenance page → Reviewer (your name) → **Approve all** on each of the 11 real
      sources (353 values); never `synthetic-day1` (the API refuses it). The automatic check
      (`python -m ingestion.provenance_check`, A-PV-01) passes all 353: every value equals its template, and every
      quoted number of the 16 page-cited records is on its page; the GREET templates rebuild byte-for-byte from the
      workbook. It found two wrong citations, now fixed (Tata Motors production on p.582, not 583; Tigor kerb mass
      from the owner's manual p.235, not the brochure). Sign-offs are kept in `data/signoffs.csv` and re-applied on
      every rebuild while the source's values are unchanged (A-PV-02): sign off on this Mac, commit, rebuild the
      offline bundle.
- [ ] **Test the openLCA import.** Open openLCA 2.x, go to File → Import → Linked Data, and load the zip from
      About → "Database for openLCA 2.x". Report any error (PDF §7 demo: "export an openLCA package").
      Checked on 9 Dec without the app: all 133 entities parse with GreenDelta's olca-schema 2.7.0 and every
      reference resolves; the GUI import is the part left (about 5 minutes).
- [ ] **Review the assumptions register.** Get an external read of docs/assumptions_register.md from faculty or
      ICAT (PDF §6.3 risk mitigation).
- [ ] **Double-label the N3 gold set.** Two people independently label at least 300 values from at least 20
      documents (PDF §4.5 check 3). Part done on 10 Dec: one person labelled all 350 rows (62 pages, 21 reports)
      with the labelling page (`python -m curation.label_tool build`); 182 values, each checked against the page
      text. Left: about 13 more reports to pass 300 values, and a second labeller. Steps and report links:
      `handover/05_ai_extraction_and_gold_set.md` section 8.
- [ ] **Record the demo.** Record the demo video and a backup, then do three timed rehearsals of the 8-minute demo
      (Week 7).

## B. Inputs to download or provide

- [x] **CAFE III.** BEE draft (25 Sep 2025), Ministry of Power revised draft (16 Jul 2026, whose targets are the
      notified ones) and the PIB release (30 Sep 2026). Optional: the gazette text (S.O. 5346(E)).
- [x] **EF 3.1 package.** In `data/raw/ef31/`; flow UUIDs used in the openLCA export.
- [x] **Gemini API key.** Free tier, for N3 extraction. Put `GEMINI_API_KEY=...` in `bharatlca-auto/.env` (git-ignored).
- [x] **BRSR reports.** 21 FY2025-26 reports (steel, aluminium, component makers) in `data/raw/brsr/`.
- [x] **EXIOBASE.** EXIOBASE 3 IOT 2024 in `data/raw/exiobase/`. N5 also needs prices (see D).
- [x] **Zenodo account.** Link a Zenodo account to the GitHub repository, for the v1.0 DOI.
- [x] **DVC remote.** Google Drive folder set up; 50 source files (407 MB) pushed on 8 Dec (see README "Data").
- [x] **Logistics data.** India GHG Program rail and road papers, TERI non-urban road baseline (2024), Maruti's
      Scope 3 Category 4 and rail dispatch figures. No Indian survey of distances: assumed (A-L-03).
- [x] **Diesel pathway data.** Not needed from outside: ICCT (2021) Table A.18, already registered, gives India diesel.

## C. Build: should-have (Week 6)

- [x] **N3 AI curation pipeline** (`curation/`, A-N3-01..10).
  - pdfplumber page selection → Gemini JSON extraction → checks (unit, range, verbatim span, value in span,
    in-report balance) → rule-parser comparison → triangulation (≥2 sources or flag) → review queue → Contribute.
  - Free-tier handling: cache by document hash, throttled queue with backoff and daily cap, rule-parser fallback.
  - Tested with a stand-in model (14 tests). Baseline rule-parser runs on the MSIL and Tata reports: 20 values, all
    checks pass.
  - [x] **First Gemini run.** 23 reports (`curation/batch.csv`), 68 model calls, 241 values: 64 clean,
        48 flagged, 129 failed a hard check, 24 abstained. Failures are mostly real: quoted spans the model
        paraphrased, reports whose totals and intensities disagree, intensities per FTE, outputs with no range yet.
        Re-run the checks after a code change with `python -m curation.pipeline recheck --load`.
  - [x] **Page selection for Uno Minda and Endurance** (A-N3-10). Pages are now also found by the BRSR's own
        numbered Q1 / Q7 question. Uno Minda: p.304 and p.307, 10 values (6 clean; the 4 intensities are per
        "product", which has no range). Endurance: the annual report has no BRSR in it ("placed on the Company's
        website", p.63), so 0 tables is correct.
    - [x] **Endurance BRSR FY 2025-26** (`endurance-brsr-2025-26`, 9 Dec): 5 tables on 4 pages of 70, 6 values
          (energy, Scope 1 and 2, both years) in the review queue and 26 rows in the gold set; the physical
          intensities are abstained because the report says "Not Applicable".
  - [ ] **Review the queue** (team): approve or reject the 247 values on `/tools/review` (admin sign-in): the 241 of
        the first run and the 6 of the Endurance BRSR. A reload of the database empties the queue; fill it again
        from the recorded runs, without the reports or the API key:
        `for f in curation/runs/*-gemini.json; do python -m curation.pipeline replay "$f" --load; done`.
        Loaded on the local and the hosted database on 14 Dec (247 pending, 23 reports).
        Assisted review (14 Dec, A-N3-11 to A-N3-14): tick values, "Prepare review", and written rules suggest
        the five scores, a decision and a note for each, with the reasons. On the 247 values they suggest
        approving 116, rejecting 64 (not on the cited page, or not the number that balances), another look for 49
        and leave 18 for a person (16 with no plausible range for their output yet, 2 with a large change on the
        year before). The list shows each suggestion; "Select all" and one confirmed press per decision
        (approve, another look, reject) decide the selected values with that suggestion under the reviewer's
        name.
        Each value's card explains the suggestion and has a question box answered by the AI model from that
        value's record (needs `GEMINI_API_KEY`; set it on Vercel to use it on the hosted site).
        Steel makers (14 Dec, A-N3-15, A-N3-16): their approved values become a crude-steel process of the
        company (Scope 1 + 2 per tonne of crude steel), kept beside the Ministry of Steel route values and not
        used by any calculation unless chosen. One template uses one document; a company-year whose documents
        give different figures (Tata Steel: annual report and stand-alone BRSR) is listed once per document.
- [x] **Review queue page** (`/tools/review`) and API (`/review/queue`, `/review/{id}/decision`, `/review/runs`,
      `/review/runs/{id}/replay`, `/review/ready`, `/review/contribute`; assisted review: `/review/assist`,
      `/review/assist/approve`, `/review/assist/decide`, `/review/{id}/ask`, `/review/{id}/questions`).
- [x] **AI-extraction validation.** Scored on 10 Dec (`python -m curation.gold score`): Gemini precision 80.2 %
      (95 % interval 67–94), recall 100 %, precision after the checks 95.0 % on 182 gold values; in validation
      report section 3. Below the 300-value target and single-labelled (see A).
- [x] **Recorded AI extraction run.** 23 Gemini runs recorded in `curation/runs/`, replayable on `/tools/review`.
- [x] **Recycled-content override.** Scenarios slider "at least r recycled": battery from the BWMR minimum, steel and
      aluminium from the as-built share (engine/recycled.py, A-N7-15..19).
- [x] **Logistics stage.** 'distribution' stage in every result (engine/logistics.py, A-L-01..06): Maruti's own
      Scope 3 Category 4 per car (225 kg CO2e, level 1); otherwise inbound road, car carrier and rail to the dealer,
      imported cells by sea (about 125 kg CO2e per car). Coastal shipping is not modelled separately (no data).
- [x] **Diesel powertrain fuel pathway.** 95 g CO2e/MJ WTW, B0, 36 MJ/L (fuels/diesel.py, A-N2-15/16); any diesel
      BOM uploaded through Add data now runs. No diesel car in CS-A (the PDF's four powertrains).
- [x] **Separate gas reporting.** Fossil, biogenic and land-use GHGs in every Assess result (`ghg_split`, A-U-20).
- [x] **Other EF 3.1 indicators.** Particulate matter, acidification, water use and minerals and metals on the
      Assess page and in docs/ef31_indicators.md (engine/indicators.py, ingestion/etl/indicators.py, A-IND-01..08).
      Representative: pollutant-to-CO2 ratios from NTPC, Tata Steel, Hindalco and Maruti BRSRs (FY 2025-26, each
      figure checked on its page) and EXIOBASE 3; BS VI NOx limit and GREET exhaust and brake/tyre PM; EF 3.1
      factors incl. India's AWARE water factor. Finding: E20 ethanol drives water and acidification for the petrol
      and hybrid cars; coal power drives the BEV's acidification.
- [x] **CAFE III cross-check.** docs/cafe_cross_check.md (validation/cafe_check.py, A-CAFE-01..04): the BEV is
      credited as 2.24 petrol cars against a 5-44% life-cycle saving; E20's 8% neutrality factor vs 4.7-6.8% modelled.
- [x] **Cut-off rule check.** All 4 cars pass: cut-off lines total about 0.2% of mass and GWP, no energy flow cut off
      (validation/cutoff.py, in the validation report).
- [x] **Supplier footprint summary.** Cradle-to-gate per component, on the Assess page (exports/pcf.py, A-X-04).
- [x] **Build-your-own vehicle on Assess** (14 Dec, from the Codex review branch, checked and rebuilt on the
      current app). "Build or pick a vehicle" (Assess view): change the mass of any material in any component of a
      catalogue vehicle, or add one; kerb mass follows and energy use scales with the GREET mass elasticity, up to
      +/-30 % (engine/vehicle.py `build`, A-V-14..17; `bom_overrides` on `/assess`, `GET /materials`, contract
      1.3.0; web/src/tools/Builder.tsx; tests/test_build_vehicle.py). Same review: Hindalco gold-set units
      ("Million"), the damaged-grain ILUC row now cites RED II, the Treo quote marks the printed "kW" as [sic: kWh].
      The date on the Dzire brochure was checked on 14 Dec: "2024" in its source id is the model generation; the file on
      record is the edition with artwork dated 25 Aug 2026 (PDF created 3 Nov 2026), now noted in `data/sources.csv`.
- [x] **ICAT ranked list.** CSV download on the Data quality page (`/quality/gaps.csv`), with what to collect and where.
- [x] **Insight generator check.** 209 live sentences re-derived, 0 failures (validation/insights_check.py, in the
      validation report). Fixed: 'a'/'an' before names, likelihood word now matches the rounded percent.
      IN-SYN-01 never fires on live data (no synthetic values in CS-A); it is covered by the unit test.

## D. Build: stretch (the team has asked for all of it)

- [x] **CS-C body materials.** docs/cs_c_body_materials.md (validation/cs_c_body.py, A-CSC-01..07): steel by
      route with Green Steel Taxonomy bands, AHSS, primary vs recycled aluminium, GFRP; Kelly et al. (2015)
      substitution ratios; GREET 2025 mass-to-energy elasticity. Recycled aluminium is lowest for every car.
- [x] **e-3W case.** docs/cs_e3w.md (validation/cs_e3w.py, A-E3W-01..08): Mahindra Treo-class e-3W vs CNG auto,
      ITF and WRI inputs; 82 vs 147 g CO2e/km in Maharashtra (ITF: 75 vs 128). Bills of materials scaled from the
      CS-A cars (no 3W BOM published). On the Compare page: Case → Three-wheelers (`/tools/compare?case=e-3W`).
- [x] **N5.** Spend-based input–output closure of the truncated supply chain (engine/io_closure.py,
      ingestion/etl/exiobase.py, A-N5-01..06; docs/n5_io_closure.md). EXIOBASE 3 IOT 2024: India's motor-vehicle
      industry truncates 0.274 kg CO2e per € (paths through services, capital goods, packaging, at every tier).
      Priced from Mumbai ex-showroom averages (data/prices/vehicle_prices_mumbai.csv; update when prices change),
      GST 2.0 and the RBI 2024 rate: +1.5 t (Dzire petrol) to +4.3 t (City e:HEV) per car, 37–75 % of production.
      Off by default; Assess → "Truncated supply chain (N5)". Prices for the Dzire CNG and Tigor EV are survey
      values; a maker's page for them would firm them up.
- [x] **N8.** Confidential supplier vault: aggregates of at least 5 contributors, no one above 60%, sent through the
      Contribute checks (ingestion/vault.py, Add data (templates) page, A-N8-01..04).
- [x] **N9.** PCF summary export (PACT-style fields) per vehicle and per component (`/export/pcf/{vehicle}`, A-X-05).

## E. Release and delivery

- [x] **Data-collection framework document.** docs/data_collection_framework.md (templates, AI curation, the five
      steps). Section 5 describes the built N3 pipeline.
- [x] **Scalability roadmap document.** docs/scalability_roadmap.md (PDF §7, phases P0–P3).
- [x] **Raw data under DVC.** Done (`data/raw.dvc`).
- [x] **DuckDB.** The engine reads the grid Parquet through DuckDB (grid/store.py; SQL over every processed table).
- [x] **v1.0 release.** Tag v1.0.0, GitHub release, Zenodo DOI 10.5281/zenodo.24971625 (concept DOI
      10.5281/zenodo.24971624), shown on the About page from `data/release.json`. v1.0.1 (e-3W on Compare):
      10.5281/zenodo.24973759. v1.0.2 (Grand Finale build: EF 3.1 indicators, N5, sign-offs): 10.5281/zenodo.25021793.
      v1.0.3 (14 Dec: website, sign-in and roles, add data and review, second steel value, artwork):
      10.5281/zenodo.25188295.
- [ ] **Offline Docker image.** Built: dashboard + API on port 8080, seeds itself, re-applies the sign-offs, warms
      every demo view in about 20 s (docker-compose.offline.yml, scripts/offline_bundle.sh). Final bundle built
      10 Dec 00:29 IST from v1.0.2 (`dist/bharatlca-auto-offline.tar.gz`, 741 MB, git-ignored); checked from an empty
      database: v1.0.2 with its DOI, 353/353 values approved, EF 3.1 indicators, all documents. That bundle predates
      mandatory sign-in: its warm-up failed on the 401 and the demo had no admin. Rebuild it (the warm-up now signs in
      as a guest; `BHARATLCA_DEMO_ADMIN_EMAIL` / `_PASSWORD` make a presenter admin). Rebuilt 14 Dec 16:43 IST from
      v1.0.3 (801 MB) and checked from an empty database: warm-up done in 6 s, About data shows v1.0.3 with DOI
      10.5281/zenodo.25188295, guest sign-in works, 49 processes, 354 provenance rows, both steel values. Rebuilt again 14 Dec 23:15 IST
      (801 MB, 64-bit Intel/AMD) with the assisted review and the steel templates; the first start now puts the
      recorded AI runs in the review queue. Checked from an empty database: 247 values waiting with their
      suggestions, 26 recorded runs, presenter sign-in works. Linux steps are in docs/demo_script.md. Left: the
      clean-laptop test with Wi-Fi off, signed in (team).
- [x] **Final checks.** 9 Dec, after N5, the provenance check and the pedigree rule (A-INT-05: a Tier 3 value
      cannot score geographic 1 or 2; seven GREET yield factors rescored 2 → 3): full test suite, ruff, web build,
      sources (105), documents (87), register (199) and every result document regenerated. Re-run them if anything
      changes before the Finale.
- [x] **Demo script.** docs/demo_script.md: minute-by-minute, with the clicks, the numbers to say and fallbacks.
      Compare now has a BEV charging control, so the break-even moves with the charging time as the PDF promises.
      Step 3 shows the approver (sign-off done 9 Dec).

## Done (for reference)

- Database and engine.
- N1 grid layer, N2 fuel pathways, N4 data-gap ranking, N6 supply-chain switches, N7 end of life.
- CS-A and CS-B.
- Monte Carlo and Sobol.
- Dashboard: Assess, Compare, Battery, Scenarios, State map, Data quality, Add data (templates), Provenance, About (all under /tools), plus the Database (/db), Docs and Settings.
- Insight generator.
- Five-step add-data flow (Database > Add data, Submissions).
- Document hashes.
- Conflicting-sources and gap-filling rules.
- Brightway 2.5 cross-check.
- openLCA export.
- Methodology, validation report and assumptions register.
