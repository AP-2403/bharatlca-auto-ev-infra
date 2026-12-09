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

## Current sheet (9 Dec 2026)

`gold.csv` holds 324 blank rows from the 20 FY 2025-26 reports with a Gemini run (paths in `curation/batch.csv`;
`page` is the PDF page). Left out: Maruti Suzuki and Tata Motors, whose tables were used to build the rule parser
and the tests (not held out), and Endurance, whose annual report has no BRSR. Some rows are on a continuation page
of the same table and stay empty. Label one document completely before adjudicating it: a document enters the
score once any of its rows has a `value`.

Labellers can work in separate copies of the sheet (A fills only `value_a`, B only `value_b`) and paste the
columns back before adjudication.
