# Handover: BharatLCA-Auto, everything done and everything left

Last verified: 10 Dec 2026 at commit 316e81d (branch `main`).

This folder is for teammates and their coding agents. Read it and you know what the project is, what was built at each
stage, which data every number comes from, what is in the database, and what is still to do, with the commands.

**To give this to a coding agent:** tell it to read `handover/README.md` first, then the numbered files in order, then
run the three checks in section "Rules" below to confirm the environment works.

## Read in this order

| File | What it answers |
|---|---|
| [01_overview_and_setup.md](01_overview_and_setup.md) | What the project is, what the Round 1 proposal promised and its status, how the repository is laid out, how to set up from a fresh clone (Docker, database, dashboard, DVC data) |
| [02_data_inventory.md](02_data_inventory.md) | Every source (107) and every raw file (456, under DVC), labelled: publisher, licence, which code reads it. Every other data file |
| [03_methods.md](03_methods.md) | How every number is calculated, module by module, with assumption ids and code locations |
| [04_database_contents.md](04_database_contents.md) | The PostgreSQL schema and full listings: processes, flows, vehicles, sources, provenance, scores |
| [05_ai_extraction_and_gold_set.md](05_ai_extraction_and_gold_set.md) | The AI extraction of company sustainability reports, the 182-value gold set, the accuracy score, how to reach 300+ values |
| [06_results_and_history.md](06_results_and_history.md) | Headline results, validation status, releases, and the history of the work stage by stage |
| [07_whats_left.md](07_whats_left.md) | Every remaining task with steps and an acceptance check |
| [08_reference_tables.md](08_reference_tables.md) | Generated tables: every Python module, API endpoints, assumption families, tests, AI runs, gold set by document, all 42 commits, documentation files |

Files 02, 04 and 08 are generated from the repository and the live database, so their tables are exact for the commit
above. The others are written by hand from the code and the documents in [`../docs/`](../docs/).

## State of the project in brief

- **What it is:** an open, verifiable life-cycle assessment (LCA) database for India's automotive sector, with a
  calculation engine, an API and a dashboard. Team D4C, Techfest 2026-27 "Green Auto India". Grand Finale 16–18 Dec 2026.
- **Built:** every item of the Round 1 proposal, including the stretch items (list in 01, section 2).
- **Database:** 49 processes, 49 flows, 130 exchanges, 353 provenance records (all signed off), 4 vehicles, 75 sources
  loaded; 107 sources and 89 documents registered; 207 numbered assumptions.
- **Quality gates at this commit:** 251 tests pass; `ruff` clean; sources, documents and assumptions checks pass.
- **Release:** v1.0.3 on GitHub with Zenodo DOI 10.5281/zenodo.25188295 (14 Dec). It includes the gold-set work,
  the website, sign-in and the second steel value.
- **AI extraction accuracy (new on 10 Dec):** on 182 human-labelled values from 21 reports, precision 80.2 %
  (95 % interval 67–94), recall 100 %, precision after the automatic checks 95.0 % (84–100).
- **Not yet met:** the proposal asks for at least 300 gold values, double-labelled. We have 182, labelled by one person.
- **Left:** offline-bundle rebuild and clean-laptop test, more gold values and a second labeller, human review of the
  AI values, openLCA desktop import test, outside review of the assumptions, rehearsals and recording, v1.0.3 release.
  Details in 07.

## Rules for whoever continues

1. Build exactly what the Round 1 proposal says. The PDF is not in the repository; ask the team lead for it.
2. Run code inside Docker: `docker compose run --rm -T api <command>` or `docker compose exec -T api <command>`.
3. Keep these green before every commit:
   `python scripts/check_sources.py`, `python scripts/build_documents.py --check`,
   `python scripts/build_assumptions.py --check`, `ruff check .`, `python -m pytest -q`.
4. Every modelling choice is a numbered assumption (`A-<family>-<n>`) in the docstring of the module that applies it;
   run `python scripts/build_assumptions.py` to refresh the register.
5. Every value needs a source that a person can open: document, page, quoted text. AI or search-engine summaries are
   not sources.
6. Never commit `.env`, `.dvc/config.local`, `dist/`, or anything under `data/raw/`. Scan staged files for keys first.
7. Do not tune the AI extractor on the gold-set documents, and do not replace human labels with AI labels.
8. Commit and push only when the team lead asks.

## Further reading in `docs/`

[methodology](../docs/methodology.md) · [validation report](../docs/validation_report.md) ·
[assumptions register](../docs/assumptions_register.md) · [remaining work checklist](../docs/remaining_work.md) ·
[data-collection framework](../docs/data_collection_framework.md) · [scalability roadmap](../docs/scalability_roadmap.md) ·
[demo script](../docs/demo_script.md) · [N5 input-output closure](../docs/n5_io_closure.md) ·
[EF 3.1 indicators](../docs/ef31_indicators.md) · [CAFE cross-check](../docs/cafe_cross_check.md) ·
[body materials case](../docs/cs_c_body_materials.md) · [three-wheeler case](../docs/cs_e3w.md)
