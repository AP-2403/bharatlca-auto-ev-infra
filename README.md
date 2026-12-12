# BharatLCA-Auto

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24971624.svg)](https://doi.org/10.5281/zenodo.24971624)

An open, verifiable Life Cycle Assessment database for India's automotive sector.
Team D4C (TM-3B66757FA4B), Techfest 2026-27, Challenge 2: Green Auto India.

This repo builds exactly the solution in our Round 1 submission
(`GreenAutoIndia_D4C_TM-3B66757FA4B_ROUND1.pdf`, kept outside the repo).

## Quick start (everything runs offline in Docker)

```bash
docker compose up -d db                                     # PostgreSQL 16
docker compose run --rm api python -m db.seed.seed --reset --sample   # schema + synthetic toy data
docker compose run --rm api pytest -q                       # uses bharatlca_test, never touches dev data
docker compose up -d api                                    # http://localhost:8000/docs

cd web && npm install && npm run dev                        # dashboard on http://localhost:5173
```

The database explorer API (`/db/...`: browse, search, chart and query every table; `api/dbexplorer.py`) reads
through a separate read-only login that `--reset` creates. On a database seeded before that existed, run
`docker compose run --rm api python -m db.migrate` once (safe to repeat); until then `/db/...` answers 503.

**Sign-in and roles** (`api/auth.py`, accounts in the local database, schema `auth`). The web app opens on the
landing page; the database and calculator ask for a sign-in: email and password, Google, or "Continue as guest".
Guests and ordinary accounts read everything; only an admin can change data (sign-offs, reviews, contributions,
releases). Sign-up never makes an admin; make the first one from the command line (the password is read from stdin):

```bash
docker compose exec api python -m api.auth create-admin --email you@example.org --name "Your name"
docker compose exec api python -m api.auth set-role --email someone@example.org --role admin   # or user
```

Google sign-in stays switched off until `GOOGLE_CLIENT_ID` (a Google Cloud "Web application" OAuth client id,
with `http://localhost:5173` and `http://localhost:4173` as authorised JavaScript origins) is set in `.env`.
A deployment on another address lists its web origin in `BHARATLCA_ALLOWED_ORIGINS`.

The first `docker compose up` creates `bharatlca_test` via `db/init/`. If your `pgdata`
volume already existed, create it once:
`docker compose exec db psql -U bharatlca -c "CREATE DATABASE bharatlca_test OWNER bharatlca;"`

### Offline demo image (one laptop, no network)

```bash
scripts/offline_bundle.sh                                   # once, with network: dashboard, image, dist/ bundle
docker compose -f docker-compose.offline.yml up -d          # http://localhost:8080 (dashboard), /api/docs (API)
```

On another laptop: `docker load -i bharatlca-auto-offline.tar.gz`, then the `up` command above. The first start
seeds the CS-A catalogue and warms the results (about a minute; the app log prints "warm-up done").
The image contains no raw documents and no credentials (`.dockerignore`); results come from `data/processed`.

### Public web app (Vercel + Neon)

[docs/deploy.md](docs/deploy.md) puts the app on a public address: the web app and the API image on Vercel
(`vercel.json`, `deploy/api/Dockerfile`), the database on Neon (`python -m scripts.neon_load`), with the steps that
need your own accounts.

## Frozen contracts (Day 1)

The three workstreams meet at two contracts (PDF §6.1). Change them only when all three agree.

| Contract | File | Used by |
|---|---|---|
| Data templates | `contracts/templates/{process,bom,grid}.schema.json` (+ generated `.xlsx`) | loader, Contribute page, N3 curation |
| API | `contracts/api/openapi.yaml` | FastAPI (`api/`), dashboard types (`web/src/api/schema.d.ts`) |

After editing a contract:
- `python -m scripts.build_templates` regenerates the Excel templates
- `cd web && npm run api:types` regenerates the TypeScript types

## Layout (one folder per layer of PDF Fig. 1)

| Folder | Layer / pillar |
|---|---|
| `data/sources.csv` | Source register (tier 1/2/3, licence). CI rejects licensed databases. |
| `ingestion/` | Ingestion: templates loader, ETL connectors (`etl/`) |
| `curation/` | Ingestion, AI path: N3 verified curation |
| `integration/` | Units (pint), ISO 3166-2:IN state codes, pedigree → GSD, validation checks |
| `db/` | Data store: `schema.sql`, seeds, migrations |
| `grid/`, `fuels/` | N1 grid layer, N2 fuel pathways |
| `engine/` | Computation: matrix LCA, Eq. (1) use phase, Monte Carlo, Sobol, Eq. (2) gap ranking |
| `insights/` | Rule-template insight generator (no LLM) |
| `api/` | FastAPI |
| `web/` | React + TypeScript + ECharts + MapLibre dashboard |
| `exports/` | openLCA JSON-LD export |
| `validation/` | ICCT / GREET benchmarks |
| `docs/` | Methodology, data-collection framework, validation report, scalability roadmap |

## Status (8 Dec 2026)

**What is left to the Grand Finale: [docs/remaining_work.md](docs/remaining_work.md)** (checklist: team actions,
inputs needed, builds, release).

Documents:
- [Methodology](docs/methodology.md)
- [Validation report](docs/validation_report.md)
- [Data-collection framework](docs/data_collection_framework.md)
- [Scalability roadmap](docs/scalability_roadmap.md)
- [Assumptions register](docs/assumptions_register.md) (207 entries)
- [CAFE III cross-check](docs/cafe_cross_check.md)
- [CS-C body materials](docs/cs_c_body_materials.md)
- [e-3W vs CNG auto](docs/cs_e3w.md)
- [N5 input-output closure](docs/n5_io_closure.md)
- [EF 3.1 indicators: PM, acidification, water, minerals](docs/ef31_indicators.md)
- [Demo script](docs/demo_script.md) (8 minutes, Grand Finale)

Built:
- Database and engine, with a Brightway 2.5 cross-check.
- N1 grid layer, N2 fuel pathways, N4 data-gap ranking, N6 supply-chain switches, N7 end of life.
- Case studies A (compact car, 4 powertrains), B (battery pack), C (body materials) and the e-3W vs CNG auto.
- Logistics stage: inbound parts, distribution to the dealer (road and rail), import shipping.
- Monte Carlo and Sobol.
- Insight generator.
- Five-step Contribute flow, confidential supplier vault (N8).
- N3 verified AI curation: BRSR page selection, Gemini extraction, checks, triangulation, review queue, recorded runs.
- Provenance with document hashes, an automatic pre-sign-off check and per-source sign-off kept in data/signoffs.csv.
- N5 spend-based input-output closure of the truncated supply chain (EXIOBASE 3 India), as an option.
- EF 3.1 particulate matter, acidification, water use and minerals and metals alongside GWP100.
- Conflicting-sources and gap-filling rules.
- openLCA JSON-LD export, with EF 3.1 elementary-flow UUIDs.
- CAFE III cross-check: life-cycle results vs super-credits and carbon neutrality factors.
- Dashboard: Assess, Compare, Battery, Scenarios, State map, Data quality, Contribute, Provenance, Review queue, About.

## Data

- `data/templates/`: extracted values, each with its source, page, quoted span and pedigree (in git).
- `data/processed/`: derived grid tables and snapshots of the run-time ETL readers (in git), so a clean clone runs
  without the source documents (`ingestion/snapshot.py`).
- `data/raw/`: the source documents (388 MB). Not in git: some are citation-only and may not be redistributed.
  - Every file is listed with its SHA-256 in `data/documents.csv`, and every source with its URL in
    `data/sources.csv`.
  - Shared with the team through DVC (Google Drive remote). To get them:

    ```bash
    python3.13 -m venv .venv && .venv/bin/pip install "dvc[gdrive]" "pyopenssl==24.2.1" "cryptography==43.0.3"
    .venv/bin/dvc remote modify --local gdrive gdrive_client_id '<ask the team>'
    .venv/bin/dvc remote modify --local gdrive gdrive_client_secret '<ask the team>'
    .venv/bin/dvc pull        # browser sign-in once; your Gmail must be on the app's test-user list
    ```

    - Python 3.14 cannot build DVC's dependencies yet; pydrive2 needs pyOpenSSL ≤ 24.2.1.
    - The client ID and secret stay in `.dvc/config.local`, which git ignores.
    - After changing a document, run `dvc add data/raw && dvc push`, then commit `data/raw.dvc`.

## Disclosures

All tools are free or open-source (PDF §8). AI tools: the Google Gemini API (free tier) is used for N3 extraction (`curation/`; key in the git-ignored `.env`); Anthropic's Claude is used for coding assistance. Every change is reviewed by a second team member.
