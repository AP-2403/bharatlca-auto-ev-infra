# 01 Project overview, repository map and setup

Last verified: 10 Dec 2026 at commit 316e81d.

## Contents
1. What the project is
2. What the Round 1 proposal promised, and status
3. Technology
4. Repository layout
5. Setup from a fresh clone
6. Getting the raw data (DVC)
7. Everyday commands
8. Conventions

## 1 What the project is

BharatLCA-Auto is an open life-cycle assessment (LCA) database for vehicles in India. LCA adds up the greenhouse-gas
emissions of a product over its whole life: materials, manufacturing, distribution, use, maintenance and end of life.
India has no open, India-specific vehicle LCA database, so studies fall back on European or US data. This project:

- uses Indian data first (Central Electricity Authority grid data, company sustainability reports called BRSR
  (Business Responsibility and Sustainability Report, a filing required by the regulator SEBI), ministry reports),
  and international data (GREET from Argonne National Laboratory, EXIOBASE, the EU's EF 3.1 package) only where
  Indian data does not exist;
- keeps every value traceable to a document, page and quoted text, with a named approver;
- carries uncertainty through every result (Monte Carlo) and says which missing data matters most;
- runs offline in Docker and exports to openLCA, the free LCA software.

It was built for Techfest 2026-27 "Green Auto India" by team D4C (team id TM-3B66757FA4B). The Round 1 proposal (a PDF,
kept outside the repository) is the specification; the rule is to build exactly what it says.
Deadlines from it: v1.0 with DOI and the offline image by 12 Dec 2026; demo video and three rehearsals 13–15 Dec;
Grand Finale 16–18 Dec.

## 2 What the Round 1 proposal promised, and status

"N" items are the proposal's novelty claims; "CS" are case studies. Evidence for each is in
[../docs/remaining_work.md](../docs/remaining_work.md) and [../README.md](../README.md) (section Status).

| Item | What it is | Status | Where |
|---|---|---|---|
| Database + engine | Processes, flows, exchanges with provenance; matrix LCA engine; cross-check against Brightway 2.5 | Done | `db/`, `engine/`, `tests/test_bw.py` |
| N1 | State-level grid layer: emission factor per state and year, transmission losses, future scenarios, time-of-day charging | Done | `grid/` |
| N2 | Fuel pathways: E20 petrol by ethanol feedstock with a land-use-change switch, CNG with methane slip, diesel | Done | `fuels/` |
| N3 | Verified AI curation: an AI model reads BRSR tables, automatic checks, human review queue, recorded runs | Done; accuracy scored on 182 values (target 300, double-labelled: not met) | `curation/`, file 05 |
| N4 | Data-gap ranking: which missing data matters most (sensitivity × quality ÷ cost) | Done | `engine/gaprank.py`, Data quality page |
| N5 | Spend-based input-output closure of the truncated supply chain with EXIOBASE | Done (optional switch) | `engine/io_closure.py`, [../docs/n5_io_closure.md](../docs/n5_io_closure.md) |
| N6 | Supply-chain switches (for example cell origin, recycled content) | Done | Scenarios and Battery pages |
| N7 | End of life: recycling, recycled content, battery rules | Done | `engine/eol*.py`, `engine/recycled.py` |
| N8 | Confidential supplier vault: only aggregates of ≥ 5 contributors leave it | Done | `ingestion/vault.py` |
| N9 | Product carbon footprint (PCF) summary export | Done | `exports/pcf.py` |
| CS-A | Compact car, four powertrains: Maruti Dzire petrol (E20) and CNG, Tata Tigor EV, Honda City e:HEV | Done | Compare and Assess pages |
| CS-B | Battery pack per kWh: chemistry × cell origin × end of life | Done | Battery page |
| CS-C | Body materials: steel routes, aluminium, composites | Done | [../docs/cs_c_body_materials.md](../docs/cs_c_body_materials.md) |
| e-3W | Electric three-wheeler vs CNG auto | Done | [../docs/cs_e3w.md](../docs/cs_e3w.md) |
| Uncertainty | Monte Carlo, paired comparison, break-even distance, Sobol sensitivity | Done | `engine/` |
| EF 3.1 indicators | Particulate matter, acidification, water use, minerals and metals | Done | `engine/indicators.py`, [../docs/ef31_indicators.md](../docs/ef31_indicators.md) |
| Validation | Four checks of proposal §4.5 | 1, 2, 4 passed; 3 scored but below target | [../docs/validation_report.md](../docs/validation_report.md) |
| Add data | Add a dataset in five steps (template → checks → score → approval → release) | Done | `ingestion/contribute.py`, Database > Add data and Submissions, Calculator > Add data (templates) |
| Exports | openLCA 2.x JSON-LD package with EF 3.1 flow ids | Done; desktop import test left | `exports/` |
| Web app | Sign-in, then Database (Tables, Search, Query, Charts, How tables connect, Data changes, Add data, Submissions), Calculator (ten pages: Assess, Compare, Battery, Scenarios, State map, Data quality, Add data (templates), Provenance, Review queue, About), Docs and Settings | Done | `web/` |
| Offline image | One Docker image, no network needed | Built; clean-laptop test left | `scripts/offline_bundle.sh` |
| Release with DOI | GitHub release + Zenodo | Done: v1.0.2 | `CITATION.cff`, `data/release.json` |
| Documents | Methodology, validation report, data-collection framework, scalability roadmap, demo script | Done | `docs/` |

## 3 Technology

- Python 3.12: FastAPI (API), NumPy/SciPy/pandas (engine), SALib (Sobol), bw2calc (independent solver check), DuckDB
  and Parquet (grid tables), pdfplumber (reading PDFs), psycopg (PostgreSQL). Full list in `pyproject.toml`.
- PostgreSQL 16 (`docker-compose.yml`, service `db`).
- Dashboard: React + TypeScript, built with Vite, charts with ECharts (`web/`).
- AI extraction: Google Gemini through `google-genai` (optional dependency group `curation`).
- Data versioning: DVC with a Google Drive remote for `data/raw/`.

## 4 Repository layout

| Path | Holds |
|---|---|
| `api/` | FastAPI app: `main.py` builds the app; the routes are in `api/routers/` and in `auth.py`, `dbexplorer.py`, `settings.py`, `account.py`, `admin.py`; `service.py` holds the calculations behind them, `offline.py` the offline image |
| `db/` | `schema.sql`, connection helper, `seed/seed.py` (creates and fills the database) |
| `engine/` | LCA calculation: life cycle stages, uncertainty, sensitivity, logistics, end of life, N5, EF 3.1 indicators |
| `grid/` | N1: state grid factors, losses, scenarios, time-of-day profiles |
| `fuels/` | N2: petrol/E20, CNG, diesel pathways |
| `ingestion/` | `etl/` readers that turn raw documents into values; contribute pipeline; provenance check; sign-offs; vault |
| `integration/` | Conflicting sources, gap-filling and pedigree rules; geography |
| `curation/` | N3: page selection, Gemini extraction, checks, pipeline, recorded runs, gold set and labelling tool |
| `insights/` | Plain-language sentences generated from results |
| `exports/` | openLCA JSON-LD and PCF exports |
| `validation/` | Scripts that produce the validation report and the case-study documents |
| `scripts/` | Checks (sources, documents, assumptions), offline bundle, release metadata |
| `contracts/` | Frozen API contract (`api/openapi.yaml`) and JSON schemas |
| `data/` | Registers, processed tables, templates, prices, sign-offs; `raw/` (DVC, not in git) |
| `docs/` | Methodology, validation report, registers, case studies, demo script |
| `tests/` | the Python tests (`pytest -q --co` counts them) |
| `web/` | Dashboard source |
| `handover/` | This folder |

Every Python module with a one-line description is in [08_reference_tables.md](08_reference_tables.md), section 1.

## 5 Setup from a fresh clone

You need Docker Desktop and, for the dashboard in development mode, Node.js.

```bash
git clone https://github.com/AP-2403/bharatlca-auto-ev-infra.git && cd bharatlca-auto-ev-infra
docker compose up -d db                                   # PostgreSQL 16
docker compose run --rm api python -m db.seed.seed --reset --sample   # schema + data
docker compose up -d api                                  # API at http://localhost:8000/docs
cd web && npm install && npm run dev                      # dashboard at http://localhost:5173
```

- A clean clone runs without the raw documents: the engine reads `data/processed/` and `data/templates/`.
- Tests use a separate database `bharatlca_test`, created by `db/init/` on first start. If your database volume
  already existed: `docker compose exec db psql -U bharatlca -c "CREATE DATABASE bharatlca_test OWNER bharatlca;"`.
- Exact seed options are in the docstring of `db/seed/seed.py`; the quick start in `../README.md` is the reference.
- Offline image: `scripts/offline_bundle.sh` (needs network once), then
  `docker compose -f docker-compose.offline.yml up -d` and open http://localhost:8080. Every page asks for a sign-in:
  "Continue as a guest" works offline; for the Review queue make an admin (set `BHARATLCA_DEMO_ADMIN_EMAIL` and
  `BHARATLCA_DEMO_ADMIN_PASSWORD` before `up`, or `python -m api.auth create-admin`, see the README).
- Environment: the only secret is the Gemini key, needed only to run new AI extractions. Put
  `GEMINI_API_KEY=<your key>` in a file `.env` in the repository root. The file is git-ignored; never commit it.

## 6 Getting the raw data (DVC)

`data/raw/` (456 files, about 1.7 GB) is stored on Google Drive through DVC. You need it only to re-run an ETL, run
new AI extractions or label gold-set pages.

```bash
python3.13 -m venv .venv && .venv/bin/pip install "dvc[gdrive]" "pyopenssl==24.2.1" "cryptography==43.0.3"
.venv/bin/dvc remote modify --local gdrive gdrive_client_id '<ask the team lead>'
.venv/bin/dvc remote modify --local gdrive gdrive_client_secret '<ask the team lead>'
.venv/bin/dvc pull          # browser sign-in once
```

- DVC's default Google sign-in app is blocked by Google, so the team uses its own OAuth client. Its id and secret go
  in `.dvc/config.local` (git-ignored) and are given to you privately; your Google account must be added to that
  app's test-user list by the team lead.
- Use Python 3.13 for this virtualenv: Python 3.14 cannot build the dependencies, and pydrive2 needs the two pins.
- After adding or changing a raw file: `.venv/bin/dvc add data/raw && .venv/bin/dvc push`, then commit `data/raw.dvc`.

## 7 Everyday commands

| Task | Command (inside the repo) |
|---|---|
| All tests (about 10 minutes) | `docker compose run --rm -T api python -m pytest -q` |
| One test file | `docker compose run --rm -T api python -m pytest -q tests/test_engine.py` |
| Lint | `docker compose run --rm -T api ruff check .` |
| Sources / documents / assumptions checks | `python scripts/check_sources.py`, `python scripts/build_documents.py --check`, `python scripts/build_assumptions.py --check` (same Docker prefix) |
| Regenerate the validation report | `docker compose run --rm -T api python -m validation.report` |
| Provenance automatic check | `docker compose run --rm -T api python -m ingestion.provenance_check` |
| Score the AI extraction | `docker compose run --rm -T api python -m curation.gold score` |
| Build the dashboard | `cd web && npm run build` |
| Query the database | `docker compose exec -T db psql -U bharatlca -d bharatlca` |

The command `timeout` is not installed on macOS; do not use it in scripts.

## 8 Conventions

- **Assumptions:** written as `A-<family>-<nn>  text` in the module docstring; `scripts/build_assumptions.py`
  collects them into `docs/assumptions_register.md` and `.csv`. New families are added to `FAMILIES` in that script.
- **Sources:** register in `data/sources.csv` before use; file hashes in `data/documents.csv` (see 02, section 7).
- **Templates:** extracted values live in `data/templates/` as JSON with source, page, quoted span and pedigree;
  the seed loads them. Adding a dataset by hand follows the five steps of `docs/data_collection_framework.md`
  (command line entry point `bharatlca`, defined in `pyproject.toml`).
- **Contract:** `contracts/api/openapi.yaml` is frozen and tested; change it together with the API and the
  dashboard's types.
- **Generated documents:** `docs/validation_report.md`, the case-study documents and the registers are generated;
  edit the generator, not the file.
- **Commits:** only when the team lead asks; never include `.env`, `.dvc/config.local`, `dist/`, `data/raw/`.
