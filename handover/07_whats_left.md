# 07 What is left to do

Last verified: 10 Dec 2026 at commit 316e81d. Deadlines: rehearsals and video 13–15 Dec; Grand Finale 16–18 Dec 2026.

[../docs/remaining_work.md](../docs/remaining_work.md) is the long checklist kept during the build. This file is the
current short list with steps. Nothing below needs new modelling; it is testing, labelling, review and release.

## Contents
1. Summary table
2. Rebuild and test the offline bundle on a clean laptop
3. Gold set: from 182 to 300+ values, and a second labeller
4. Review the AI-extracted values
5. Import the openLCA package in the desktop application
6. Outside review of the assumptions register
7. Demo script updates, rehearsals, backup recording
8. Optional: maker price pages
9. Release v1.0.3
10. First hour for a new teammate

## 1 Summary table

| # | Task | Who can do it | Effort | Blocks the demo? |
|---|---|---|---|---|
| 2 | Offline bundle: rebuild, then clean-laptop test with Wi-Fi off | Anyone with Docker | 1 h | Yes |
| 3 | Gold set to ≥ 300 values (about 13 more reports), second labeller | Two people, one with the Gemini key | 3–4 h | No (reported honestly as below target) |
| 4 | Review the AI values in the Review queue | Anyone who can read a BRSR table | 2–3 h | No |
| 5 | openLCA desktop import test | Anyone | 15 min | It is a demo step |
| 6 | Outside review of assumptions | Faculty or ICAT contact | External | No |
| 7 | Demo script updates, three rehearsals, backup video | Presenter | Half a day | Yes |
| 8 | Maker price pages for Dzire CNG and Tigor EV | Anyone | 30 min | No |
| 9 | Release v1.0.3 (done 14 Dec, DOI 10.5281/zenodo.25188295) | Team lead (GitHub and Zenodo access) | Done | No |

## 2 Rebuild and test the offline bundle on a clean laptop

Why: the proposal promises the demo runs on one laptop with no network. The bundle in `dist/` predates the gold-set
commit, so the validation report inside it is old.

1. On the build machine, with network: `scripts/offline_bundle.sh` (builds the dashboard, the image and
   `dist/bharatlca-auto-offline.tar.gz`).
2. Copy `dist/bharatlca-auto-offline.tar.gz` and `dist/docker-compose.offline.yml` to a laptop that has never had
   the project (only Docker Desktop).
3. `docker load -i bharatlca-auto-offline.tar.gz`, turn Wi-Fi off, then
   `docker compose -f docker-compose.offline.yml up -d`. Wait for "warm-up done" in the log (about a minute; the
   warm-up signs in as a guest by itself).
4. Make a presenter admin if you did not set `BHARATLCA_DEMO_ADMIN_EMAIL` / `BHARATLCA_DEMO_ADMIN_PASSWORD`:
   `docker compose -f docker-compose.offline.yml exec app python -m api.auth create-admin --email demo@bharatlca.local --name Presenter`.
   Open http://localhost:8080, sign in with it (not Google: no network) and walk the demo script ([../docs/demo_script.md](../docs/demo_script.md)) end to end.

Done when, with Wi-Fi off: sign-in works and every page loads, the Review queue included; About shows the release and DOI; Provenance shows 353 of 353 values
approved; Assess shows "Other impacts" (the EF 3.1 indicators); Compare updates when state, year and charging change; the openLCA
zip downloads. Record the date and laptop in `docs/remaining_work.md` (section E, "Offline Docker image").

## 3 Gold set: from 182 to 300+ values, and a second labeller

Why: proposal §4.5 check 3 asks for ≥ 300 values from ≥ 20 documents, labelled twice. We have 182, labelled once.
Full procedure, the 13 candidate report links and commands:
[05_ai_extraction_and_gold_set.md](05_ai_extraction_and_gold_set.md), section 8.

Done when `python -m curation.gold score` prints `"meets_target": true` and a non-empty `labeller_agreement`, and
`python -m validation.report` has been re-run and committed.

## 4 Review the AI-extracted values

Why: nothing the AI extracts may enter the database without a person's approval (proposal N3).
State: about 247 values from the recorded Gemini runs (26 run files in `curation/runs/`, including rule-parser runs) have never been reviewed; the database table `review_item` is empty on
a fresh seed.

1. Load the queue: for each file in `curation/runs/`,
   `docker compose run --rm -T api python -m curation.pipeline replay curation/runs/<file>.json --load`.
2. Open the dashboard → Review queue. For each value compare with the quoted span and the page; reject values with a
   hard check failure unless the report clearly supports them.
3. Approved values are sent through the Contribute checks (`/review/contribute`).
   Vehicle makers and steel makers become a process template (A-N3-08, A-N3-15); other sectors are refused until a
   mapping is written. When two documents of a company give different figures (Tata Steel: annual report and
   stand-alone BRSR) the company-year is listed once per document; send the one whose boundary is wanted (A-N3-16).

Done when the queue shows no pending items. Then re-run the three check scripts and the tests.
Caution: approving values changes the database content; agree with the team lead before doing it on the demo build.

## 5 Import the openLCA package in the desktop application

1. Install openLCA 2.x (free, openlca.org).
2. Dashboard → About → "Database for openLCA 2.x" (or `GET /export/openlca`) downloads a zip.
3. In openLCA: create an empty database, File → Import → Linked Data (JSON-LD), choose the zip.

Done when the import finishes without errors and a process (for example crude steel, BF-BOF route) opens with its
inputs, outputs and flows. Checked so far without the application: all 133 entities parse with the olca-schema
2.7.0 package and every reference resolves. Record the result in `docs/remaining_work.md` (section A).

## 6 Outside review of the assumptions register

Send [../docs/assumptions_register.md](../docs/assumptions_register.md) (its first lines give the current count of entries and of those marked provisional) to a
faculty member or an ICAT (International Centre for Automotive Technology) contact; proposal §6.3 lists this as a
risk mitigation. Record who reviewed, when, and each comment; change an assumption only in the module docstring,
then run `python scripts/build_assumptions.py`.

## 7 Demo script updates, rehearsals, backup recording

[../docs/demo_script.md](../docs/demo_script.md) is the 8-minute run of show. Before rehearsing:

- Re-read every number on the demo laptop after the final rebuild and correct the script (Monte Carlo medians move
  slightly).
- The step "About → openLCA" names release v1.0.1; the current release is v1.0.2 (or v1.0.3 after task 9).
- The answer to "How accurate is the AI?" was updated on 10 Dec to the scored figures; update it again if the gold set grows.
- Three timed rehearsals; record the demo and keep the backup video on the laptop and on a USB stick.

## 8 Optional: maker price pages

`data/prices/vehicle_prices_mumbai.csv` holds the Mumbai ex-showroom prices used by N5. The Dzire CNG and Tigor EV
rows are averages of observed prices, not maker pages. If the makers' own price pages are saved as PDFs: add them to
`data/raw/costs/`, register them, update the rows and the `source` column, re-run
`python -m validation.n5_io_closure` and the tests. Prices move, so the file is meant to be updated.

## 9 Release v1.0.3

After the tasks above that change repository content:

1. All checks and tests green; regenerate `docs/validation_report.md`.
2. Bump the version in `CITATION.cff` (version and date) and run `python -m scripts.release_meta set v1.0.3` for
   `data/release.json`; update the README status line.
3. Commit, tag `v1.0.3`, push the tag, create the GitHub release. The Zenodo webhook mints the DOI; add the new DOI
   to `CITATION.cff` and run `python -m scripts.release_meta doi <new DOI>`, commit.
4. Rebuild the offline bundle so About shows the new version (task 2).

## 10 First hour for a new teammate

1. Read `handover/README.md`, then 01.
2. Clone, `docker compose up -d db api`, seed, open http://localhost:8000/docs (01 section 5).
3. Run the three check scripts and one fast test file (01 section 7).
4. Start the dashboard (`cd web && npm install && npm run dev`) and click through the ten pages with
   `docs/demo_script.md` beside you.
5. Ask the team lead for DVC access only if your task needs raw documents (tasks 3 and 8).
6. Pick a task from the table above and tell the team which one.
