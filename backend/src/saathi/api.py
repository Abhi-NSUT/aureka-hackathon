"""HTTP API.

Public (needs a publishable key + allowed origin):   /v1/chat (SSE or JSON), /v1/search, /v1/calc, /v1/feedback,
                                                       /v1/suggestions
Admin (Bearer token):                                 /admin/v1/*
Static:                                               /widget/v1/widget.js, /admin, / (demo host page)
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from .answer.engine import AnswerEngine
from .config import Settings, get_settings
from .answer.curated import Curated, CuratedError
from .config_flow import ConfigFlow, FlowError
from . import ops
from .db import DB
from .index.embeddings import make_embedder
from .index.store import IndexStore
from .ingest.pipeline import CrawlPipeline
from .llm import make_llm
from .answer import calc
from .safety.ratelimit import RateLimiter, SqliteRateLimiter

log = logging.getLogger("saathi.api")
STATIC = Path(__file__).parent / "static"
IST = timezone(timedelta(hours=5, minutes=30))
API_VERSION = "1.0.0"


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=64)
    lang: Literal["en", "hi", "hinglish", "auto"] = "auto"
    stream: bool = True


class CalcIn(BaseModel):
    type: Literal["emi", "fd"]
    amount: float = Field(ge=100, le=1e10)
    rate: float = Field(ge=0.01, le=36, description="interest rate, % per year, entered by the customer")
    months: int = Field(ge=1, le=480)
    lang: Literal["en", "hi", "hinglish"] = "en"


class FeedbackIn(BaseModel):
    session_id: str = Field(max_length=64)
    message_id: str = Field(max_length=64)
    rating: Literal[-1, 1]
    reason: str | None = Field(default=None, max_length=500)


class ReviewIn(BaseModel):
    status: Literal["fixed", "dismissed", "open"]
    note: str | None = Field(default=None, max_length=500)


class CrawlIn(BaseModel):
    urls: list[str] | None = None


class ImportIn(BaseModel):
    path: str


class GapIn(BaseModel):
    subject: str = Field(max_length=200)


class CuratedIn(BaseModel):
    question: str = Field(max_length=300)
    answers: dict[str, str]            # {"en": ..., "hi": ..., "hinglish": ...}; English is required
    sources: list[str] = Field(max_length=5)
    phrasings: list[str] = Field(default_factory=list, max_length=20)
    note: str = Field(default="", max_length=300)


class ConfigIn(BaseModel):
    body: dict
    note: str = Field(default="", max_length=300)
    canary_percent: int | None = Field(default=None, ge=1, le=100)


class Services:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.db = DB(settings.db_path)
        self.store = IndexStore(self.db, make_embedder(settings))
        self.pipeline = CrawlPipeline(settings, self.db, self.store)
        self.engine = AnswerEngine(settings, self.db, self.store, make_llm(settings))
        self.limiter = (SqliteRateLimiter(self.db, settings.rate_limit_per_min) if settings.rate_limit_store == "sqlite"
                        else RateLimiter(settings.rate_limit_per_min))
        self.admins = ({"admin": settings.admin_token} if settings.admin_token else {}) | settings.admin_users
        self.config = ConfigFlow(self.db, self.admins, settings.config_require_approval)
        self.curated = Curated(self.db, self.admins, settings.config_require_approval)
        self.started = time.time()
        self.crawl_task: asyncio.Task | None = None


async def _scheduler(svc: Services) -> None:
    """Nightly refresh at refresh_hour_ist. In production this is an EventBridge schedule."""
    hour = svc.settings.refresh_hour_ist
    while True:
        now = datetime.now(IST)
        nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        if nxt <= now:
            nxt += timedelta(days=1)
        await asyncio.sleep((nxt - now).total_seconds())
        if svc.pipeline.running is None:
            log.info("scheduled refresh starting")
            await svc.pipeline.crawl(trigger="schedule")


def widget_bundle() -> tuple[bytes, bytes, str]:
    """The widget script to send: the minified build when it was built from the current source
    (its banner carries the source hash), otherwise the readable source. Returned with a gzip copy
    and an ETag, and cached until either file changes."""
    src, mini = STATIC / "widget.js", STATIC / "widget.min.js"
    key = (src.stat().st_mtime_ns, mini.stat().st_mtime_ns if mini.exists() else 0)
    if _WIDGET.get("key") != key:
        source = src.read_bytes()
        body = source
        if mini.exists():
            built = mini.read_bytes()
            if f"source sha256:{hashlib.sha256(source).hexdigest()}".encode() in built[:200]:
                body = built
            else:
                log.warning("widget.min.js is out of date; serving widget.js (run `npm run build` in widget/)")
        _WIDGET.update(key=key, value=(body, gzip.compress(body, 9), '"' + hashlib.sha256(body).hexdigest()[:16] + '"'))
    return _WIDGET["value"]


_WIDGET: dict = {}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = app.state.svc
        task = asyncio.create_task(_scheduler(svc)) if settings.refresh_hour_ist >= 0 else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="AU Saathi API", version=API_VERSION, lifespan=lifespan,
                  description="Grounded conversational search over approved website content.")
    app.state.svc = Services(settings)
    app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_methods=["GET", "POST", "PUT"],
                       allow_headers=["*"], max_age=3600)

    def svc() -> Services:
        return app.state.svc

    # ------------------------------------------------------------------ auth
    def public_client(request: Request, x_saathi_key: str | None = Header(default=None)) -> str:
        key = x_saathi_key or request.query_params.get("key")
        if key not in settings.public_keys:
            raise HTTPException(401, "missing or unknown publishable key")
        origin = request.headers.get("origin")
        if origin and "*" not in settings.allowed_origins and origin not in settings.allowed_origins:
            raise HTTPException(403, "origin not allowed")
        client = request.client.host if request.client else "unknown"
        ok, wait = svc().limiter.allow(f"{key}:{client}")
        if not ok:
            raise HTTPException(429, f"too many requests, retry in {wait:.0f}s", headers={"Retry-After": str(int(wait) + 1)})
        return client

    def admin(authorization: str | None = Header(default=None)) -> str:
        """The signed-in admin's name. Tokens are compared in constant time."""
        given = (authorization or "").removeprefix("Bearer ").encode()
        for name, token in svc().admins.items():
            if token and hmac.compare_digest(given, token.encode()):
                return name
        raise HTTPException(401, "admin token required")

    def flow(call):
        try:
            return call()
        except FlowError as e:
            raise HTTPException(e.status, str(e))
        except ValidationError as e:
            raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))

    # ------------------------------------------------------------------ public API
    @app.get("/healthz")
    def healthz():
        s = svc()
        return {"ok": True, "version": API_VERSION, "index_version": s.db.live_version(),
                "llm": settings.llm_provider, "uptime_s": int(time.time() - s.started)}

    @app.post("/v1/chat")
    async def chat(body: ChatIn, client: str = Depends(public_client)):
        sid = body.session_id or uuid.uuid4().hex
        lang = None if body.lang == "auto" else body.lang
        try:
            ans = await asyncio.wait_for(asyncio.to_thread(svc().engine.answer, sid, body.message, lang), timeout=25)
        except asyncio.TimeoutError:
            raise HTTPException(504, "the assistant took too long; please try again or use search")
        payload = ans.to_dict() | {"session_id": sid}
        if not body.stream:
            return payload

        async def events():
            meta = {k: payload[k] for k in ("id", "session_id", "intent", "lang", "outcome", "confidence", "curated")}
            yield f"event: meta\ndata: {json.dumps(meta)}\n\n"
            words = ans.text.split(" ")
            for i in range(0, len(words), 12):  # answer is verified first, then streamed in pieces
                yield f"event: delta\ndata: {json.dumps(' '.join(words[i:i + 12]) + (' ' if i + 12 < len(words) else ''))}\n\n"
            yield f"event: citations\ndata: {json.dumps(payload['citations'])}\n\n"
            done = {'suggestions': ans.suggestions, 'latency_ms': ans.latency_ms, 'table': ans.table,
                    'clarify': ans.clarify, 'calculator': ans.calculator}
            yield f"event: done\ndata: {json.dumps(done, ensure_ascii=False)}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/v1/calc")
    def calculate(body: CalcIn, client: str = Depends(public_client)):
        """EMI or FD maturity estimate from the customer's own numbers (used by the widget's calculator card)."""
        req = calc.CalcRequest(body.type, body.amount, body.rate, body.months)
        try:
            result = calc.compute(req)
        except ValueError as e:
            raise HTTPException(422, str(e))
        note = calc.ESTIMATE_NOTE[body.lang].format(tax=calc.TAX[body.lang] if body.type == "fd" else "")
        return {"result": result, "text": calc.describe(req, result, body.lang), "note": note}

    @app.get("/v1/search")
    def search(q: str = Query(min_length=1, max_length=300), k: int = Query(5, ge=1, le=10),
               client: str = Depends(public_client)):
        idx = svc().store.live()
        if not idx:
            return {"results": []}
        seen, results = set(), []
        for h in idx.search(q, k=k * 2):
            if h.chunk.url in seen:
                continue
            seen.add(h.chunk.url)
            results.append({"url": h.chunk.url, "title": h.chunk.title, "section": h.chunk.section,
                            "snippet": h.chunk.text[:220], "score": round(h.score, 4)})
        return {"results": results[:k]}

    @app.post("/v1/feedback")
    def feedback(body: FeedbackIn, client: str = Depends(public_client)):
        from .safety.pii import mask

        reason = mask(body.reason).text if body.reason else None
        svc().db.execute("INSERT INTO feedback (ts, session, message_id, rating, reason) VALUES (?, ?, ?, ?, ?)",
                         (time.time(), body.session_id[:16], body.message_id, body.rating, reason))
        if body.rating == -1:
            svc().db.queue_for_review(body.message_id, reason)
        return {"ok": True}

    @app.get("/v1/suggestions")
    def suggestions(lang: Literal["en", "hi", "hinglish"] = "en", client: str = Depends(public_client)):
        journeys = {
            "en": [
                {"title": "Open an account", "steps": ["What documents are required to open an account?",
                                                      "How does Video KYC work?", "What is the minimum balance?"]},
                {"title": "Find charges", "steps": ["Where can I find the schedule of charges?",
                                                   "What are the debit card charges?"]},
                {"title": "Compare products", "steps": ["Compare the credit cards", "What are the FD interest rates?"]},
                {"title": "Get help", "steps": ["My card is lost, what should I do?", "How do I raise a complaint?"]},
            ],
            "hinglish": [
                {"title": "Account kholein", "steps": ["Account kholne ke liye kya documents chahiye?",
                                                      "Video KYC kaise hota hai?"]},
                {"title": "Charges dekhein", "steps": ["Charges ki list kahan hai?"]},
                {"title": "Madad", "steps": ["Card kho gaya, kya karun?", "Shikayat kaise karein?"]},
            ],
            "hi": [
                {"title": "खाता खोलें", "steps": ["खाता खोलने के लिए कौन से दस्तावेज़ चाहिए?"]},
                {"title": "मदद", "steps": ["कार्ड खो गया, क्या करें?", "शिकायत कैसे करें?"]},
            ],
        }[lang]
        return {"questions": svc().engine._default_suggestions(lang), "journeys": journeys}

    # ------------------------------------------------------------------ admin API
    @app.get("/admin/v1/status", dependencies=[Depends(admin)])
    def status():
        s = svc()
        db = s.db
        last_ok = db.one("SELECT * FROM crawl_runs WHERE status IN ('ok','partial') ORDER BY id DESC LIMIT 1")
        # A run is "in progress" if it is still marked running and reported progress recently; a row left
        # behind by a killed process goes quiet and drops out after two minutes.
        progress = db.one(
            "SELECT id, mode, phase, processed, discovered, fetched, changed, unchanged, duplicates, blocked, failed, "
            "started_at, updated_at FROM crawl_runs WHERE status='running' AND updated_at > ? ORDER BY id DESC LIMIT 1",
            (time.time() - 120,))
        stale_before = time.time() - settings.stale_after_days * 86400
        return {
            "index_version": db.live_version(),
            "pages": db.one("SELECT COUNT(*) n FROM pages WHERE status='ok'")["n"],
            "pages_by_status": db.all("SELECT status, COUNT(*) n FROM pages GROUP BY status"),
            "chunks": (db.one("SELECT n_chunks FROM index_versions WHERE status='live'") or {}).get("n_chunks", 0),
            "running_crawl": s.pipeline.running or (progress or {}).get("id"),
            "crawl_progress": progress,
            "last_successful_run": last_ok,
            "open_conflicts": db.one("SELECT COUNT(*) n FROM conflicts WHERE status='open' AND version_id=?",
                                     (db.live_version() or -1,))["n"],
            "stale_pages": db.one("SELECT COUNT(*) n FROM pages WHERE status='ok' AND last_changed < ?",
                                  (stale_before,))["n"],
            "outdated_flags": db.one("SELECT COUNT(*) n FROM stale_flags WHERE status='open' AND version_id=?",
                                     (db.live_version() or -1,))["n"],
            "chats_24h": db.all("SELECT outcome, COUNT(*) n, CAST(AVG(latency_ms) AS INT) avg_ms FROM chat_log "
                                "WHERE ts > ? GROUP BY outcome", (time.time() - 86400,)),
            "feedback": db.one("SELECT SUM(rating=1) up, SUM(rating=-1) down FROM feedback"),
            "llm_provider": settings.llm_provider,
            "paid_calls_allowed": settings.allow_paid_calls,
        }

    @app.post("/admin/v1/crawl", dependencies=[Depends(admin)], status_code=202)
    async def start_crawl(body: CrawlIn | None = None):
        s = svc()
        if s.pipeline.running is not None:
            raise HTTPException(409, f"crawl {s.pipeline.running} already running")
        s.crawl_task = asyncio.create_task(s.pipeline.crawl(trigger="admin", urls=body.urls if body else None))
        await asyncio.sleep(0)
        return {"accepted": True}

    @app.get("/admin/v1/runs", dependencies=[Depends(admin)])
    def runs(limit: int = 20):
        return {"runs": svc().db.all("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT ?", (limit,))}

    @app.get("/admin/v1/runs/{run_id}/errors", dependencies=[Depends(admin)])
    def run_errors(run_id: int):
        return {"errors": svc().db.all("SELECT url, kind, detail FROM crawl_errors WHERE run_id=? LIMIT 500", (run_id,))}

    @app.get("/admin/v1/conflicts", dependencies=[Depends(admin)])
    def conflicts():
        db = svc().db
        rows = db.all("SELECT id, subject, attribute, detail_json, status FROM conflicts WHERE version_id=? ORDER BY id",
                      (db.live_version() or -1,))
        return {"conflicts": [r | {"detail": json.loads(r.pop("detail_json"))} for r in rows]}

    @app.get("/admin/v1/outdated", dependencies=[Depends(admin)])
    def outdated():
        """Statements on live pages that look out of date: expired offers, old 'last updated' dates,
        past financial years."""
        db = svc().db
        return {"flags": db.all("SELECT id, url, kind, found_date, evidence, status FROM stale_flags "
                                "WHERE version_id=? ORDER BY status, CASE kind WHEN 'expired' THEN 0 WHEN 'old' "
                                "THEN 1 ELSE 2 END, found_date", (db.live_version() or -1,))}

    @app.post("/admin/v1/outdated/{fid}/review", dependencies=[Depends(admin)])
    def review_outdated(fid: int):
        svc().db.execute("UPDATE stale_flags SET status='reviewed' WHERE id=?", (fid,))
        return {"ok": True}

    # -------------------------------------------------------------- curated answers
    def curated_call(call):
        try:
            return call()
        except CuratedError as e:
            raise HTTPException(e.status, str(e))

    @app.get("/admin/v1/review")
    def review_list(status: Literal["open", "fixed", "dismissed", "all"] = "open", who: str = Depends(admin)):
        """Answers customers marked 👎, newest first, with the (masked) question, the answer and its sources."""
        db = svc().db
        db.execute("DELETE FROM review_queue WHERE ts < ?", (time.time() - svc().settings.review_retention_days * 86400,))
        where, args = ("", ()) if status == "all" else ("WHERE status=?", (status,))
        rows = db.all(f"SELECT * FROM review_queue {where} ORDER BY ts DESC LIMIT 200", args)
        counts = {r["status"]: r["n"] for r in db.all("SELECT status, COUNT(*) n FROM review_queue GROUP BY status")}
        return {"items": [dict(r) | {"citations": json.loads(r["citations"] or "[]")} for r in rows], "counts": counts}

    @app.post("/admin/v1/review/{rid}")
    def review_resolve(rid: int, body: ReviewIn, who: str = Depends(admin)):
        n = svc().db.execute("UPDATE review_queue SET status=?, resolved_by=?, resolved_at=?, note=? WHERE id=?",
                             (body.status, who, time.time(), body.note, rid)).rowcount
        if not n:
            raise HTTPException(404, "No such review item")
        return {"ok": True}

    @app.get("/admin/v1/curated")
    def curated_list(who: str = Depends(admin)):
        """Approved wording for common questions: pending, approved, stale (a source page changed) or retired."""
        return {"answers": svc().curated.list(), "you": who, "needs_second_admin": svc().curated.require_approval}

    @app.post("/admin/v1/curated")
    def curated_propose(body: CuratedIn, who: str = Depends(admin)):
        cid = curated_call(lambda: svc().curated.propose(who, body.question, body.answers, body.sources,
                                                         body.phrasings, body.note))
        if not svc().curated.require_approval:  # a single admin approves on proposing; a refused answer is not kept
            try:
                svc().curated.approve(cid, who)
            except CuratedError as e:
                svc().db.execute("DELETE FROM curated_answers WHERE id=? AND status='pending'", (cid,))
                raise HTTPException(e.status, str(e))
        return {"id": cid}

    @app.post("/admin/v1/curated/{cid}/approve")
    def curated_approve(cid: int, who: str = Depends(admin)):
        curated_call(lambda: svc().curated.approve(cid, who))
        return {"ok": True}

    @app.post("/admin/v1/curated/{cid}/retire")
    def curated_retire(cid: int, who: str = Depends(admin)):
        curated_call(lambda: svc().curated.retire(cid, who))
        return {"ok": True}

    @app.post("/admin/v1/conflicts/{cid}/resolve", dependencies=[Depends(admin)])
    def resolve_conflict(cid: int):
        svc().db.execute("UPDATE conflicts SET status='resolved' WHERE id=?", (cid,))
        return {"ok": True}

    @app.get("/admin/v1/versions", dependencies=[Depends(admin)])
    def versions():
        return {"versions": svc().db.all("SELECT * FROM index_versions ORDER BY id DESC LIMIT 20")}

    @app.post("/admin/v1/rollback", dependencies=[Depends(admin)])
    def rollback():
        try:
            return {"live": svc().store.rollback()}
        except ValueError as e:
            raise HTTPException(409, str(e))

    @app.post("/admin/v1/import", dependencies=[Depends(admin)])
    def import_pages(body: ImportIn):
        p = Path(body.path).expanduser()
        if not p.is_dir():
            raise HTTPException(400, "path must be a directory on the server")
        run_id = svc().pipeline.import_dir(p)
        return {"run": svc().db.one("SELECT * FROM crawl_runs WHERE id=?", (run_id,))}

    @app.get("/admin/v1/metrics", dependencies=[Depends(admin)])
    def ops_metrics(hours: int = Query(default=24, ge=1, le=24 * 30)):
        """Traffic, latency, outcome, error and feedback figures for the operations dashboard."""
        return ops.metrics(svc().db, hours)

    @app.get("/admin/v1/gaps", dependencies=[Depends(admin)])
    def ops_gaps(days: int = Query(default=30, ge=1, le=365)):
        """Questions the website could not answer, grouped by their (masked) keywords."""
        return {"days": days, "retention_days": settings.gap_retention_days, "gaps": ops.content_gaps(svc().db, days)}

    @app.post("/admin/v1/gaps/handled")
    def gap_handled(body: GapIn, me: str = Depends(admin)):
        svc().db.execute("INSERT OR REPLACE INTO gap_reviews (subject, status, admin, ts) VALUES (?, 'handled', ?, ?)",
                         (body.subject, me, time.time()))
        return {"ok": True}

    @app.get("/metrics", dependencies=[Depends(admin)])
    def prometheus_metrics():
        """Prometheus text format (scrape with the admin token as a bearer token)."""
        return Response(ops.prometheus(svc().db), media_type="text/plain; version=0.0.4")

    @app.get("/admin/v1/whoami")
    def whoami(me: str = Depends(admin)):
        f = svc().config
        return {"admin": me, "approval_required": f.require_approval, "admins": len(svc().admins)}

    @app.get("/admin/v1/config")
    def get_config(me: str = Depends(admin)):
        f = svc().config
        return {"versions": f.versions(), "approval_required": f.require_approval, "you": me}

    @app.put("/admin/v1/config")
    def put_config(cfg: ConfigIn, me: str = Depends(admin)):
        """Propose a config change. It waits for a second admin's approval, then goes to a share of
        visitors (canary) before it is promoted to everyone."""
        pct = cfg.canary_percent or settings.config_canary_percent
        return flow(lambda: svc().config.propose(me, cfg.body, cfg.note, pct))

    @app.post("/admin/v1/config/{vid}/approve")
    def approve_config(vid: int, me: str = Depends(admin)):
        return flow(lambda: svc().config.approve(vid, me))

    @app.post("/admin/v1/config/{vid}/reject")
    def reject_config(vid: int, me: str = Depends(admin)):
        return flow(lambda: svc().config.reject(vid, me))

    @app.post("/admin/v1/config/{vid}/promote")
    def promote_config(vid: int, me: str = Depends(admin)):
        return flow(lambda: svc().config.promote(vid, me))

    @app.post("/admin/v1/config/rollback")
    def rollback_config(me: str = Depends(admin)):
        """Withdraw a running canary; with none running, return live to the previous version."""
        return flow(lambda: svc().config.rollback(me))

    @app.get("/v1/config")
    def public_config(client: str = Depends(public_client),
                      x_saathi_visitor: str | None = Header(default=None, max_length=64)):
        """Widget branding: the canary version for its share of visitors, otherwise live."""
        vid, body = svc().config.for_visitor(x_saathi_visitor)
        return {"version": API_VERSION, "config_version": vid} | body

    @app.get("/v1/about")
    def about():
        """What the demo page shows: how many pages are indexed, from which site, and how fresh they are."""
        db = svc().db
        rows = db.all("SELECT url, last_fetched FROM pages WHERE status='ok'")
        hosts = Counter(re.sub(r"^https?://(www\.)?", "", r["url"]).split("/")[0] for r in rows)
        fetched = [r["last_fetched"] for r in rows if r["last_fetched"]]
        return {"pages": len(rows), "source": hosts.most_common(1)[0][0] if hosts else None,
                "updated": max(fetched) if fetched else None, "index_version": db.live_version(),
                "languages": ["English", "हिन्दी", "Hinglish"]}

    # ------------------------------------------------------------------ static
    @app.get("/widget/v1/widget.js")
    def widget_js(request: Request):
        body, gz, etag = widget_bundle()
        headers = {"Cache-Control": "public, max-age=300", "ETag": etag, "Vary": "Accept-Encoding"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(gz, media_type="application/javascript", headers=headers | {"Content-Encoding": "gzip"})
        return Response(body, media_type="application/javascript", headers=headers)

    @app.get("/admin")
    def admin_page():
        return FileResponse(STATIC / "admin.html")

    @app.get("/")
    def demo_page():
        return FileResponse(STATIC / "demo.html")

    @app.middleware("http")
    async def record_problems(request: Request, call_next):
        """Count server errors and rate-limit refusals for the dashboard (path and status only)."""
        try:
            response = await call_next(request)
        except Exception:
            _record_event(request.url.path, 500)
            raise
        if response.status_code >= 500 or response.status_code == 429:
            _record_event(request.url.path, response.status_code)
        return response

    def _record_event(path: str, status: int) -> None:
        try:
            svc().db.execute("INSERT INTO api_events (ts, path, status) VALUES (?, ?, ?)", (time.time(), path[:100], status))
        except Exception:  # never let bookkeeping turn into another error
            log.warning("could not record api event", exc_info=True)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)

    return app
