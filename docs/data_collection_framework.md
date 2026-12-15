# BharatLCA-Auto: data-collection framework

This document describes how data enters BharatLCA-Auto. The Round 1 PDF promises this framework as part of the final
prototype (§6.1: "the documented data-collection framework (templates, AI curation, the steps for adding a
dataset)"). It is written for anyone who wants to add data: ICAT, an industry association, a supplier or a
researcher. Adding a dataset needs no code change.

Contents:
1. What every value must carry
2. Templates
3. The five steps for adding a dataset
4. Integration rules applied to every value
5. AI curation (N3)
6. Confidential supplier data (N8)
7. Source documents and versioning
8. What to collect next

## 1. What every value must carry

Every number in the database has:

| Field | Meaning | Where it is checked |
|---|---|---|
| Source | an entry in the source register `data/sources.csv` (title, publisher, tier, licence, URL) | `scripts/check_sources.py`, the `provenance` check |
| Location in the source | table or page reference, and the quoted text span the value comes from | process template `provenance` |
| Unit | converted to the flow's reference unit with pint | `integration/units.py`, the `unit` check |
| Place and year | ISO 3166-2:IN state code (or `IN` for national) and reference year | `integration/geo.py`, the `reference` check |
| Data quality | pedigree: reliability, completeness, temporal, geographic, technological (1 best, 5 worst) | `integration/pedigree.py`; turned into a log-normal uncertainty |
| Gap-filling level | 1 to 5, as in §4 below | `integration/gapfill.py` |
| Approver | the reviewer who approved it, with the date | step 4 below; shown on the Provenance page |

Source tiers (PDF Table 5):
- Tier 1: official Indian data.
- Tier 2: Indian disclosure or literature.
- Tier 3: international proxy, always flagged.

Licences: only open or citable licences are allowed, and the list is in `scripts/check_sources.py`. No licensed
database (for example ecoinvent) is stored or redistributed (PDF §5).

## 2. Templates

There are three templates, frozen in Week 1 as contracts. Each comes as an Excel file and a JSON schema, and either
form can be uploaded.

| Template | Use it for | Excel | Schema |
|---|---|---|---|
| Process | a unit process: inputs and outputs per reference amount, each with pedigree and provenance | `contracts/templates/process_template.xlsx` | `process.schema.json` |
| BOM | a vehicle and its bill of materials (component, material flow, mass) | `bom_template.xlsx` | `bom.schema.json` |
| Grid | state-year grid factors, time-of-day profiles, charging profiles | `grid_template.xlsx` | `grid.schema.json` |

Blank templates can also be downloaded from Calculator > Add data (templates) (step 1) or from `GET /templates/{kind}`. Who may do what: reading is open to every signed-in person; adding data needs Read & write access; approving and publishing needs Full access (admin).

Required fields:
- **Process template:** `sources` (id, title, publisher, tier, licence), `flows` (id, name, kind, unit) and
  `processes`.
  - Each process needs id, name, reference flow and amount and unit, state code, year and exchanges.
  - Each exchange needs flow, direction, amount, unit, pedigree and provenance.
- **Optional process fields:**
  - `gapfill_level`, `is_synthetic` and `ml_estimate`;
  - `candidates`: conflicting values kept side by side;
  - `provenance.doc_sha256` and `provenance.extractor`, for values extracted by AI.

## 3. The five steps for adding a dataset

These are the steps in PDF §5. Each step is written to `audit_log` with the actor, the time and the state before and
after.

| Step | What happens | Dashboard | API | Command line |
|---|---|---|---|---|
| 1. Fill the template | Fill the template, or let AI curation propose the values (§5 below) | Database > Add data (or Calculator > Add data (templates)): upload | `POST /contribute` | `python -m ingestion.contribute add FILE --kind process --submitter NAME` |
| 2. Automatic checks | Schema, units, references, ranges, balances, licence, unique ids, conflicting sources, gap-filling level; outliers and quotes not on their page are flagged for the reviewer (A-C-10) | Database > Add data: check list | (part of step 1) | (part of `add`) |
| 3. Data-quality score | Proposed as the mean pedigree (process); assigned by the reviewer (BOM, grid; A-C-01) | Database > Submissions: review box (admin) | `POST /contribute/{id}/decision` | `decide ID --dq 2.5` |
| 4. Reviewer approval | A second person approves or rejects; the reviewer cannot be the submitter (A-C-02) | Database > Submissions: approve / reject (another admin) | `POST /contribute/{id}/decision` | `decide ID --reviewer NAME --approve` |
| 5. Versioned release | Approved data is written for the engine; the release records the git commit and a hash of the released data | Database > Submissions: publish a release (admin) | `POST /releases` | `release --actor NAME --version v1.0.0` |

A submission whose checks fail stays as `checks_failed`, and the failure reasons are shown. To correct it, fix the
template and upload it again. A released id is never overwritten: corrections come in as new ids.

`tests/test_contribute.py` walks through all five steps (`test_process_five_steps`). It also checks that a release
reaches the engine (`test_release_reaches_engine`).

## 4. Integration rules applied to every value

These are the rules in PDF §5, implemented in `integration/` and run in step 2 and in CI.

- **Standardisation.** Units are converted to SI or reference units, flows are mapped to the flow list, states are
  normalised to ISO 3166-2:IN, and each value carries a reference year.
- **Checks.**
  - Units and plausibility ranges (for example, grid factors must be 0 to 1.5 kg CO2/kWh).
  - Balances where inputs and outputs are both reported: charging-profile weights must sum to 1, and a
    time-of-day profile must have 24 hours.
  - Every exchange must point to a registered source.
  - The full validation suite (mass, energy and carbon balance; benchmarks) runs on every release; see
    `docs/validation_report.md`.
  - Plausibility ranges of process values (`RANGES` in `integration/validate.py`, A-INT-06): aluminium smelting
    electricity, alumina per kg of aluminium, smelting CO2, crude steel per kg of steel product, CO2 per kg of crude
    steel, CO2 of vehicle assembly, CO2 per kWh. A value outside its range refuses the template.
- **Flags for the reviewer** (`integration/plausibility.py`). These cannot prove a value wrong, only unusual, so
  they do not refuse the template. A flagged submission can be approved only with a written note (A-C-10).
  - *Compared with earlier values* (A-C-11): an amount more than twice the highest, or less than half the lowest,
    of the values already in the database for the same product and flow.
  - *Quote on the cited page* (A-C-12): when the source's PDF is held on this copy and a page number is given,
    every number of the quoted words must be on that page. Quotes that could not be checked are counted in the
    result, so the reviewer knows to open the source.
- **Conflicting sources** (`integration/conflicts.py`).
  - All candidate values are kept side by side.
  - The value with the best mean pedigree is used; a tie goes to the lower tier.
  - The spread between candidates is added to the uncertainty.
- **Gap-filling order** (`integration/gapfill.py`):
  1. Indian value at the matching state and year.
  2. Indian value adjusted in time or place.
  3. Indian disclosure via N3.
  4. International proxy re-run with Indian energy.
  5. Flagged ML estimate. Level 5 is never used for a headline result; the API refuses it with HTTP 422.
- **Synthetic data** is tagged `is_synthetic` and badged in the dashboard.

## 5. AI curation (N3)

N3 is built in `curation/`. Running it on new reports needs a Gemini API key (in the git-ignored `.env`) and the
BRSR PDFs. The pipeline (PDF Fig. 2) is:

1. **Ingest.** pdfplumber selects only the BRSR Principle 6 pages that carry the energy table (Q1) and the emissions
   table (Q7). For the Maruti Suzuki report this is 2 pages of 257.
2. **Extract.** Gemini (free tier) gets one call per table, with a fixed JSON schema. It returns each value with the
   unit as printed and the quoted span. Results are cached by document hash, and the model version is logged with
   every value.
3. **Check.** Every value is checked for:
   - unit (converted with pint);
   - plausibility range per physical output (for example 0.05–1.5 t CO2e per vehicle);
   - that the quoted span appears verbatim on the page;
   - that the value is a number inside the span;
   - the report's own balance: total energy ÷ energy intensity and (Scope 1 + 2) ÷ GHG intensity must give the same
     production volume.
4. **Triangulate.** The rule-based parser reads the same pages, and any disagreement is flagged. A value must be
   corroborated by the in-report balance or by a second document; otherwise it is flagged "single source".
5. **Approve.** On the Review queue page (Calculator > Review queue, `/tools/review`, admins only) a person approves each value and sets its pedigree.
   - A failed check cannot be approved; the reviewer can only reject it or send it back for re-extraction.
   - A flagged value needs a written note.
   - Every decision is in `audit_log`.
6. **Release.** The approved values of one company-year become a process template (vehicle makers: plant-gate
   Scope 1 + 2 per vehicle, A-N3-08; steel makers: Scope 1 + 2 per tonne of crude steel, A-N3-15). One template
   uses one document: when two documents of a company give different figures the reviewer chooses (A-N3-16). The template goes through the five steps of §3, so a second reviewer approves
   it before it is released.

No output from the language model enters the database without passing the checks and a human approver.

Commands:

```bash
python -m curation.pipeline run data/raw/brsr/X.pdf --source-id ID --entity "Company" --fy 2024-25 \
    --output vehicle --load              # --extractor rule for the parser only
python -m curation.pipeline replay curation/runs/RUN.json      # same outputs, checks re-run, no model call
python -m curation.gold score            # accuracy on the gold set (curation/gold/README.md)
```

Free-tier limits are handled by five measures:
- page pre-filtering;
- one call per table;
- a throttled queue (8 calls a minute, 200 a day by default), with backoff on 429 and 5xx;
- a cache, so nothing is extracted twice;
- the rule-based parser as fallback when there is no key or the daily cap is reached.

Every run is recorded in `curation/runs/`: the page text sent, the raw output, every check and the values the model
abstained on. A run can be replayed from the dashboard for the demo.

Accuracy is reported on a double-labelled gold set of at least 300 values from at least 20 documents. The report
gives precision, recall and abstention before review, with 95% confidence intervals from a document-level
bootstrap, plus precision after the checks to show what the verification layer adds (validation report section 3).

## 6. Confidential supplier data (N8)

Suppliers can give one confidential number per product, either kg CO2e or kWh of electricity per unit:
- **Where:** the vault card on Calculator > Add data (templates), or `POST /vault/entries`.
- **How it is stored:** in the separate `vault` schema, with the company name stored only as a salted hash.
- **What is published:** only an aggregate, and only when at least 5 companies reported it and no single company
  makes up more than 60% of the total.
- **What an aggregate shows:** the number of companies, the mean and the coefficient of variation. Minimum and
  maximum are never shown.
- **How it reaches the engine:** a publishable aggregate goes through the same five steps as a template; nothing
  enters the engine without review.

The assumptions are A-N8-01 to A-N8-04. A hosted vault would need extra protection (A-N8-04).

## 7. Source documents and versioning

- **Source documents** are in `data/raw`, versioned with DVC; the remote is a Google Drive folder. Run
  `dvc pull` to get them; see the README "Data" section.
- **Document hashes.** Loaders record the SHA-256 of each document and warn when a document changes.
- **Processed tables** are in `data/processed`, committed to git, with JSON snapshots. A clean clone without raw
  documents gives the same results.
- **Releases.** Each release records its version, git commit and data hash, so any result can be reproduced from
  its release.

## 8. What to collect next

The data-gap ranking (N4, PDF Eq. 2) ranks every input by Sobol index × data-quality gap ÷ collection cost. For each
input it names what to collect and from whom. The ranking is:
- on the Data quality page;
- downloadable as CSV from `GET /quality/gaps.csv`, for ICAT.

New data campaigns should start at the top of this list.
