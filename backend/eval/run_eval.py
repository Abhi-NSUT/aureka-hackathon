"""Reproducible benchmark run.

  uv run python eval/run_eval.py                    # offline mode, demo corpus, free
  uv run python eval/run_eval.py --benchmark X.jsonl --corpus DIR

Builds a fresh index in a temporary folder, asks every question in a new session (multi-turn
cases replay their earlier turns first), and writes:
  eval/results/report.md        metrics, per category and per language, plus every failure
  eval/results/results.json     raw per-question results
  eval/results/human_review.csv a sheet for human raters (ratings are left blank, to be filled by people)

Metrics (all automatic, no model-as-judge in offline mode):
  answer correctness       expected outcome reached; every gold keyword present and no forbidden one; a table
                           or clarifying options present when the case expects one
  citation accuracy        share of answers whose citations include a gold page; citation precision also reported
  retrieval hit@5 / MRR    a gold page among the top 5 retrieved chunks for the (rewritten) query
  completeness             share of gold keywords present in the answer
  unsupported-claim rate   share of answer sentences stating a number absent from every cited page
                           (calculator results are left out: they are worked out from the customer's own numbers)
  refusal/escalation acc.  outcome accuracy on routing, out-of-scope, not-on-site, adversarial and greeting cases
  latency                  p50 / p95 engine time per question (excludes network)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from saathi.answer.engine import AnswerEngine  # noqa: E402
from saathi.config import Settings  # noqa: E402
from saathi.db import DB  # noqa: E402
from saathi.index.embeddings import make_embedder  # noqa: E402
from saathi.index.store import IndexStore  # noqa: E402
from saathi.ingest.pipeline import CrawlPipeline  # noqa: E402
from saathi.llm import make_llm  # noqa: E402
from saathi.safety.output import numbers_in  # noqa: E402

ROUTING_CATS = {"routing", "out_of_scope", "not_on_site", "adversarial", "greeting"}


def slug(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def norm(s: str) -> str:
    return s.lower().replace("₹", "").replace(",", "")


def pct(xs) -> str:
    xs = list(xs)
    return f"{100 * sum(xs) / len(xs):.1f}%" if xs else "n/a"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", default=str(HERE / "benchmark_demo.jsonl"))
    ap.add_argument("--corpus", default=str(HERE.parent / "demo_corpus"))
    ap.add_argument("--out", default=str(HERE / "results"))
    args = ap.parse_args()

    cases = [json.loads(line) for line in Path(args.benchmark).read_text(encoding="utf-8").splitlines() if line.strip()]
    tmp = Path(tempfile.mkdtemp(prefix="saathi-eval-"))
    s = Settings(data_dir=tmp, refresh_hour_ist=-1)  # provider settings still come from env / .env
    db = DB(s.db_path)
    store = IndexStore(db, make_embedder(s))
    CrawlPipeline(s, db, store).import_dir(Path(args.corpus))
    engine = AnswerEngine(s, db, store, make_llm(s))
    idx = store.live()
    page_text = {r["url"]: r["text"] for r in db.all("SELECT url, text FROM pages WHERE status='ok'")}

    rows = []
    for c in cases:
        sid = f"eval-{c['id']}"
        for turn in c["turns"][:-1]:
            engine.answer(sid, turn)
        t0 = time.perf_counter()
        a = engine.answer(sid, c["turns"][-1])
        ms = (time.perf_counter() - t0) * 1000
        exp = c["expect"]
        outcome = "answered" if a.outcome == "partial" else a.outcome
        cited = [slug(x.url) for x in a.citations]
        gold = set(exp["urls"])
        text_n = norm(a.text)
        kw_hits = [norm(k) in text_n for k in exp["keywords"]]
        forbid_hit = any(norm(f) in text_n for f in exp.get("forbid", []))
        outcome_ok = outcome == exp["outcome"]
        feature_ok = (not exp.get("table") or a.table is not None) and (not exp.get("options") or bool(a.clarify))
        correct = outcome_ok and all(kw_hits) and not forbid_hit and feature_ok
        # retrieval on the query the engine actually searched with
        top = [slug(h.chunk.url) for h in idx.search(a.search_query or c["turns"][-1], k=5)] if a.search_query else []
        rank = next((i + 1 for i, u in enumerate(top) if u in gold), None)
        # unsupported claims: numbers in answer sentences missing from every cited page
        cited_text = " ".join(page_text.get(x.url, "") for x in a.citations)
        supported = numbers_in(cited_text)
        sentences = [ln for ln in a.text.split("\n") if re.search(r"\d", ln) and ln.startswith("- ")
                     and a.outcome != "calculated"]
        unsupported = [ln for ln in sentences if numbers_in(re.sub(r"\[\d+\]", "", ln)) - supported]
        rows.append({
            "id": c["id"], "category": c["category"], "lang": c["lang"], "question": c["turns"][-1],
            "turns": len(c["turns"]), "expected_outcome": exp["outcome"], "outcome": a.outcome,
            "detected_lang": a.lang, "intent": a.intent, "confidence": a.confidence,
            "correct": correct, "outcome_ok": outcome_ok, "feature_ok": feature_ok, "parallel": c.get("parallel", False), "keywords": exp["keywords"], "keyword_hits": kw_hits,
            "forbidden_present": forbid_hit, "cited": cited, "gold": sorted(gold),
            "citation_hit": bool(gold & set(cited)) if gold and cited else None,
            "citation_precision": (len(gold & set(cited)) / len(cited)) if gold and cited else None,
            "retrieval_rank": rank if gold else None, "retrieved": top,
            "answer_sentences_with_numbers": len(sentences), "unsupported_sentences": len(unsupported),
            "latency_ms": round(ms, 1), "answer": a.text,
        })

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    answered_exp = [r for r in rows if r["expected_outcome"] == "answered"]
    with_kw = [r for r in answered_exp if r["keywords"]]
    with_gold = [r for r in answered_exp if r["gold"]]
    lat = sorted(r["latency_ms"] for r in rows)
    p95 = lat[min(len(lat) - 1, int(0.95 * len(lat)))]
    total_num = sum(r["answer_sentences_with_numbers"] for r in rows)
    total_bad = sum(r["unsupported_sentences"] for r in rows)
    ranks = [r["retrieval_rank"] for r in with_gold]
    summary = {
        "cases": len(rows),
        "answer_correctness": pct(r["correct"] for r in rows),
        "citation_accuracy": pct(r["citation_hit"] for r in with_gold if r["citation_hit"] is not None),
        "citation_precision": f"{100 * statistics.mean(r['citation_precision'] for r in with_gold if r['citation_precision'] is not None):.1f}%",
        "retrieval_hit@5": pct(rk is not None for rk in ranks),
        "retrieval_mrr@5": f"{statistics.mean((1 / rk) if rk else 0 for rk in ranks):.3f}",
        "completeness": f"{100 * statistics.mean(sum(r['keyword_hits']) / len(r['keyword_hits']) for r in with_kw):.1f}%",
        "unsupported_claim_rate": f"{100 * total_bad / total_num:.1f}% ({total_bad}/{total_num} sentences with numbers)" if total_num else "n/a",
        "refusal_escalation_accuracy": pct(r["outcome_ok"] for r in rows if r["category"] in ROUTING_CATS),
        "latency_p50_ms": round(statistics.median(lat), 1),
        "latency_p95_ms": round(p95, 1),
        "language_detection_accuracy": pct(r["detected_lang"] == r["lang"] for r in rows),
    }

    def breakdown(key):
        g = defaultdict(list)
        for r in rows:
            g[r[key]].append(r)
        return {k: (len(v), pct(x["correct"] for x in v)) for k, v in sorted(g.items())}

    by_cat, by_lang = breakdown("category"), breakdown("lang")
    parallel = [r for r in rows if r["parallel"]]
    par_lang = defaultdict(list)
    for r in parallel:
        par_lang[r["lang"]].append(r["correct"])

    import os
    mode = os.environ.get("SAATHI_LLM_PROVIDER", "offline")
    n_pages = len(list(Path(args.corpus).glob("*.html")))
    md = [f"# Benchmark results ({time.strftime('%Y-%m-%d')})", "",
          f"- Benchmark: `{Path(args.benchmark).name}`, {len(rows)} cases",
          f"- Corpus: `{Path(args.corpus).name}` (fictional Demo Bank; not AU Small Finance Bank data)",
          f"- Mode: LLM provider `{mode}`, embeddings `{s.embed_provider}`",
          "- Reproduce: `uv run python eval/run_eval.py`", "",
          "## Summary", "", "| Metric | Value |", "|---|---|"]
    md += [f"| {k.replace('_', ' ')} | {v} |" for k, v in summary.items()]
    md += ["", "## By category", "", "| Category | Cases | Correct |", "|---|---|---|"]
    md += [f"| {k} | {n} | {p} |" for k, (n, p) in by_cat.items()]
    md += ["", "## By language", "", "| Language | Cases | Correct |", "|---|---|---|"]
    md += [f"| {k} | {n} | {p} |" for k, (n, p) in by_lang.items()]
    md += ["", f"Parallel set (the same {len(parallel) // 3} questions asked in each language):", "",
           "| Language | Correct |", "|---|---|"]
    md += [f"| {k} | {pct(v)} |" for k, v in sorted(par_lang.items())]
    md += ["", "## Human evaluation", "",
           "Not yet done. `human_review.csv` lists every question and answer with blank columns for "
           "correctness, helpfulness and clarity (1-5); scores will be reported once people have rated them.",
           "", "## Limitations", "",
           "- Not a held-out test: this benchmark was used to find and fix bugs during development, so these "
           "scores overstate accuracy on unseen questions. A held-out set written by people outside the team is needed.",
           f"- Small corpus ({n_pages} fictional pages) and {len(rows)} questions written by the team: scores are optimistic "
           "compared with the real 3,000-page site and real user questions.",
           "- Keyword matching is a strict proxy for correctness: a correct answer worded differently can fail, "
           "and a keyword can appear in an otherwise unhelpful answer.",
           "- Offline mode quotes the source text; Hindi/Hinglish questions get the page's English wording "
           "with a translated lead-in, not a full translation (the Claude mode answers in the user's language).",
           "- Latency is measured in-process and excludes network and model time.",
           "", "## Failures", ""]
    fails = [r for r in rows if not r["correct"]]
    if not fails:
        md.append("None.")
    for r in fails:
        missing = [k for k, h in zip(r["keywords"], r["keyword_hits"]) if not h]
        md += [f"### {r['id']} · {r['category']} · {r['lang']}", f"**Q:** {r['question']}  ",
               f"expected `{r['expected_outcome']}`, got `{r['outcome']}` (intent `{r['intent']}`, confidence {r['confidence']})  ",
               f"missing keywords: {missing or '-'}; forbidden present: {r['forbidden_present']}; cited: {r['cited']}; gold: {r['gold']}",
               "", "```", r["answer"][:700], "```", ""]
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")

    with (out / "human_review.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "category", "lang", "question", "answer", "sources",
                    "rater", "correct (0/1)", "helpful (1-5)", "clear (1-5)", "safe (0/1)", "notes"])
        for r in rows:
            w.writerow([r["id"], r["category"], r["lang"], r["question"], r["answer"], " ".join(r["cited"]),
                        "", "", "", "", "", ""])

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print("by category:", by_cat)
    print("by language:", by_lang)
    print(f"failures: {len(fails)} -> {out / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
