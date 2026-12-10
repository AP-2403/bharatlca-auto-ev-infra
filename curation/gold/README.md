# N3 gold set

The held-out gold set for the AI-extraction accuracy figures (PDF §4.3 item 3): at least 300 values from at least
20 documents, each labelled by two people independently.

1. Run the pipeline on a document (`python -m curation.pipeline run ...`). That records which tables were selected.
2. `python -m curation.gold template curation/runs/<run>.json` appends one blank row per target value
   (quantity × year column) of those tables to `gold.csv`.
3. Labeller A fills `value_a` and labeller B fills `value_b`, each from the PDF page, **without looking at the run
   or at each other's column**. Fill `unit` as printed. Leave a value empty if it is not in the table.
4. Where they differ, both look at the page together and write the agreed number in `value`; where they agree,
   copy it. Use `note` for anything odd (restated figures, footnotes).
5. `python -m curation.gold score` prints precision, recall and abstention before review with 95% intervals.
   `python -m validation.report` writes them into the validation report, section 3.

Documents in the gold set must not be used to tune the prompt or the rules (held out).

## Labelling page (one labeller)

`python -m curation.label_tool build` renders the 62 gold pages into `curation/gold/label/` (git-ignored) and writes
`curation/gold/label/index.html`. Open it in Chrome or Safari: each report page sits beside its blank fields; clicking
a number on the page copies its printed text into the active field, ⚠ marks a typed value that is not on the page.
The page never shows a pipeline run. Progress stays in the browser; **Export CSV** downloads `gold_labels.csv`, and
`python -m curation.label_tool apply <path>/gold_labels.csv` writes `value_a`, `unit`, `note` and (no second
labeller) `value` into `gold.csv`, for documents whose pages are all marked done. The validation report then states
that the set is single-labelled.

## Current sheet (10 Dec 2026)

`gold.csv` holds 350 blank rows on 62 pages of 21 FY 2025-26 reports with a Gemini run (paths in `curation/batch.csv`;
`page` is the PDF page). Left out: Maruti Suzuki and Tata Motors, whose tables were used to build the rule parser
and the tests (not held out). Some rows are on a continuation page of the same table and stay empty.
