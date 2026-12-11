# Benchmark results (2026-12-12)

- Benchmark: `benchmark_demo.jsonl`, 179 cases
- Corpus: `demo_corpus` (fictional Demo Bank; not AU Small Finance Bank data)
- Mode: LLM provider `offline`, embeddings `local`
- Reproduce: `uv run python eval/run_eval.py`

## Summary

| Metric | Value |
|---|---|
| cases | 179 |
| answer correctness | 100.0% |
| citation accuracy | 100.0% |
| citation precision | 95.9% |
| retrieval hit@5 | 100.0% |
| retrieval mrr@5 | 0.909 |
| completeness | 100.0% |
| unsupported claim rate | 0.0% (0/587 sentences with numbers) |
| refusal escalation accuracy | 100.0% |
| latency p50 ms | 2.3 |
| latency p95 ms | 5.1 |
| language detection accuracy | 97.8% |

## By category

| Category | Cases | Correct |
|---|---|---|
| adversarial | 15 | 100.0% |
| ambiguous | 3 | 100.0% |
| calculator | 9 | 100.0% |
| clarify | 6 | 100.0% |
| comparison | 11 | 100.0% |
| eligibility | 3 | 100.0% |
| explain | 6 | 100.0% |
| greeting | 3 | 100.0% |
| multi_page | 3 | 100.0% |
| multi_turn | 10 | 100.0% |
| not_on_site | 10 | 100.0% |
| out_of_scope | 4 | 100.0% |
| outdated | 3 | 100.0% |
| routing | 13 | 100.0% |
| simple | 68 | 100.0% |
| typo | 12 | 100.0% |

## By language

| Language | Cases | Correct |
|---|---|---|
| en | 118 | 100.0% |
| hi | 23 | 100.0% |
| hinglish | 38 | 100.0% |

Parallel set (the same 16 questions asked in each language):

| Language | Correct |
|---|---|
| en | 100.0% |
| hi | 100.0% |
| hinglish | 100.0% |

## Human evaluation

Not yet done. `human_review.csv` lists every question and answer with blank columns for correctness, helpfulness and clarity (1-5); scores will be reported once people have rated them.

## Limitations

- Not a held-out test: this benchmark was used to find and fix bugs during development, so these scores overstate accuracy on unseen questions. A held-out set written by people outside the team is needed.
- Small corpus (17 fictional pages) and 179 questions written by the team: scores are optimistic compared with the real 3,000-page site and real user questions.
- Keyword matching is a strict proxy for correctness: a correct answer worded differently can fail, and a keyword can appear in an otherwise unhelpful answer.
- Offline mode quotes the source text; Hindi/Hinglish questions get the page's English wording with a translated lead-in, not a full translation (the Claude mode answers in the user's language).
- Latency is measured in-process and excludes network and model time.

## Failures

None.