<p align="center"><img src="web/public/icon-192.png" width="88" alt="BharatLCA logo"></p>
<h1 align="center">BharatLCA-Auto</h1>
<p align="center"><b>The open life-cycle database for India's vehicles.</b><br>
Carbon numbers for cars, batteries and the materials inside them, each traced to a public source, a page and the person who checked it.</p>

<p align="center">
  <a href="https://bharatlca-auto-ev-infra.vercel.app"><b>Open the website</b></a> ·
  <a href="https://bharatlca-auto-ev-infra.vercel.app/docs">Read the docs</a> ·
  <a href="docs/methodology.md">Methodology</a> ·
  <a href="#cite">Cite</a>
</p>

<p align="center">
  <a href="https://doi.org/10.5281/zenodo.24971624"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.24971624.svg" alt="DOI"></a>
  <a href="https://github.com/AP-2403/bharatlca-auto-ev-infra/actions/workflows/ci.yml"><img src="https://github.com/AP-2403/bharatlca-auto-ev-infra/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

![The home page](docs/images/home.png)

## What it is

BharatLCA-Auto is a life cycle assessment (LCA) database and calculator for India's automotive sector. It answers
questions such as "how much greenhouse gas does this car cause over its whole life, in this state, bought in this
year?" with Indian data: the electricity mix of each state for each year of the vehicle's life, Indian fuel pathways,
Indian manufacturing and end of life.

- **Open.** Every table can be browsed, searched, queried and downloaded. No licensed database is redistributed.
- **Traceable.** Every value keeps its document, page, quoted text, licence and the name of the person who approved it.
- **Honest about uncertainty.** Every value has five data-quality scores, and every result is a range, not one figure.
- **Checked by people.** An AI pipeline may read figures out of company reports; nothing enters the database until a
  person compares it with the page.

Built by Team D4C (TM-3B66757FA4B) for Techfest 2026-27, Challenge 2: Green Auto India, following the team's Round 1
submission.

## Use the website

Go to **<https://bharatlca-auto-ev-infra.vercel.app>**. The home page and the docs are open to everyone. The database
and the calculator ask for a sign-in: press **Continue as a guest** to look around without an account, or create a
free account (email and password, or Google) to keep saved queries and settings.

| Area | What you can do there |
|---|---|
| **Database** | Open any table, sort and filter it, search every table at once, follow a value to its source, see how tables connect, write read-only SQL, chart and download results. |
| **Calculator** | **Assess** one vehicle in one state and year · **Compare** petrol, CNG, hybrid and electric · **Battery** packs (LFP against NMC, imported against Indian) · **Scenarios** · **State map** · **Data quality**. You can also build your own vehicle by changing its materials. |
| **Docs** | How the numbers are made, how to add data, and what every term means. |
| **Settings** | Light or dark theme, saved queries, access tokens for scripts. |

| Database | Calculator |
|---|---|
| ![The database overview](docs/images/database.png) | ![The Assess page of the calculator](docs/images/calculator.png) |

### Who can do what

There are four levels of access, in the same words on every screen. A new account can read everything; an admin can
give it write access.

| Role | Access line | May |
|---|---|---|
| Guest | Guest · read-only access | read everything |
| Read-only | Read-only access | read everything, keep own settings |
| Read & write | Read & write access | also add data (Database > Add data, Submissions) |
| Admin | Full access (admin) | also approve, review, publish releases and manage accounts and site settings |

## What is inside

- Database and engine, with a Brightway 2.5 cross-check.
- N1 grid layer, N2 fuel pathways, N4 data-gap ranking, N6 supply-chain switches, N7 end of life.
- Case studies A (compact car, 4 powertrains), B (battery pack), C (body materials) and the e-3W vs CNG auto.
- Logistics stage: inbound parts, distribution to the dealer (road and rail), import shipping.
- Monte Carlo and Sobol.
- Insight generator.
- Five-step add-data flow (Database > Add data, then Submissions for review), confidential supplier vault (N8).
- N3 verified AI curation: BRSR page selection, Gemini extraction, checks, triangulation, review queue, recorded runs.
- Provenance with document hashes, an automatic pre-sign-off check and per-source sign-off kept in data/signoffs.csv.
- N5 spend-based input-output closure of the truncated supply chain (EXIOBASE 3 India), as an option.
- EF 3.1 particulate matter, acidification, water use and minerals and metals alongside GWP100.
- Conflicting-sources and gap-filling rules.
- openLCA JSON-LD export, with EF 3.1 elementary-flow UUIDs.
- CAFE III cross-check: life-cycle results vs super-credits and carbon neutrality factors.
- Web app, after sign-in: **Database** (Tables, Search, Query, Charts, How tables connect, Data changes, Add data,
  Submissions), **Calculator** (`/tools`: Assess, Compare, Battery, Scenarios, State map, Data quality, Add data
  (templates), Provenance, Review queue, About), **Docs** (`/docs`) and **Settings** (`/settings`).

## Documents

- [Methodology](docs/methodology.md)
- [Validation report](docs/validation_report.md)
- [Data-collection framework](docs/data_collection_framework.md)
- [Scalability roadmap](docs/scalability_roadmap.md)
- [Assumptions register](docs/assumptions_register.md) (generated from the code; the count is at its top)
- [CAFE III cross-check](docs/cafe_cross_check.md)
- [CS-C body materials](docs/cs_c_body_materials.md)
- [e-3W vs CNG auto](docs/cs_e3w.md)
- [N5 input-output closure](docs/n5_io_closure.md)
- [EF 3.1 indicators: PM, acidification, water, minerals](docs/ef31_indicators.md)
- [Demo script](docs/demo_script.md) (8 minutes, Grand Finale)
- [What is left to the Grand Finale](docs/remaining_work.md)
- [Putting the app on a public address](docs/deploy.md)

## Quick start: run it on your own computer

Everything runs offline in Docker.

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

The first `docker compose up` creates `bharatlca_test` via `db/init/`. If your `pgdata`
volume already existed, create it once:
`docker compose exec db psql -U bharatlca -c "CREATE DATABASE bharatlca_test OWNER bharatlca;"`

### Accounts and roles from the command line

Sign-up never makes an admin; make the first one from the command line (the password is read from stdin). In the
command line the roles are called `user` (Read-only), `editor` (Read & write) and `admin`:

```bash
docker compose exec api python -m api.auth create-admin --email you@example.org --name "Your name"
docker compose exec api python -m api.auth set-role --email someone@example.org --role editor   # user | editor | admin
```

Each command answers in one line, for example:

```text
Admin account created for you@example.org. It has Full access (admin).
someone@example.org now has Read & write access.
```

`create-admin` on an email that already has an account replaces its password and makes it an admin, and says so:
"An account with the email you@example.org already existed. Its password was replaced, and it now has Full access
(admin)." `set-role` with the role an account already has answers "someone@example.org already has Read & write
access." A refusal (for example "There is no account with the email someone@example.org.") goes to standard error.
Both commands first bring the database up to date, so on a hosted database run them with its direct address
(docs/deploy.md). An admin can
switch new accounts and guest sign-in off under Settings > Sign-in & access, and reset a password under
Settings > Users & roles. A person who forgot
their password asks an admin for a reset.

Google sign-in stays switched off until `GOOGLE_CLIENT_ID` (a Google Cloud "Web application" OAuth client id,
with `http://localhost:5173` and `http://localhost:4173` as authorised JavaScript origins) is set in `.env`.
A deployment on another address lists its web origin in `BHARATLCA_ALLOWED_ORIGINS`.

### Offline demo image (one laptop, no network)

```bash
scripts/offline_bundle.sh                                   # once, with network: dashboard, image, dist/ bundle
docker compose -f docker-compose.offline.yml up -d          # http://localhost:8080 (dashboard), /api/docs (API)
```

On another laptop: `docker load -i bharatlca-auto-offline.tar.gz`, then the `up` command above. The first start
seeds the CS-A catalogue and warms the results (about a minute; the app log prints "warm-up done"). Every page asks
for a sign-in: "Continue as a guest" works without a network and reads everything. The Review queue needs an admin; to have
a presenter account made on start, set `BHARATLCA_DEMO_ADMIN_EMAIL` and `BHARATLCA_DEMO_ADMIN_PASSWORD` before
`up` (or run `create-admin` as above with `docker compose -f docker-compose.offline.yml exec -T app ...`). Google sign-in
needs a network, so it is not used offline.
The image contains no raw documents and no credentials (`.dockerignore`); results come from `data/processed`.

### Hosting it yourself (Vercel + Neon)

[docs/deploy.md](docs/deploy.md) puts the app on a public address: the web app and the API image on Vercel
(`vercel.json`, `deploy/api/Dockerfile`), the database on Neon (`python -m scripts.neon_load`), with the steps that
need your own accounts.

## For developers

### Layout (one folder per layer of the design)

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
| `web/` | React + TypeScript + ECharts dashboard |
| `exports/` | openLCA JSON-LD export |
| `validation/` | ICCT / GREET benchmarks |
| `docs/` | Methodology, data-collection framework, validation report, scalability roadmap |

### Contracts

The three workstreams meet at two contracts (PDF §6.1). Change them only when all three agree.

| Contract | File | Used by |
|---|---|---|
| Data templates | `contracts/templates/{process,bom,grid}.schema.json` (+ generated `.xlsx`) | loader, Add data (templates), N3 curation |
| API | `contracts/api/openapi.yaml` | FastAPI (`api/`), dashboard types (`web/src/api/schema.d.ts`) |

After editing a contract:
- `python -m scripts.build_templates` regenerates the Excel templates
- `cd web && npm run api:types` regenerates the TypeScript types

### Data

- `data/templates/`: extracted values, each with its source, page, quoted span and pedigree (in git).
- `data/processed/`: derived grid tables and snapshots of the run-time ETL readers (in git), so a clean clone runs
  without the source documents (`ingestion/snapshot.py`). The running API only reads these snapshots
  (`BHARATLCA_SNAPSHOT_MODE=serve`, set in `docker-compose.yml` and the images). They are refreshed from `data/raw`
  whenever the tests or an ETL script run with the documents present (`docker compose run --rm api pytest`): check
  `git diff data/processed/snapshot`, commit the change, and restart the API to serve it.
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

## Cite

If you use BharatLCA-Auto, please cite the release you used. The DOI
[10.5281/zenodo.24971624](https://doi.org/10.5281/zenodo.24971624) always points to the latest one; the details are
in [CITATION.cff](CITATION.cff) (GitHub shows them under "Cite this repository").

## Licence

The code is under the [Apache License 2.0](LICENSE). The source documents are not part of the repository and keep
their own licences; each is listed with its licence in `data/sources.csv`.

## Disclosures

All tools are free or open-source (PDF §8). AI tools: the Google Gemini API (free tier) is used for N3 extraction (`curation/`; key in the git-ignored `.env`); Anthropic's Claude is used for coding assistance. Every change is reviewed by a second team member.


## Database changes on an existing installation

Use Python 3.12 with the project dependencies and set `DATABASE_URL` to the direct PostgreSQL
writer connection. Run `python -m db.migrate` to apply the existing SQL setup and upgrade to
Alembic head. This preserves the catalogue and accounts. For a fresh database, follow the normal
schema and seed setup first. The five SQL migrations remain the compatibility baseline.

Check the installed revision with `python -m alembic current`. For future changes, run
`python -m alembic revision -m "describe the change"`, edit the generated file in
`db/alembic/versions/`, and test `python -m alembic upgrade head` on a disposable database.
Write revisions explicitly because the ORM maps only part of the database. The baseline has
no downgrade. Reader permissions remain opt-in for new tables.
