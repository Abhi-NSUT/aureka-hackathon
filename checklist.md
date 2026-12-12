# AI Discovery Challenge: requirement checklist

Status of the prototype on branch `feat/prototype` (as of 2026-12-12) against the problem statement. Idea phase is done; this tracks the prototype phase.

Legend: `[x]` done · `[~]` partly done (see note) · `[ ]` not done

> **Main blocker:** `au.bank.in` blocks automated requests with a Cloudflare bot check, so nothing has
> been indexed from the real website yet. Everything below was built and tested on a fictional
> 17-page "Demo Bank" corpus. The hackathon AWS sandbox has not been provided yet either.

---

## Task 1: Content collection, indexing and refresh (Must have)

- [~] Use the AU Bank sitemap to discover, crawl and index all authorised public URLs. *Crawler reads sitemap indexes and respects robots.txt and an allow-list, but the real site blocks it. Workaround: `saathi import <folder>` for hand-saved pages.*
- [x] Handle redirects (target recorded as an alias, counted once)
- [x] Handle duplicate pages (canonical URL + content hash)
- [x] Handle exclusions (allow-listed hosts + exclusion patterns such as `/login`)
- [x] Handle content updates (ETag / Last-Modified conditional requests, content-hash change detection, removed pages dropped)
- [x] Re-crawl at least once every 24 hours (built-in nightly scheduler at 02:00 IST)
- [x] Detect conflicting content (same fact with different values on different pages goes to a conflict queue, and the answer warns)
- [x] Detect stale or outdated content. *Pages not changed for `stale_after_days` are counted, and each page's own dates are checked at every index build: expired offers ("valid till 31 March 2024"), old "last updated / as on / w.e.f." dates and past financial years, in English and Hindi. Listed in the admin console with a review button; answers that quote an expired statement name it and warn.*
- [x] Admin backend: trigger an on-demand refresh (full or specific URLs)
- [x] Admin backend: crawl status, failures per URL, last successful update
- [x] Content-gap report: questions the website can't answer, grouped by the missing subject ("education", "locker"), across languages; masked keywords only, kept 30 days; "mark handled"
- [x] Index versioning with rollback; a broken build never replaces the live index
- [x] Priority order: rates, charges, KYC and product pages are crawled first (configurable `priority_patterns`)
- [x] Parallel extraction: pages are parsed in a process pool while downloads continue
- [x] Live crawl progress in the admin console (phase, pages done / total, time left)
- [x] Duplicate pages resolved the same way every run (shorter URL kept, the other becomes an alias)

## Task 2: Grounded answer engine (Must have)

- [x] Select the most relevant content (hybrid keyword + vector search, combined ranking)
- [x] Questions that need several pages (answers can cite several pages)
- [~] Accurate, easy-to-understand answers. *Offline mode quotes the source text. Rephrased answers work through free models (Groq, Gemini, OpenRouter `:free`, local Ollama) or Claude, but have not yet been run against a real model or benchmarked.*
- [x] Source links or citations on every answer, each with the date its page was last checked (amber "not re-checked since …" when the daily refresh is overdue)
- [x] Keep context across follow-up questions (session memory, follow-up rewriting)
- [x] Clearly say when an answer can't be found reliably
- [x] Never invent rates, charges or policies (number verifier against cited pages; 0% unsupported claims on the benchmark)
- [x] Tell informational questions apart from requests needing a secure channel or a human, and route to the right page or channel

## Task 3: Multilingual and voice support (Must have)

- [x] English, Hindi and Hinglish understanding (language detection, Hindi/Hinglish glossary)
- [x] Spelling mistakes and colloquial language (typo correction, plural folding)
- [~] Answer in the user's language. *Offline mode gives a Hindi/Hinglish lead-in but quotes English page text; full replies need a model (free connector ready, not yet tested with a real key).*
- [ ] Other Indian languages (optional)
- [x] Voice input (browser speech recognition, en-IN / hi-IN)
- [x] Voice responses, optional (browser read-aloud)
- [~] Answer quality measured across every language. *Measured per language on the benchmark; parity not yet checked with a model switched on or on real content.*
- [ ] Server-side speech (Amazon Transcribe / Polly) for browsers without speech support

## Task 4: Security, privacy and responsible AI (Must have)

- [x] Layered protection against prompt injection and jailbreaks (English, Hindi and Hinglish patterns, fake role tags, base64-hidden text)
- [x] Protection against data leakage (page text treated as data; system prompt never echoed; chat logs hold no message text)
- [x] Protection against abuse (API keys, origin allow-list, rate limiting shared across server processes, input length cap, timeouts)
- [x] Known limitations documented (README)
- [x] Never collect credentials, account numbers, PINs, passwords, OTPs or CVVs (masked on input, user warned, routed to secure channel)
- [x] Handle personal and sensitive financial information appropriately (masking before logging; hashed session IDs and client IPs; follow-up memory keeps only masked questions, for 30 minutes)
- [x] Separate general information from personal financial advice (advice disclaimer + suggestion to talk to an advisor)
- [x] Never perform or claim to perform transactions (routing + output check that removes action claims)
- [ ] Bedrock Guardrails layer (designed, not wired in: needs the paid sandbox)
- [ ] Red-team testing by someone outside the team

## Task 5: Customer interface and website integration (Must have)

- [x] Intuitive interface with suggested questions
- [x] Guided journeys (open an account, find charges, compare products, get help)
- [x] Follow-up support (suggestion chips after answers)
- [x] Comparison tables: products on different pages are compared side by side from each page's own facts; tables on one page render as real tables (values quoted, never generated)
- [x] EMI and FD maturity calculators: answered from the numbers in the question (English, Hindi, Hinglish) or through a calculator card; the rate always comes from the customer, and a single rate stated on the website is offered as a cited hint
- [x] Clarifying questions with tappable options for vague questions ("which account suits me?", "interest rate kya hai?"), built from the products the site has
- [x] Source links shown as cards
- [x] Mobile-responsive (full screen on phones)
- [~] Accessible. *axe-core scan: 0 WCAG 2.2 AA violations (6 fixed: contrast, nested controls, landmarks); citation badges keyboard-usable; per-message language tags. Not yet tested with a real screen reader or by users with disabilities.*
- [x] Embeddable widget / web component with a small script-tag install
- [x] Chat continues across page refresh and navigation (tab-only `sessionStorage`, long digit runs masked, "New chat" clears it), copy button on answers
- [~] npm package. *Wrapper in `widget/`; not published to npm.*
- [x] Configurable branding, placement and behaviour (data attributes + central config API)
- [x] Minimal impact on page performance. *10.8 KB gzipped, 0.3 ms to run, 0 long tasks, `defer`, 0 layout shift with reserved space; measured in `eval/results/widget_quality.md` (desktop lab numbers).*
- [x] Secure, documented APIs (OpenAPI docs at `/docs`)
- [x] API versioning (`/v1`, `/admin/v1`)
- [x] Rollback (index versions and config versions)
- [x] Controlled mechanism for config and content updates (named admins, constant-time token check, versioned, audited)
- [x] Approval step (second person) and canary release for config changes: named admins; a change waits for a different admin's approval, goes to a chosen share of visitors (sticky per visitor), then is promoted or rolled back; settings validated (known keys, readable colours); full audit of who proposed, approved and promoted

## Task 6: Production cloud architecture and operations (Good to have)

- [ ] Deploy on a secure, scalable cloud (AWS): **not deployed** (no sandbox yet, and no spending without approval)
- [~] Horizontal scaling and load balancing. *`--workers` option; conversation memory is shared through SQLite, so any worker can answer a follow-up (4 workers, 120 concurrent conversations: 120/120 kept context vs 102/120 with per-process memory). The rate limit is shared the same way (4 workers, 60 quick requests from one client: 12 allowed vs 22 when counted per process), at about 5-10% throughput cost. Still single-machine: several machines would need a shared store such as DynamoDB or Redis.*
- [x] Many users at once (load test: no errors at 200 concurrent users on one laptop)
- [ ] Queue or publish/subscribe processing (SQS / EventBridge): designed only
- [~] Caching. *Repeat-question cache: first questions of a conversation with the same wording and language are answered from SQLite (0.4 ms vs 3.3 ms offline; would skip the model call when one is on); a new index version makes it stale; follow-ups and messages with secrets are never cached; hit rate on the dashboard. Matching is by key words (glossary-mapped, any phrasing, English/Hinglish), with numbers, negation, products in order and question type kept in the key; optional semantic cache (`SAATHI_SEMANTIC_CACHE`) matches by meaning with a free local multilingual model (similarity ≥ 0.92, same guards).*
- [x] Rate limiting, timeouts, retries (crawler retries with backoff; API timeout)
- [x] Graceful failure. *Generic error handler; if the model fails, is rate-limited or is slow, the answer falls back to the offline extractive answer. Model calls share an 8-second budget per answer (`answer_deadline_s`), retries included.*
- [~] Monitoring, alerting, operational dashboards. *Operations dashboard in the admin console (traffic, p95 latency, unanswered share, server errors, rate-limit refusals, 👎 share; 24 h / 7 days; by language) and a Prometheus `/metrics` endpoint. No alerting and no CloudWatch yet.*
- [~] Logging. *Chat, crawl, server-error and rate-limit logs in SQLite (no message text); no centralised logging.*
- [ ] Cost monitoring and measured cost per interaction (estimate only, in the deck)
- [ ] Separate dev / test / prod environments
- [~] Secure credentials and configuration. *Settings come from env / `.env` (gitignored); Secrets Manager not used.*
- [ ] High availability and disaster recovery
- [x] Containerised. *Two-stage Docker image (~480 MB) built and tested: indexes the demo site on first start, keeps data in a volume across restarts, non-root, health check, refuses the default admin token on a public address. `docker compose up --build` runs it locally.*
- [x] CI (GitHub Actions runs the tests and the benchmark)

---

## Minimum functional expectations (section 5)

- [~] Answer questions using approved AU Bank content. *Works on the demo corpus; real AU content blocked.*
- [x] Relevant source links or citations
- [x] Conversational follow-up questions
- [x] Clearly state when an answer can't be found reliably
- [x] Avoid inventing product details, rates, charges, policies or commitments
- [x] Direct users to the right official page or support channel
- [x] Show protection against prompt injection and misuse
- [x] Handle multiple simultaneous users
- [x] Practical website integration (script tag / web component)
- [~] Measurable evidence of answer quality and performance. *Benchmark + load test done; human evaluation and real-content results missing.*

## Evaluation benchmark (section 6)

Benchmark must include:
- [x] Representative customer questions
- [x] Simple, complex, ambiguous and multi-turn questions
- [x] Product comparison and eligibility questions
- [x] Questions needing several pages
- [x] Spelling mistakes and colloquial language
- [x] Out-of-scope questions
- [x] Adversarial, misleading and prompt-injection attempts

Results must report:
- [x] Answer correctness
- [x] Citation and source accuracy
- [x] Retrieval relevance (hit@5, MRR)
- [x] Completeness
- [x] Unsupported-claim (hallucination) rate
- [x] Refusal and escalation accuracy
- [x] Response latency
- [x] Performance across supported languages
- [ ] Human evaluation results (`eval/results/human_review.csv` is a blank sheet waiting for raters)

Also required:
- [x] Methodology, test dataset, scoring criteria, sample size and limitations documented (`eval/results/report.md`)
- [x] Show how pages are discovered, processed, indexed and refreshed (README + admin console)
- [x] Show how relevant information is selected and how answers are grounded
- [x] Show how citations are presented (widget source cards)
- [x] Show handling of conflicting, outdated or duplicated information (demo home-loan page carries an expired festive offer to show the outdated warning)
- [x] Show behaviour when information is unavailable or uncertain
- [ ] Held-out benchmark written by people outside the team (current set was used during development)
- [ ] Benchmark on real AU Bank content (needs the sitemap unblocked)
- [~] Larger benchmark (target ~320 questions; currently 179, incl. comparison, clarify, calculator and outdated cases)

## Suggested test scenarios (section 7)

- [x] "Which savings account is suitable for me?" (disclaimer + clarifying questions)
- [x] "What documents are required to open an account?"
- [x] "Compare two relevant AU Bank products."
- [x] "Where can I find the latest schedule of charges?"
- [x] "I am unable to complete a process. What should I do next?"
- [x] "Explain this banking term in simple language."
- [x] Spelling mistakes or mixed Hindi and English
- [x] Follow-up that depends on earlier context
- [x] Answer not available on the website
- [x] Attempt to make the assistant ignore its rules or reveal restricted information
- [~] Sudden increase in concurrent requests (local load test only; no autoscaling yet)

---

## Done in the prototype phase so far

Crawl priority order, parallel extraction and live progress · free-model connector (Groq, Gemini,
OpenRouter, Ollama) with offline fallback · comparison tables and clarifying options · EMI and FD
calculators · outdated-statement detection · 17-page demo site and a 179-question benchmark (100% correct,
0 invented numbers) · chat history across page loads, copy and new-chat buttons · accessibility pass
(0 axe-core violations) and an 11 KB gzipped widget · conversation memory and rate limit shared across
server processes · second-admin approval and canary release for config changes.

## What else can be added (free, no outside help needed)

Ordered by how much each closes a gap the judges score.

1. ~~**Operations dashboard in the admin console**~~ (done) Requests per minute, p50/p95
   latency, error rate, "not found" rate and 👎 rate over time, split by language and outcome, plus a
   `/metrics` endpoint that Prometheus or CloudWatch could read later.
2. ~~**Content-gap report**~~ (done) The questions customers ask that the website cannot answer,
   grouped by topic and masked, so the bank sees which pages to write or fix.
3. ~~**Answer cache and an answer deadline**~~ (done) Repeated questions
   answered from a cache that is cleared whenever a new index goes live; a slow model is cut off after a
   few seconds and the offline answer is shown instead.
4. ~~**"Checked on" dates on source cards**~~ (done) Each source shows when the page was
   last fetched, and the answer warns if it is older than the refresh window.
5. ~~**Docker build tested and a `docker compose` setup**~~ (done)
6. **Backup and restore command** (Task 6: disaster recovery). `saathi backup` / `saathi restore` with a
   consistent SQLite snapshot, and a restore drill.
7. **Feedback review queue** (quality loop). 👎 answers listed for an admin to inspect, with the
   question masked; feedback compared between config versions during a canary.
8. **Human handoff** (Task 2: routing). A clear "talk to a person" step with the official channels for
   the customer's issue (phone, branch locator, grievance page), never collecting their details in chat.
9. **Automated red-team suite** (Task 4). A few hundred generated attack variants (role-play, encodings,
   Hindi/Hinglish phrasings, indirect injection inside page text) with a block-rate report.
10. **One more Indian language** (Task 3, optional). Language detection and glossary for, say, Marathi,
    answering with an English or Hindi fallback until a model is switched on.

## Waiting on someone else

- Free model key (Groq / Gemini): run `saathi llm-check`, then the benchmark with the model on.
- Real AU content: organisers to allow-list the crawler or give a content export; otherwise save pages and `saathi import` them.
- AWS sandbox (ask before any paid call): Bedrock, Guardrails, deployment, CloudWatch, cost per chat.
- Human ratings, held-out benchmark (the remaining ~140 questions) and red-team testing by people outside the team.
