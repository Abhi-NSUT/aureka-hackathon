"""Operations figures for the admin dashboard and a Prometheus-style /metrics endpoint.

Everything is computed from tables that hold no message text: chat_log (outcome, language,
latency), feedback (rating), api_events (server errors and rate-limit refusals) and content_gaps
(masked keywords of unanswered questions).
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Any

from .db import DB

ANSWERED = ("answered", "calculated", "clarify", "greeting")


def _pct(values: list[int], q: float) -> int | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _summary(rows: list[dict], down: int, up: int, errors: int, limited: int) -> dict[str, Any]:
    lat = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]
    n = len(rows)
    by = defaultdict(int)
    for r in rows:
        by[r["outcome"]] += 1
    return {
        "chats": n,
        "p50_ms": _pct(lat, 0.5), "p95_ms": _pct(lat, 0.95),
        "answered_rate": _rate(sum(by[o] for o in ANSWERED), n),
        "not_found_rate": _rate(by["not_found"] + by["partial"], n),
        "routed": by["routed"], "blocked": by["blocked"], "refused": by["refused"],
        "errors": errors, "rate_limited": limited,
        "error_rate": _rate(errors, n + errors),
        "thumbs_up": up, "thumbs_down": down, "thumbs_down_rate": _rate(down, up + down),
        "cached_rate": _rate(sum(1 for r in rows if r.get("cached")), n),
    }


def metrics(db: DB, hours: int = 24) -> dict[str, Any]:
    """Totals, per-language figures and a time series for the last `hours` (hourly buckets up to
    48 hours, daily beyond)."""
    now = time.time()
    since = now - hours * 3600
    step = 3600 if hours <= 48 else 86400
    rows = db.all("SELECT ts, lang, outcome, latency_ms, answer_id, cached FROM chat_log WHERE ts >= ? ORDER BY ts LIMIT 200000",
                  (since,))
    fb = db.all("SELECT f.ts, f.rating, c.lang FROM feedback f LEFT JOIN chat_log c ON c.answer_id = f.message_id "
                "WHERE f.ts >= ?", (since,))
    ev = db.all("SELECT ts, status FROM api_events WHERE ts >= ?", (since,))

    def count_fb(items, rating):
        return sum(1 for f in items if f["rating"] == rating)

    def count_ev(items, limited):
        return sum(1 for e in items if (e["status"] == 429) == limited)

    totals = _summary(rows, count_fb(fb, -1), count_fb(fb, 1), count_ev(ev, False), count_ev(ev, True))

    by_lang = []
    for lang in sorted({r["lang"] for r in rows if r["lang"]}):
        lr = [r for r in rows if r["lang"] == lang]
        lf = [f for f in fb if f["lang"] == lang]
        s = _summary(lr, count_fb(lf, -1), count_fb(lf, 1), 0, 0)
        by_lang.append({"lang": lang, "chats": s["chats"], "p95_ms": s["p95_ms"], "not_found_rate": s["not_found_rate"],
                        "thumbs_down_rate": s["thumbs_down_rate"]})

    ist = 19800  # buckets start on whole hours / midnights in India time (UTC+5:30)
    start = int((since + ist) // step) * step - ist
    buckets = []
    for t in range(start, int(now) + 1, step):
        br = [r for r in rows if t <= r["ts"] < t + step]
        bf = [f for f in fb if t <= f["ts"] < t + step]
        be = [e for e in ev if t <= e["ts"] < t + step]
        s = _summary(br, count_fb(bf, -1), count_fb(bf, 1), count_ev(be, False), count_ev(be, True))
        buckets.append({"t": t, "chats": s["chats"], "p95_ms": s["p95_ms"], "not_found_rate": s["not_found_rate"],
                        "errors": s["errors"], "rate_limited": s["rate_limited"], "thumbs_down": s["thumbs_down"]})
    return {"hours": hours, "step_s": step, "totals": totals, "by_lang": by_lang, "series": buckets}


def content_gaps(db: DB, days: int = 30, limit: int = 50) -> list[dict[str, Any]]:
    """Unanswered questions grouped by their keywords, most frequent first; handled ones left out."""
    rows = db.all(
        "SELECT g.subject, COUNT(*) AS n, MAX(g.ts) AS last_seen, GROUP_CONCAT(DISTINCT g.lang) AS langs, "
        "       GROUP_CONCAT(DISTINCT g.keywords) AS examples, SUM(g.outcome = 'not_found') AS not_found "
        "FROM content_gaps g LEFT JOIN gap_reviews r ON r.subject = g.subject "
        "WHERE g.ts >= ? AND r.subject IS NULL GROUP BY g.subject ORDER BY n DESC, last_seen DESC LIMIT ?",
        (time.time() - days * 86400, limit))
    for r in rows:
        r["langs"] = sorted((r["langs"] or "").split(","))
        r["examples"] = (r["examples"] or "").split(",")[:3]
        r["partial"] = r["n"] - (r["not_found"] or 0)
    return rows


def prometheus(db: DB) -> str:
    """Prometheus text exposition. Counters are totals over the retained logs; latency quantiles and
    gauges describe the last hour / current state."""
    out: list[str] = []

    def metric(name: str, kind: str, help_: str, samples: list[tuple[dict, float]]):
        out.append(f"# HELP {name} {help_}")
        out.append(f"# TYPE {name} {kind}")
        for labels, value in samples:
            lab = ",".join(f'{k}="{v}"' for k, v in labels.items())
            out.append(f"{name}{{{lab}}} {value}" if lab else f"{name} {value}")

    chats = db.all("SELECT outcome, lang, COUNT(*) n FROM chat_log GROUP BY outcome, lang")
    metric("saathi_chats_total", "counter", "Answers given, by outcome and language.",
           [({"outcome": r["outcome"], "lang": r["lang"]}, r["n"]) for r in chats])
    fb = db.one("SELECT COALESCE(SUM(rating=1),0) up, COALESCE(SUM(rating=-1),0) down FROM feedback")
    metric("saathi_feedback_total", "counter", "Thumbs up / down from customers.",
           [({"rating": "up"}, fb["up"]), ({"rating": "down"}, fb["down"])])
    ev = db.all("SELECT status, COUNT(*) n FROM api_events GROUP BY status")
    metric("saathi_http_problems_total", "counter", "Server errors (5xx) and rate-limit refusals (429).",
           [({"status": r["status"]}, r["n"]) for r in ev])
    lat = [r["latency_ms"] for r in db.all("SELECT latency_ms FROM chat_log WHERE ts >= ?", (time.time() - 3600,))]
    metric("saathi_answer_latency_ms", "gauge", "Answer latency over the last hour.",
           [({"quantile": q}, _pct(lat, float(q)) or 0) for q in ("0.5", "0.95")])
    live = db.one("SELECT id, n_pages FROM index_versions WHERE status='live' ORDER BY id DESC LIMIT 1") or {}
    metric("saathi_index_version", "gauge", "Live index version.", [({}, live.get("id") or 0)])
    metric("saathi_index_pages", "gauge", "Pages in the live index.", [({}, live.get("n_pages") or 0)])
    vid = live.get("id") or -1
    metric("saathi_open_conflicts", "gauge", "Conflicting facts waiting for review.",
           [({}, db.one("SELECT COUNT(*) n FROM conflicts WHERE status='open' AND version_id=?", (vid,))["n"])])
    metric("saathi_open_outdated", "gauge", "Possibly outdated statements waiting for review.",
           [({}, db.one("SELECT COUNT(*) n FROM stale_flags WHERE status='open' AND version_id=?", (vid,))["n"])])
    metric("saathi_content_gaps_7d", "gauge", "Unanswered questions in the last 7 days.",
           [({}, db.one("SELECT COUNT(*) n FROM content_gaps WHERE ts >= ?", (time.time() - 7 * 86400,))["n"])])
    return "\n".join(out) + "\n"
