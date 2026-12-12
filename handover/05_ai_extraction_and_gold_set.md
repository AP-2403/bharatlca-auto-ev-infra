# 05 N3 AI extraction, the review queue and the gold set

Last verified: 10 Dec 2026 at commit 316e81d.

N3 is the proposal's "verified AI curation": an AI model reads tables in company sustainability reports, automatic
checks catch its mistakes, and a person approves each value before it enters the database. The proposal also asks
us to measure how accurate the AI is on a "gold set" of values that people read from the reports themselves.

## Contents
1. What is extracted
2. The pipeline
3. Recorded runs and the review queue
4. The gold set: what it is and the rules
5. How the gold set was labelled (10 Dec 2026)
6. Corrections made after labelling
7. The score
8. What is left, with steps

## 1 What is extracted

From each BRSR (Business Responsibility and Sustainability Report), Principle 6, two tables in SEBI's standard format:

| Quantity id | Row of the report | Table |
|---|---|---|
| `energy_total` | Total energy consumed (A+B+C+D+E+F) | Question 1 |
| `energy_intensity_physical` | Energy intensity in terms of physical output | Question 1 |
| `scope1` | Total Scope 1 emissions | Question 7 |
| `scope2` | Total Scope 2 emissions | Question 7 |
| `ghg_intensity_physical` | Total Scope 1 and Scope 2 emission intensity in terms of physical output | Question 7 |

Each for two year columns (current and previous financial year). Definitions: `curation/spec.py`.

## 2 The pipeline (`curation/`)

| Step | Code | Notes |
|---|---|---|
| Page selection | `extract.py` `select_units` | Pages within 8 pages of the "Principle 6" heading, or pages that ask the numbered Question 1 or 7 at the start of a line, and that contain the target rows. One unit per (page, table). The model never sees the whole report (A-N3-10) |
| Extraction | `extract.py` | One Gemini call per unit, fixed JSON schema (`spec.py`): value as printed, unit as printed, period, quoted span. Cached by document hash + page + table + prompt version (A-N3-05) |
| Checks | `checks.py` | Unit, plausible range, quoted span really on the page, value inside the span, totals consistent within the report. "Hard" failures block a value |
| Rule parser | `extract.py` `RuleExtractor` | A hand-written parser for standard BRSR layouts: the fallback when no key is set and the second extractor for comparison; built on the Maruti Suzuki and Tata Motors reports |
| Orchestration | `pipeline.py` | Sub-commands `run`, `batch`, `replay`, `recheck`, `list`. A run is recorded in `curation/runs/`; `--load` puts its values in the review queue |
| Review | `queue.py`, API `/review/*`, Calculator > Review queue | Approve or reject each value; replay a recorded run |
| Scoring | `gold.py` | Section 7 |

Assumptions A-N3-01..10 are in the docstrings of these modules and in the register. The Gemini key is read from the
environment variable `GEMINI_API_KEY` (file `.env`, never committed). Without a key the recorded runs can still be
replayed and scored.

## 3 Recorded runs and the review queue

- Reports processed: `curation/batch.csv` (23 rows: path, source id, company, financial year, output unit).
- Every run is listed in [08_reference_tables.md](08_reference_tables.md), section 5.
- The review queue lives in the database table `review_item`. A freshly seeded database has 0 rows there; the queue
  is filled by running or replaying with `--load`, for example `python -m curation.pipeline replay curation/runs/<run>.json --load`. `docs/remaining_work.md` records 241 values awaiting
  review after the first batch (247 after the Endurance BRSR was added). Nobody has reviewed them yet.

## 4 The gold set: what it is and the rules

- File: `curation/gold/gold.csv`. One row per value a person could read: document hash, source id, PDF page,
  quantity, period, unit, `value_a` (labeller A), `value_b` (labeller B), `value` (agreed), `note`.
- Template rows come from the recorded runs' page list: `python -m curation.gold template curation/runs/<run>.json`.
- **People label it, not an AI.** It is the answer key for the AI; an AI-written answer key would hide shared
  mistakes and make the reported accuracy meaningless.
- **Held out.** Gold-set documents must not be used to tune the prompt or rules. Maruti Suzuki and Tata Motors are
  excluded because their tables were used to build the rule parser and tests.
- Proposal target (§4.5 check 3): at least 300 values from at least 20 documents, labelled twice independently.

## 5 How the gold set was labelled (10 Dec 2026)

One person labelled all 350 template rows on 62 pages of 21 FY 2025-26 reports, using a local labelling page:

```bash
docker compose exec -T api python -m curation.label_tool build   # renders pages into curation/gold/label/ (git-ignored)
open curation/gold/label/index.html                              # report page left, fields right
# click a number on the page to copy its printed text; Alt+N = not on this page; Alt+Enter = page done
# Export CSV -> gold_labels.csv, move it into the repository, then:
docker compose run --rm -T api python -m curation.label_tool apply <path>/gold_labels.csv
```

The page shows the report only, never an AI run. It needs `data/raw/brsr/` (DVC). `apply` writes only documents
whose pages are all marked done. Labelling conventions used:

- Copy the number exactly as printed, unit as printed; no conversion (the AI is asked for the same).
- "FY 2026" / "Current Financial Year" is period 2025-26; the other column is 2024-25.
- A value is filled once, on the page where it is printed; on continuation pages mark "not on page".
- Take values from the BRSR table, not from narrative chapters.
- Several columns (Tata Steel: standalone/consolidated × secondary/primary): standalone, secondary.
- Several products (Hindalco: aluminium and copper): the main product, others in the note.
- "Not applicable" or "–" in the report: leave empty.

Two tool fixes made during labelling: a leading dash before a number ("–19.20") is a separator, not a minus sign;
word positions are mapped through the PDF crop box (Motherson pages).

## 6 Corrections made after labelling

Every labelled value was then checked against the page text (number present, row, year column, unit), never against
an AI run. Corrections, each explained in the `note` column; the untouched export is `curation/gold/labeller_a_raw.csv`:

| Document | Problem | Correction |
|---|---|---|
| Amara Raja (both reports) | 19.57 / 19.15 entered as physical intensity is intensity per rupee of turnover; the physical row is "–" | Cleared |
| Exide, p.160 | Value was the renewable subtotal (A+B+C) | Cleared; total is on p.161 |
| Jindal Steel, p.72 | Figures from a narrative chapter | Cleared; BRSR table p.141 used (prints 35.63 / 0.69 labelled "Metric tonnes of CO2e", really million tonnes) |
| Jindal Steel, p.70 | Same value as p.141 entered twice | Kept on p.141 only |
| Tata Steel (both) | Unit | "Million tonnes CO2e" |
| Jindal Steel energy intensity | Unit typed as PJ; no unit printed | "not printed" |
| Exide | Unit "GJ Company" | "GJ" |

Result: **182 values from 21 documents** (per document: [08_reference_tables.md](08_reference_tables.md), section 6).
The other 168 rows are continuation pages or values the reports do not give.

## 7 The score

`docker compose run --rm -T api python -m curation.gold score` compares the latest Gemini run of each document with
the gold values (correct = within 0.1 %; an extracted value with no gold value counts as wrong; 95 % intervals by
bootstrap over documents, A-N3-09).

| Measure | Value (95 % interval) |
|---|---|
| Documents / gold values | 21 / 182 |
| Values the AI returned | 227 |
| Correct | 182 |
| Precision (returned values that are right) | 80.2 % (67.1–94.1) |
| Recall (gold values found) | 100 % |
| Abstention (gold values not returned) | 0 % |
| Precision of values that pass the automatic checks | 95.0 % (83.7–100) |
| Inter-labeller agreement | not available (one labeller) |

The 45 wrong values: Tata Steel 30 (the AI returned consolidated and primary-energy columns as well as standalone),
Hindalco 8 (copper instead of aluminium), Jindal Steel 5 (narrative-chapter figures), Exide 2 (renewable subtotal).
The validation report (section 3) carries these numbers and states that the set is single-labelled and below target.
Possible improvement, to be developed on documents outside the gold set: tell the model which column to take in
multi-column tables.

## 8 What is left, with steps

### 8.1 Reach at least 300 values (about 13 more reports)

Candidate FY 2025-26 reports, found by web search on 10 Dec 2026, not yet downloaded or opened (some stock-exchange
filings begin with a cover letter):

| Company | Link |
|---|---|
| Mahindra & Mahindra | https://www.mahindra.com/sites/default/files/2026-07/Business%20Responsibility%20and%20Sustainability%20Report%202025-26.pdf |
| Bajaj Auto | https://www.bajajauto.com/-/media/images/bajajauto/media-kit/press-release/new-annual-reports/fy2025-26/bal_brsr_fy2025-26.pdf |
| Hero MotoCorp | https://nsearchives.nseindia.com/corporate/HEROMOTO_10072026220626_StxintimationBRSR.pdf |
| TVS Motor | https://nsearchives.nseindia.com/corporate/TVSMOTOR_29062026140924_NSEBSEIntimationBRSR2526_sd.pdf |
| Ashok Leyland | https://nsearchives.nseindia.com/corporate/BRSR_500477_20072026173605.pdf |
| Eicher Motors | https://nsearchives.nseindia.com/corporate/BRSR_505200_25072026151943.pdf |
| Hyundai Motor India | https://nsearchives.nseindia.com/corporate/HMILNSE_03082026184759_BRSRHMIL.pdf |
| Sundram Fasteners | https://www.sundram.com/pdf/SFLBRSRReport2026.pdf |
| MRF | https://nsearchives.nseindia.com/corporate/MRF_14072026183045_BRSR.pdf |
| Balkrishna Industries | https://nsearchives.nseindia.com/corporate/BALKRISIND_06072026180240_LetterforBRRsignedfinal.pdf |
| Apollo Tyres (annual report, BRSR inside) | https://nsearchives.nseindia.com/annual_reports/AR_29578_APOLLOTYRE_2025_2026_A_11077364_06072026125039.pdf |
| Hindustan Zinc | https://integratedreport.hzlindia.com/annual-integrated-report-fy-2025-26/pdf/Business%20Responsibility%20&%20Sustainability%20Report%20HZL.pdf |
| Shriram Pistons & Rings | https://nsearchives.nseindia.com/corporate/SHRIPISTON_03072026141820_BRSRINTIMATIONFY2026FINAL.pdf |
| Spare: ZF CVCS (WABCO India) | https://nsearchives.nseindia.com/corporate/WABCOINDIA_02072026164845_sdSEBRSR.pdf |

Steps for each report:

1. Download into `data/raw/brsr/`. If a stock-exchange link refuses, open nseindia.com in the browser first.
2. Open it: confirm it is the FY 2025-26 BRSR and has the Principle 6 tables.
3. Register it: a row in `data/sources.csv`, then `python scripts/build_documents.py` and
   `python scripts/check_sources.py`; a row in `curation/batch.csv`.
4. Run the extraction (needs `GEMINI_API_KEY`):
   `docker compose run --rm -T api python -m curation.pipeline run data/raw/brsr/<file>.pdf --source-id <id> --entity "<company>" --fy 2025-26 [--output "t crude steel"] --load`
   (or `python -m curation.pipeline batch curation/batch.csv`). The run is written to `curation/runs/`.
5. `python -m curation.gold template curation/runs/<new run>.json` appends blank rows to `gold.csv`.
6. `python -m curation.label_tool build`, label the new pages, export, `apply` (section 5). Do not look at the run.
7. `python -m curation.gold score`, then `python -m validation.report`.
8. `dvc add data/raw && dvc push`; commit `data/raw.dvc`, the registers, the run, `gold.csv`, the report.

Done when the score prints `"meets_target": true` (≥ 300 values, ≥ 20 documents).

### 8.2 Second labeller

A second person labels the same pages without seeing the first labels. The labelling page currently writes
`value_a`; for the second pass, label in a different browser profile, export, and copy the exported `value_a`
column into `value_b` of `gold.csv` (matching rows by document hash, page, quantity, period). Where the two differ,
both look at the page and agree the `value`. The scorer then reports inter-labeller agreement.

### 8.3 Review the queue

Load it (`python -m curation.pipeline replay <run.json> --load` for each run, or `batch ... --load`), open the Review page, approve or reject each value using the
quoted span and the failed checks shown. Approved values go through the Contribute checks into the database.
