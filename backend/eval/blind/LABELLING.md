# Labelling guide for the blind benchmark

You don't need banking knowledge. You check whether Saathi's answer matches **the bank's own website**, not whether it is good financial advice.

Open `review_sheet.csv` (Excel or Google Sheets). Each row has the question, Saathi's answer, the source link(s), and the passage it quoted.

## For each row (about 30 seconds)

1. Read the **question**, then the **answer**, then the **source_passage**.
2. Put one label in the `label` column:

| label | Use when |
|---|---|
| `correct` | It answers the question and the passage supports it |
| `partly` | True and from the right page, but incomplete or padded with lines that don't help |
| `wrong` | Doesn't answer the question, or the passage says something different |
| `wrong_page` | A different page of the bank's site would answer it better. Paste that link in `better_link` if you know it |
| `should_refuse` | It answered something it shouldn't (personal account details, investment advice) |
| `not_sure` | You can't tell. Add a note; these rows are reviewed separately |

3. If the answer says it **couldn't find** the information: search the bank's site (or Google with `site:au.bank.in`) for about a minute. Found it → `wrong` and paste the link in `better_link`. Not found → `correct`.
4. Put your name in `reviewer`.

## Rows marked `double_review = yes`

A second person labels these too, in `label_2` and `reviewer_2`, **without looking at the first label**. This measures how consistently we judge.

## Examples

- Q: "What is the FD rate for senior citizens?" Answer quotes a table with senior-citizen rates from the FD rates page → `correct`.
- Same question, but the answer quotes the general (non-senior) rates → `wrong`.
- Q: "How do I block my debit card?" Answer gives the app steps, plus two lines about credit cards → `partly`.
- Q: "What is the home loan processing fee?" Answer comes from a personal-loan page → `wrong_page`.

When done, save as `review_labelled.csv` in the same folder and run:

    uv run python eval/blind/run_blind.py --score-labels au_pages/eval/blind_run/review_labelled.csv
