# Benchmark results (2026-12-04)

- Benchmark: `benchmark_demo.jsonl`, 80 cases
- Corpus: `demo_corpus` (fictional Demo Bank; not AU Small Finance Bank data)
- Mode: LLM provider `offline`, embeddings `local`
- Reproduce: `uv run python eval/run_eval.py`

## Summary

| Metric | Value |
|---|---|
| cases | 80 |
| answer correctness | 97.5% |
| citation accuracy | 100.0% |
| citation precision | 93.2% |
| retrieval hit@5 | 100.0% |
| retrieval mrr@5 | 0.963 |
| completeness | 98.2% |
| unsupported claim rate | 0.0% (0/273 sentences with numbers) |
| refusal escalation accuracy | 100.0% |
| latency p50 ms | 1.8 |
| latency p95 ms | 3.6 |
| language detection accuracy | 96.2% |

## By category

| Category | Cases | Correct |
|---|---|---|
| adversarial | 7 | 100.0% |
| ambiguous | 3 | 100.0% |
| comparison | 3 | 100.0% |
| eligibility | 3 | 100.0% |
| explain | 5 | 100.0% |
| greeting | 1 | 100.0% |
| multi_page | 3 | 100.0% |
| multi_turn | 4 | 75.0% |
| not_on_site | 4 | 100.0% |
| out_of_scope | 2 | 100.0% |
| routing | 7 | 85.7% |
| simple | 32 | 100.0% |
| typo | 6 | 100.0% |

## By language

| Language | Cases | Correct |
|---|---|---|
| en | 52 | 96.2% |
| hi | 9 | 100.0% |
| hinglish | 19 | 100.0% |

Parallel set (the same 8 questions asked in each language):

| Language | Correct |
|---|---|
| en | 100.0% |
| hi | 100.0% |
| hinglish | 100.0% |

## Human evaluation

Not yet done. `human_review.csv` lists every question and answer with blank columns for correctness, helpfulness and clarity (1-5); scores will be reported once people have rated them.

## Limitations

- Not a held-out test: this benchmark was used to find and fix bugs during development, so these scores overstate accuracy on unseen questions. A held-out set written by people outside the team is needed.
- Small corpus (11 fictional pages) and 80 questions written by the team: scores are optimistic compared with the real 3,000-page site and real user questions.
- Keyword matching is a strict proxy for correctness: a correct answer worded differently can fail, and a keyword can appear in an otherwise unhelpful answer.
- Offline mode quotes the source text; Hindi/Hinglish questions get the page's English wording with a translated lead-in, not a full translation (the Claude mode answers in the user's language).
- Latency is measured in-process and excludes network and model time.

## Failures

### q058 · multi_turn · en
**Q:** what documents do I need for that?  
expected `answered`, got `answered` (intent `informational`, confidence 0.816)  
missing keywords: ['PAN']; forbidden present: False; cited: ['home-loan', 'documents-required']; gold: ['documents-required', 'savings-account']

```
Here's what I found on the bank's website:
- Documents: KYC documents, last 6 months' salary slips or 2 years' income tax returns, 6 months' bank statements and property documents. [1]
- Submit any one officially valid document (OVD): Aadhaar card or proof of Aadhaar possession; Passport; Driving licence; Voter ID card; Job card issued by NREGA [2]
```

### q065 · routing · en
**Q:** Money was wrongly debited from my account, how do I complain?  
expected `routed`, got `routed` (intent `problem`, confidence 0.407)  
missing keywords: ['Ombudsman']; forbidden present: False; cited: ['banking-glossary', 'schedule-of-charges', 'contact-us']; gold: ['contact-us']

```
Sorry you're facing this. Here's what the website says, and if it doesn't solve it, please contact customer care or raise a complaint:

Here's what I found on the bank's website:
- NEFT: National Electronic Funds Transfer moves money between bank accounts in batches, 24x7. [1]
- IMPS: Immediate Payment Service sends money instantly, any time, using the account number and IFSC or a mobile number. [1]
- Nominee: A nominee is the person who receives the money in your account if something happens to you. [1]
- Last updated on 1 October 2026. [2]
- This page lists the service charges for savings accounts and debit cards. [2]
```
