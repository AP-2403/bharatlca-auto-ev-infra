# BharatLCA-Auto

An open, verifiable Life Cycle Assessment database for India's automotive sector.
Team D4C (TM-3B66757FA4B), Techfest 2026-27, Challenge 2: Green Auto India.

This repo builds exactly the solution in our Round 1 submission
(`../GreenAutoIndia_D4C_TM-3B66757FA4B_ROUND1.pdf`). The build plan, the checklist of
commitments (C1–C49) and the day-by-day schedule are in `../IMPLEMENTATION_PLAN.md`.

## Quick start (everything runs offline in Docker)

```bash
docker compose up -d db                                     # PostgreSQL 16
docker compose run --rm api python -m db.seed.seed --reset --sample   # schema + synthetic toy data
docker compose run --rm api pytest -q                       # uses bharatlca_test, never touches dev data
docker compose up -d api                                    # http://localhost:8000/docs

cd web && npm install && npm run dev                        # dashboard on http://localhost:5173
```

The first `docker compose up` creates `bharatlca_test` via `db/init/`. If your `pgdata`
volume already existed, create it once:
`docker compose exec db psql -U bharatlca -c "CREATE DATABASE bharatlca_test OWNER bharatlca;"`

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

## Status: Day 1 (5 Dec) checkpoint met

"Sample data loads end to end through the schema."

- [x] Schema (`db/schema.sql`): flows, processes, exchanges with state/year/tech route; provenance and pedigree on every exchange; BOM with origin and battery ID; submissions, review queue, audit log, releases
- [x] Templates frozen (JSON Schema + Excel), API contract frozen (OpenAPI 3.1, types generated)
- [x] Integration: unit normalisation, state-code normalisation, pedigree → lognormal GSD, schema/reference/unit/range checks (incl. aluminium 12.5–16 kWh/kg from PDF Fig. 2)
- [x] Loader: template → checks → Postgres in one transaction (rolls back on any failed check)
- [x] Engine: s = A⁻¹f, h = CBs, process hotspots, Monte Carlo with common random numbers; matches hand calculation
- [x] Eq. (1) BEV use phase, ICE/CNG/HEV use phase, break-even km, Eq. (2) gap ranking, all with hand-calculated tests
- [x] API: health, states, provenance trace, quality summary live; other contract routes return 501
- [x] Dashboard shell with the six views, typed client, live status bar
- [x] CI workflow (ruff, source-licence check, pytest with Postgres)
- [x] 23 tests passing

**Only synthetic toy data is loaded so far.** It is tagged `is_synthetic` and comes from source `synthetic-day1`.

### Open items carried from Day 1

- WS-1: verify `integration/pedigree.py` factors against Ciroth et al. 2016, and the ISO codes in `integration/geo.py` against ISO OBP; record both in the assumptions register
- WS-1: extend `data/sources.csv` to 50+ rows and download tier-1 files into `data/raw/` with SHA-256
- WS-2: `dvc init` and set up a remote (needs `pip install dvc`); add `engine/bw.py` (Brightway 2.5 datapackages) and a test that it matches `engine/lca.py`
- WS-2: mass/energy/carbon balance check in `integration/validate.py`
- WS-3: push to GitHub so Actions CI runs; mock 501 routes in the dashboard until they land

## Disclosures

All tools are free or open-source (PDF §8). AI tools: the Google Gemini API (free tier) is planned for N3 extraction; Anthropic's Claude is used for coding assistance. Every change is reviewed by a second team member.
