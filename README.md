# AU Saathi: grounded conversational search (prototype)

A prototype for the **AI Discovery Challenge: AI-Powered Conversational Search Assistant**.
It answers questions about a bank's products, fees and policies in **English, Hindi and Hinglish**, using
only the bank's approved website pages, and it **cites the source page for every answer**. When the answer
isn't on the site it says so, and it sends account or transaction requests to official secure channels.

It runs **fully offline and free by default**: no model API, no cloud resources. Claude on Amazon Bedrock
(or the Anthropic API) can be switched on for generated answers, but only when you explicitly allow paid
calls (see [Model providers](#model-providers-and-cost)).

> **About the data.** The real site (`au.bank.in`) answers scripted requests with a Cloudflare bot check,
> and this project does not try to get around it. Development therefore uses `backend/demo_corpus/`, a
> **fictional "Demo Bank"** whose products and numbers are made up. The crawler is built for the real
> sitemap and reports blocked pages as `blocked` in the admin console. To use real pages, either get the
> crawler's IP allow-listed, or save pages from a browser and run `saathi import <folder>`.

## Quick start

```bash
cd backend
uv sync
uv run saathi import demo_corpus          # build the index from the demo pages
uv run saathi ask "FD pe kitna byaj milta hai senior citizen ko?"
uv run saathi serve --port 8000           # API + widget + admin console
```

- Demo website with the widget: http://127.0.0.1:8000/
- Admin console: http://127.0.0.1:8000/admin (token: `SAATHI_ADMIN_TOKEN`, default `dev-admin-token` for local use).
  With named admins (`SAATHI_ADMIN_USERS='{"asha": "<token>", "ravi": "<token>"}'`), a widget settings change
  needs approval from a different admin, is shown first to a share of visitors (`config_canary_percent`,
  default 10%), and is then promoted to everyone or rolled back.
- API docs (OpenAPI): http://127.0.0.1:8000/docs
- Tests: `uv run pytest`, benchmark: `uv run python eval/run_eval.py`

## How it works

```
OFFLINE (nightly + on demand)
sitemap.xml ─► policy filter ─► polite fetch ─► extract ─► dedup ─► chunk ─► embed ─► new index version
  (allow-list,     (robots.txt,     (drop nav,     (canonical,  (by heading,  (cached     │ smoke test,
   exclusions)      conditional GET, tables as      content      tables whole) by hash)    │ fact + conflict scan
                    redirects,       self-describing hash)                                  ▼
                    bot-check = blocked) rows)                                        go live / keep old

ONLINE (per question)
widget ─► API (key, origin, rate limit) ─► mask PII ─► injection check ─► intent ─► follow-up rewrite
       ─► hybrid search (BM25 + vectors, RRF) ─► confidence ─► compose (extractive or Claude)
       ─► verify numbers/claims against cited pages ─► routing / conflict / safety notes ─► stream + citations
```

| Brief task | Where |
|---|---|
| 1. Content collection, indexing, refresh | `ingest/sitemap.py`, `ingest/fetcher.py`, `ingest/extract.py`, `ingest/chunker.py`, `ingest/pipeline.py` (dedup, removals, smoke-tested builds), `ingest/facts.py` (conflicts), nightly scheduler in `api.py`, admin console `static/admin.html` |
| 2. Grounded answer engine | `index/store.py` (hybrid search, versioning, rollback), `answer/engine.py` (confidence, not-found path, follow-ups, citations), `answer/router.py` (intents and routing), `safety/output.py` (number verifier) |
| 3. Multilingual and voice | `lang.py` (EN/HI/Hinglish detection, glossary, typo correction), widget voice input (Web Speech API) and read-aloud |
| 4. Security, privacy, responsible AI | `safety/pii.py`, `safety/injection.py`, `safety/output.py`, `safety/ratelimit.py`; see below |
| 5. Interface and integration | `static/widget.js` (`<saathi-chat>` web component; 11 KB gzipped, 0 axe-core WCAG 2.2 AA violations, see `eval/results/widget_quality.md`), `widget/` (npm wrapper and minified build), versioned API in `api.py` |
| 6. Production and operations | `Dockerfile`, multi-worker serving, health check, CI, load test; AWS design below |

All paths are under `backend/src/saathi/` unless shown otherwise.

### Curated answers

For the most common questions (fees, rates, how to block a card), the team can write approved wording in the admin console under **Curated answers**:

- **Writing one:** a question, other wordings, an English answer (Hindi and Hinglish optional) and the bank pages it comes from.
- **Approval:** with two or more admins, a different admin must approve it. Approval is refused unless each sentence's numbers appear *together with its topic* in one passage of the source pages. A figure found elsewhere in a long PDF doesn't count.
- **Matching:** approved answers are served before search for any wording with the same key words, and marked "Approved answer" in the widget. A different product or number is a different question.
- **When a page changes:** if a source page changes after approval, the answer pauses (status "Paused: a source page changed") until someone approves it again, so an old figure is never repeated.

## Results

From `backend/eval/results/report.md` (179 questions, offline mode, 17-page demo corpus):

| Metric | Value |
|---|---|
| Answer correctness | 100% (179/179) |
| Citation accuracy / precision | 100% / 95.9% |
| Retrieval hit@5 / MRR | 100% / 0.909 |
| Completeness | 100% |
| Unsupported-claim (hallucination) rate | 0.0% (0 of 587 sentences with numbers; calculator results excluded) |
| Refusal and escalation accuracy | 100% |
| Latency p50 / p95 (in-process) | ~2 ms / ~4 ms |
| By language: English / Hindi / Hinglish | 100% / 100% / 100% (16 questions asked in all three) |

**Read these with care.** The benchmark was used to find and fix bugs during development: the 99 newest
questions first scored 89%, and the fixes that brought them to 100% were made while looking at the failures.
It is not a held-out test, and the corpus is 17 fictional pages. Human evaluation has not been done yet:
`eval/results/human_review.csv` is a blank rating sheet. Load test (`eval/results/load_test.md`): no
errors at 200 concurrent users on one laptop.

## Security and responsible AI

Six layers, each assuming the one before it can fail:

1. **Edge/API:** publishable key, origin allow-list, per-client token-bucket rate limit, input length cap, request timeout.
2. **Input screening:** OTPs, PINs, CVVs, passwords, Luhn-valid card numbers, Aadhaar, PAN, account numbers, phones and emails are masked before anything is logged or sent to a model; sharing a secret triggers a warning and routes to secure channels.
3. **Injection / jailbreak detection:** English, Hindi and Hinglish patterns, fake role tags and base64-hidden instructions (Bedrock Guardrails is added in paid mode).
4. **Prompt isolation:** retrieved page text is passed as data inside `<source>` tags; the model is told never to follow it.
5. **Output checks:** every number in an answer must appear in the page it cites, or that sentence is dropped; claims of having performed an action are removed; PII is re-scanned.
6. **Audit:** chat logs store only a hashed session id, language, intent, outcome, confidence and latency, never the message text.
   Follow-up questions need short-term memory: the last 6 questions of a conversation (after masking) are kept
   under a hashed session id for 30 minutes (`session_ttl_s`) and then deleted. For the content-gap report,
   questions the site could not answer are kept only as masked keywords (no message text, no numbers) for
   30 days (`gap_retention_days`).

**Operations:** the admin console shows answers per hour, p95 latency, the share of questions without a
reliable answer, server errors, rate-limit refusals and 👎 share (24 hours or 7 days, by language), and a
content-gap report grouped by the subject the website lacks. `/metrics` serves the same figures in
Prometheus format (admin token as bearer token).

The assistant gives general information, not personal financial advice (advice questions get a notice
and a pointer to an advisor), and it never performs or claims to perform transactions.

**Known limitations**
- No filter is jailbreak-proof. The injection rules are heuristics, and new phrasings will get through.
- Regex PII detection can miss unusual formats.
- Language detection is weaker on very short messages.
- Offline mode quotes English page text, with a Hindi or Hinglish lead-in for those questions. It does not translate; Claude mode answers fully in the user's language.
- Answers are only as fresh as the last successful crawl.
- Conflict detection covers numeric facts (rates and fees) that follow recognisable patterns.

## Model providers and cost

Set in `backend/.env` (see `.env.example`):

| Setting | Default | Paid option |
|---|---|---|
| `SAATHI_LLM_PROVIDER` | `offline` (extractive answers); free: `groq`, `gemini`, `openrouter`, `ollama` | `bedrock` (Claude Sonnet answers, Haiku query rewriting) or `anthropic` |
| `SAATHI_EMBED_PROVIDER` | `local` (hashed character n-grams) | `bedrock` (Titan Text Embeddings v2) |
| `SAATHI_ALLOW_PAID_CALLS` | `false` | must be `true` before any paid provider will start |

### Local multilingual model (free)

`uv sync --extra semantic` installs fastembed and, on first use, downloads
`paraphrase-multilingual-MiniLM-L12-v2` (~240 MB) to `~/.cache/saathi-models`. It runs on this machine.

- `SAATHI_SEMANTIC_CACHE=true`: a first question with the same meaning as a cached one (vector similarity at least 0.92)
  reuses its answer, but only when language, question type, products, numbers and negation all match. Measured on
  real-model pairs: Hinglish and English paraphrases match; FD vs RD (0.89) and debit vs credit card (0.81) do not.
- `SAATHI_EMBED_PROVIDER=fastembed`: meaning-based search vectors. On the AU pages it found the right page more often
  for new wording (26/28 vs 25/28) but quoted the figure less often (23/28 vs 25/28), and the demo benchmark fell to
  95.5%, so the default stays the hashed n-gram vectors.
- `SAATHI_RERANK=true`: re-orders the top 20 passages with a multilingual cross-encoder
  (`BAAI/bge-reranker-v2-m3-int8`, ~570 MB). Tested 2026-12-12 against the default: the figure appeared in more AU answers
  (18/18 vs 17/18; new wording 10/10 vs 8/10), but the right page was found less often (16/18 vs 18/18), cross-language
  consistency fell (68% vs 84%), typo consistency fell (50% vs 70%), and an answer took ~12 s on a laptop CPU instead of
  ~13 ms. Off by default; worth re-testing on a GPU server, ideally after fine-tuning on bank question pairs.

### Free models for development

Groq, Google Gemini, OpenRouter and a local Ollama all go through one OpenAI-compatible
connector (`saathi/llm.py`), so switching is a config change:

```bash
# backend/.env (gitignored; each teammate uses their own free key)
SAATHI_LLM_PROVIDER=groq
SAATHI_LLM_API_KEY=gsk_...
```

```bash
uv run saathi llm-check        # one test request: confirms the key and model work
uv run saathi ask "FD pe kitna byaj milta hai?"
```

| Provider | Default model | Free key | Notes |
|---|---|---|---|
| `groq` | `openai/gpt-oss-120b` | console.groq.com/keys | fast; about 1,000 requests a day per model |
| `gemini` | `gemini-flash-latest` | aistudio.google.com/apikey | good Hindi; on the free tier Google may use prompts to improve its products |
| `openrouter` | `openai/gpt-oss-120b:free` | openrouter.ai/settings/keys | only `:free` models start without `SAATHI_ALLOW_PAID_CALLS` |
| `ollama` | `qwen2.5:7b` | none (runs locally) | about 5 GB download |

Free model names and limits change often; set `SAATHI_LLM_MODEL` when one is retired.

- The model only rewrites what the retrieved pages say. The same checks run on its output:
  numbers must appear in the cited pages, citations are renumbered, transaction claims are removed.
- If the model fails (rate limit, outage, wrong key), the answer falls back to the offline
  extractive answer instead of an error.
- Send only public website text and test questions to free tiers, never real customer data.
- Tests, CI and the load test always run offline: they never use your quota.

Note: the first call to a third-party model on Bedrock automatically creates an AWS Marketplace
subscription on that account.

## Production design (AWS)

Not deployed. This is the intended shape, and the code is structured for it:
- CloudFront + WAF → API Gateway → ECS Fargate across 3 AZs, autoscaled behind an ALB.
- OpenSearch Serverless for the hybrid index, S3 for raw snapshots, DynamoDB for sessions and config versions, ElastiCache as the semantic answer cache.
- Crawling via Step Functions, Lambda and SQS on an EventBridge nightly schedule.
- CloudWatch dashboards and alarms, X-Ray tracing.
- Separate dev, test and prod accounts; Secrets Manager + KMS; data in ap-south-1.

The prototype's SQLite store (index, config, and the conversation memory shared by all server processes) is a
single-node stand-in for those services.

## Project layout

```
backend/
  src/saathi/        application code (api, answer engine, ingestion, index, safety, static widget/admin)
  demo_corpus/       fictional Demo Bank pages (generated by scripts/make_demo_corpus.py)
  eval/              benchmark, scoring script, load test, results
  tests/             unit and API tests (pytest)
widget/              npm wrapper for the <saathi-chat> web component
```

### Using the real bank pages

The organisers allowed fetching pages that Cloudflare blocks, manually or with scripts. Save pages
(browser "Save page as", PDFs, or batch `.jsonl` files of `{"path", "title", "html"}` from a browser
session) into `backend/au_pages/`, which is kept out of git, then build a separate index:

```bash
cd backend
SAATHI_DATA_DIR=data-au uv run saathi import au_pages
SAATHI_DATA_DIR=data-au uv run saathi serve --port 8011
```

### Review queue and "talk to a person"

- **👎 review queue:** when a customer marks an answer 👎, the admin console lists it under "Answers customers disliked" with the question (personal details masked), the answer and its sources. "Write curated answer" copies the question and sources into the curated-answer form; proposing it marks the item fixed. Answers stay reviewable for an hour (`SAATHI_REVIEW_WINDOW_S`); review items are deleted after 30 days (`SAATHI_REVIEW_RETENTION_DAYS`).
- **Talk to a person:** a button under the chat, or asking for a person ("talk to a person", "customer care number", "kisi insaan se baat karni hai"), gets the bank's own contact lines quoted from its contact and complaint pages, with a reminder never to share an OTP or PIN. Nothing is collected in the chat.
- **Bank words:** customer wording also searches the terms banks print ("cash withdrawal on a credit card" → "cash advance", "late fee" → "late payment charges", "break my FD" → "premature withdrawal").

### Cleaner PDF text (optional)

AU's fee schedules and terms are PDFs with tables and two-column pages, which plain text extraction garbles. `backend/scripts/convert_pdfs_with_docling.py` converts them once, offline, with [Docling](https://github.com/docling-project/docling) (IBM, MIT licence). It needs PyTorch, so it runs in its own environment; the server never loads it. `saathi import` uses the converted text when it's there and falls back to the plain reader otherwise.

### Run with Docker

```bash
echo "SAATHI_ADMIN_TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')" >> backend/.env
docker compose up --build        # http://localhost:8000 (demo page), /admin (admin console)
```

- On first start the container indexes the bundled demo site; data is kept in the `saathi-data` volume, so restarts do not re-import.
- It refuses to start on a public address with the default admin token, runs as a non-root user and has a health check on `/healthz`.
- `PORT`, `HOST` and `SAATHI_WORKERS` (default 2) can be set by the host. The image is about 480 MB (two-stage build; Python, numpy and the model SDKs make up most of it).
