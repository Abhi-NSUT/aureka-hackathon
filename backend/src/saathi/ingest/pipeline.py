"""Crawl / import pipeline.

discover (sitemaps) -> policy filter -> priority order -> fetch (robots, conditional GET)
-> extract (separate worker processes) -> dedup -> change detection -> build a new index version
-> fact + conflict scan -> smoke test -> go live.
A failed or suspicious build never replaces the live index.

Downloads and extraction overlap: download workers hand each fetched page to an extraction pool
and move straight on to the next URL. Progress (phase, pages done / total, counters) is written to
the crawl_runs row about once a second so the admin console can show it from any server worker."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import multiprocessing
import os
import re
import time
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import asdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from ..config import Settings
from ..db import DB
from ..index.store import IndexStore
from .chunker import chunk_sections
from .extract import extract_markdown, Block, ExtractedPage, Section, extract_html, extract_pdf
from .facts import extract_facts, find_conflicts
from .freshness import scan_page
from .fetcher import Fetcher
from .sitemap import UrlPolicy, normalize_url, parse_sitemap

log = logging.getLogger("saathi.ingest")

SMOKE_QUERIES = ["account", "interest rate", "charges"]
PROGRESS_EVERY_S = 1.0


def extract_document(body: bytes, content_type: str, url: str) -> ExtractedPage | None:
    """Parse one fetched document. Top-level so it can run in a worker process.
    Returns None for content types we don't index."""
    if content_type == "application/pdf" or url.lower().endswith(".pdf"):
        return extract_pdf(body, title_hint=url.rsplit("/", 1)[-1])
    if "html" in content_type or not content_type:
        return extract_html(body)
    return None


def prioritize(targets: dict[str, str | None], patterns: list[str]) -> list[tuple[str, str | None]]:
    """Order URLs so the pages customers ask about most (rates, charges, KYC, products) are
    refreshed first. Within a group, pages with a newer sitemap lastmod come first."""
    regs = [re.compile(p, re.I) for p in patterns]

    def rank(url: str) -> int:
        path = urlsplit(url).path
        return next((i for i, r in enumerate(regs) if r.search(path)), len(regs))

    items = sorted(targets.items(), key=lambda kv: kv[1] or "", reverse=True)  # newest lastmod first
    items.sort(key=lambda kv: rank(kv[0]))  # stable: keeps lastmod order inside each group
    return items


class CrawlPipeline:
    def __init__(self, settings: Settings, db: DB, store: IndexStore, transport=None):
        self.s = settings
        self.db = db
        self.store = store
        self.policy = UrlPolicy(settings.allowed_hosts, settings.exclude_patterns)
        self.transport = transport  # injectable for tests
        self.running: int | None = None
        self._last_flush = 0.0

    def _n_extract_workers(self) -> int:
        return self.s.extract_workers or min(4, os.cpu_count() or 1)

    def _extract_pool(self) -> Executor | None:
        n = self._n_extract_workers()
        if n <= 1:
            return None  # extraction runs in a background thread instead
        # spawn, not fork: forking a process that has threads running is unsafe
        return ProcessPoolExecutor(max_workers=n, mp_context=multiprocessing.get_context("spawn"))

    # ------------------------------------------------------------------ helpers
    def _new_run(self, trigger: str, mode: str) -> int:
        cur = self.db.execute(
            "INSERT INTO crawl_runs (trigger, mode, started_at, status) VALUES (?, ?, ?, 'running')",
            (trigger, mode, time.time()),
        )
        return cur.lastrowid

    def _err(self, run_id: int, url: str, kind: str, detail: str) -> None:
        self.db.execute("INSERT INTO crawl_errors (run_id, url, kind, detail) VALUES (?, ?, ?, ?)",
                        (run_id, url, kind, detail[:500]))

    def _progress(self, run_id: int, phase: str, stats: dict, force: bool = False) -> None:
        """Write live progress to the run row, at most about once a second unless forced."""
        now = time.monotonic()
        if not force and now - self._last_flush < PROGRESS_EVERY_S:
            return
        self._last_flush = now
        self.db.execute(
            """UPDATE crawl_runs SET phase=?, processed=?, discovered=?, fetched=?, changed=?, unchanged=?,
               duplicates=?, blocked=?, failed=?, updated_at=? WHERE id=?""",
            (phase, stats.get("processed", 0), stats["discovered"], stats["fetched"], stats["changed"],
             stats["unchanged"], stats["duplicates"], stats["blocked"], stats["failed"], time.time(), run_id),
        )

    def _finish(self, run_id: int, status: str, stats: dict, version: int | None, message: str = "") -> None:
        self.db.execute(
            """UPDATE crawl_runs SET finished_at=?, status=?, discovered=?, fetched=?, changed=?, unchanged=?,
               duplicates=?, removed=?, blocked=?, failed=?, index_version=?, message=?, phase='done',
               processed=?, updated_at=? WHERE id=?""",
            (time.time(), status, stats["discovered"], stats["fetched"], stats["changed"], stats["unchanged"],
             stats["duplicates"], stats["removed"], stats["blocked"], stats["failed"], version, message,
             stats.get("processed", stats["discovered"]), time.time(), run_id),
        )

    def _upsert_page(self, url: str, page: ExtractedPage, source: str, etag=None, last_modified=None,
                     lastmod_sitemap=None) -> str:
        """Returns 'changed', 'unchanged' or 'duplicate'."""
        now = time.time()
        h = page.content_hash
        dup = self.db.one("SELECT url FROM pages WHERE content_hash=? AND url!=? AND status='ok'", (h, url))
        replaced = False
        if dup:
            # Keep one copy, chosen by URL (shortest, then alphabetical) so the result doesn't depend
            # on which copy finished extracting first.
            if (len(dup["url"]), dup["url"]) <= (len(url), url):
                self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (url, dup["url"]))
                return "duplicate"
            with self.db.tx() as c:  # the new URL is the better one: demote the stored copy to an alias
                c.execute("DELETE FROM pages WHERE url=?", (dup["url"],))
                c.execute("UPDATE url_aliases SET url=? WHERE url=?", (url, dup["url"]))
                c.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (dup["url"], url))
            replaced = True
        old = self.db.one("SELECT content_hash, first_seen FROM pages WHERE url=?", (url,))
        changed = not old or old["content_hash"] != h
        sections_json = json.dumps([{"heading": s.heading, "blocks": [asdict(b) for b in s.blocks]} for s in page.sections])
        self.db.execute(
            """INSERT INTO pages (url, title, text, sections_json, content_hash, etag, last_modified, lastmod_sitemap,
                                  lang, source, status, first_seen, last_fetched, last_changed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ok', ?, ?, ?)
               ON CONFLICT(url) DO UPDATE SET title=excluded.title, text=excluded.text,
                  sections_json=excluded.sections_json, content_hash=excluded.content_hash, etag=excluded.etag,
                  last_modified=excluded.last_modified, lastmod_sitemap=excluded.lastmod_sitemap,
                  lang=excluded.lang, source=excluded.source, status='ok', last_fetched=excluded.last_fetched,
                  last_changed=CASE WHEN pages.content_hash=excluded.content_hash THEN pages.last_changed
                                    ELSE excluded.last_changed END""",
            (url, page.title, page.text, sections_json, h, etag, last_modified, lastmod_sitemap, page.lang, source,
             old["first_seen"] if old else now, now, now),
        )
        if replaced:
            return "duplicate"  # same content as before, now stored under the better URL
        return "changed" if changed else "unchanged"

    # ------------------------------------------------------------------ discovery
    async def discover(self, fetcher: Fetcher, run_id: int) -> tuple[dict[str, str | None], bool]:
        """Returns ({url: lastmod}, complete) where complete=False if any sitemap failed."""
        seen_maps: set[str] = set()
        queue = list(self.s.sitemap_urls)
        found: dict[str, str | None] = {}
        complete = True
        any_ok = False
        while queue and len(found) < self.s.max_pages:
            sm = queue.pop(0)
            if sm in seen_maps:
                continue
            seen_maps.add(sm)
            res = await fetcher.fetch(sm)
            if res.kind != "ok":
                complete = False
                self._err(run_id, sm, res.kind, res.detail or f"HTTP {res.status}")
                continue
            any_ok = True
            pages, children = parse_sitemap(res.body.decode("utf-8", "replace"))
            queue.extend(children)
            for e in pages:
                ok, why = self.policy.allowed(e.url)
                if ok:
                    found.setdefault(normalize_url(e.url), e.lastmod)
                else:
                    self._err(run_id, e.url, "excluded", why)
        return found, complete and any_ok

    # ------------------------------------------------------------------ crawl
    async def crawl(self, trigger: str = "manual", urls: list[str] | None = None) -> int:
        mode = "urls" if urls else "full"
        run_id = self._new_run(trigger, mode)
        self.running = run_id
        stats = dict(discovered=0, fetched=0, changed=0, unchanged=0, duplicates=0, removed=0, blocked=0, failed=0,
                     processed=0)
        fetcher = Fetcher(self.s.user_agent, self.s.crawl_concurrency, self.s.crawl_delay_s,
                          self.s.request_timeout_s, transport=self.transport)
        pool: Executor | None = None
        try:
            if urls:
                targets = {normalize_url(u): None for u in urls}
                ordered = list(targets.items())  # the admin chose these: keep their order
                complete = False
            else:
                self._progress(run_id, "discovering", stats, force=True)
                targets, complete = await self.discover(fetcher, run_id)
                ordered = prioritize(targets, self.s.priority_patterns)
            stats["discovered"] = len(targets)
            if not targets:
                self._finish(run_id, "failed", stats, None,
                             "No URLs discovered (sitemap unreachable or blocked). Live index unchanged.")
                return run_id
            self._progress(run_id, "downloading", stats, force=True)

            pool = self._extract_pool()
            loop = asyncio.get_running_loop()
            extract_slots = asyncio.Semaphore(2 * self._n_extract_workers() + self.s.crawl_concurrency)  # bounds memory held
            extract_tasks: list[asyncio.Task] = []
            seen_final: set[str] = set()
            queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue()
            for item in ordered:
                queue.put_nowait(item)

            def done_one() -> None:
                stats["processed"] += 1
                self._progress(run_id, "downloading", stats)

            async def extract_one(url: str, final: str, res, lastmod: str | None) -> None:
                try:
                    try:
                        if pool is not None:
                            page = await loop.run_in_executor(pool, extract_document, res.body, res.content_type, final)
                        else:
                            page = await asyncio.to_thread(extract_document, res.body, res.content_type, final)
                    except Exception as e:  # malformed document
                        stats["failed"] += 1
                        self._err(run_id, url, "extract_error", repr(e))
                        return
                    if page is None:
                        self._err(run_id, url, "skipped", f"content-type {res.content_type}")
                        return
                    if page.noindex or not page.sections:
                        self._err(run_id, url, "skipped", "noindex or empty page")
                        return
                    canonical = normalize_url(page.canonical) if page.canonical else final
                    if canonical != final and self.policy.allowed(canonical)[0]:
                        self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)",
                                        (final, canonical))
                        final = canonical
                    if final in seen_final:  # e.g. a redirect and its target both listed in the sitemap
                        stats["duplicates"] += 1
                        return
                    seen_final.add(final)
                    outcome = self._upsert_page(final, page, "crawl", res.etag, res.last_modified, lastmod)
                    stats[{"changed": "changed", "unchanged": "unchanged", "duplicate": "duplicates"}[outcome]] += 1
                finally:
                    extract_slots.release()
                    done_one()

            async def fetch_one(url: str, lastmod: str | None) -> bool:
                """Download one URL. Returns True if it was handed to extraction (which then counts it)."""
                prev = self.db.one("SELECT etag, last_modified FROM pages WHERE url=? AND status='ok'", (url,))
                res = await fetcher.fetch(url, prev["etag"] if prev else None, prev["last_modified"] if prev else None)
                if res.kind == "not_modified":
                    stats["unchanged"] += 1
                    self.db.execute("UPDATE pages SET last_fetched=? WHERE url=?", (time.time(), url))
                    return False
                if res.kind != "ok":
                    stats["blocked" if res.kind == "blocked" else "failed"] += 1
                    if res.kind == "not_found":
                        self.db.execute("UPDATE pages SET status='removed' WHERE url=?", (url,))
                    self._err(run_id, url, res.kind, res.detail or f"HTTP {res.status}")
                    return False
                final = normalize_url(res.final_url or url)
                if final != url:
                    ok, why = self.policy.allowed(final)
                    if not ok:
                        self._err(run_id, url, "redirect_excluded", f"redirects to {final}: {why}")
                        return False
                    self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (url, final))
                stats["fetched"] += 1
                await extract_slots.acquire()
                extract_tasks.append(asyncio.create_task(extract_one(url, final, res, lastmod)))
                return True

            async def download_worker() -> None:
                while True:
                    try:
                        url, lastmod = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        return
                    handed_off = False
                    try:
                        handed_off = await fetch_one(url, lastmod)
                    except Exception as e:
                        stats["failed"] += 1
                        self._err(run_id, url, "error", repr(e))
                    if not handed_off:
                        done_one()

            await asyncio.gather(*(download_worker() for _ in range(max(1, self.s.crawl_concurrency))))
            await asyncio.gather(*extract_tasks)
            self._progress(run_id, "indexing", stats, force=True)

            if complete:  # only trust removals when every sitemap was read
                live_urls = {r["url"] for r in self.db.all("SELECT url FROM pages WHERE status='ok' AND source='crawl'")}
                aliases = {r["alias"]: r["url"] for r in self.db.all("SELECT alias, url FROM url_aliases")}
                reachable = {aliases.get(u, u) for u in targets}
                gone = live_urls - reachable
                for u in gone:
                    self.db.execute("UPDATE pages SET status='removed' WHERE url=?", (u,))
                stats["removed"] = len(gone)

            version, msg = self.build_version(note=f"crawl run {run_id}")
            status = "ok" if version and not (stats["failed"] or stats["blocked"]) else ("partial" if version else "failed")
            self._finish(run_id, status, stats, version, msg)
        except Exception as e:
            log.exception("crawl failed")
            self._finish(run_id, "failed", stats, None, repr(e))
        finally:
            await fetcher.close()
            if pool is not None:
                pool.shutdown(wait=False, cancel_futures=True)
            self.running = None
        return run_id

    # ------------------------------------------------------------------ import
    def import_dir(self, path: Path, base_url: str = "https://www.au.bank.in/") -> int:
        """Index pages saved by hand (browser 'Save page as'). The page URL is taken from the
        canonical link, og:url, or the browser's 'saved from url' comment."""
        import re

        run_id = self._new_run("import", "import")
        stats = dict(discovered=0, fetched=0, changed=0, unchanged=0, duplicates=0, removed=0, blocked=0, failed=0)
        files = sorted([p for p in path.rglob("*") if p.suffix.lower() in (".html", ".htm", ".pdf")])
        # Batch files from a browser session, one JSON object per line: pages {"path", "title", "html"}
        # or PDFs {"url", "title", "pdf_b64"} (title = the link text that pointed to the PDF), or PDFs already
        # converted to Markdown by a layout model {"url", "title", "markdown"}; a converted copy replaces the raw PDF.
        bundled: list[tuple[str, bytes, str, str]] = []
        converted: dict[str, tuple[str, str, str]] = {}
        for jf in sorted(path.rglob("*.jsonl")):
            for line in jf.read_text(encoding="utf-8").split("\n"):
                try:
                    rec = json.loads(line)
                    if "markdown" in rec:
                        converted[rec["url"]] = (f"{jf.name}:{rec['url']}", rec["markdown"], rec.get("title") or "")
                except (ValueError, KeyError, TypeError):
                    continue
        for jf in sorted(path.rglob("*.jsonl")):
            for line in jf.read_text(encoding="utf-8").split("\n"):  # not splitlines(): pages can hold U+2028
                try:
                    rec = json.loads(line)
                    if "markdown" in rec or rec.get("url") in converted:
                        continue
                    if "pdf_b64" in rec:
                        bundled.append((f"{jf.name}:{rec['url']}", base64.b64decode(rec["pdf_b64"]), rec["url"],
                                        rec.get("title") or ""))
                    else:
                        bundled.append((f"{jf.name}:{rec['path']}", rec["html"].encode(),
                                        base_url.rstrip("/") + rec["path"], ""))
                except (ValueError, KeyError, TypeError):
                    continue
        stats["discovered"] = len(files) + len(bundled) + len(converted)
        bundled += [(name, b"\0md\0" + md.encode(), url, title) for url, (name, md, title) in converted.items()]
        for name, raw, page_url, pdf_title in bundled:
            try:
                if raw[:4] == b"\0md\0":
                    page = extract_markdown(raw[4:].decode(), title=pdf_title)
                elif raw[:5] == b"%PDF-":
                    page = extract_pdf(raw, title_hint=page_url.rsplit("/", 1)[-1], title=pdf_title)
                elif page_url.lower().endswith(".pdf"):
                    self._err(run_id, name, "skipped", "not a PDF (probably an error page)")
                    continue
                else:
                    page = extract_html(raw)
                url = normalize_url(page.canonical or page_url)
                if not page.sections:
                    self._err(run_id, name, "skipped", "empty page")
                    continue
                stats["fetched"] += 1
                outcome = self._upsert_page(url, page, "import")
                stats[{"changed": "changed", "unchanged": "unchanged", "duplicate": "duplicates"}[outcome]] += 1
            except Exception as e:
                stats["failed"] += 1
                self._err(run_id, name, "extract_error", repr(e))
        for f in files:
            try:
                raw = f.read_bytes()
                if f.suffix.lower() == ".pdf":
                    page = extract_pdf(raw, title_hint=f.stem)
                    url = base_url.rstrip("/") + "/" + f.name
                else:
                    page = extract_html(raw)
                    m = re.search(rb"saved from url=\(\d+\)(\S+)", raw[:2000])
                    url = page.canonical or (m.group(1).decode() if m else base_url.rstrip("/") + "/" + f.stem)
                url = normalize_url(url)
                if not page.sections:
                    self._err(run_id, str(f), "skipped", "empty page")
                    continue
                stats["fetched"] += 1
                outcome = self._upsert_page(url, page, "import")
                stats[{"changed": "changed", "unchanged": "unchanged", "duplicate": "duplicates"}[outcome]] += 1
            except Exception as e:
                stats["failed"] += 1
                self._err(run_id, str(f), "extract_error", repr(e))
        version, msg = self.build_version(note=f"import run {run_id}")
        self._finish(run_id, "ok" if version and not stats["failed"] else ("partial" if version else "failed"),
                     stats, version, msg)
        return run_id

    # ------------------------------------------------------------------ index build
    def build_version(self, note: str = "") -> tuple[int | None, str]:
        rows = self.db.all("SELECT url, title, sections_json, text FROM pages WHERE status='ok'")
        chunks = []
        all_facts = []
        stale = []
        today = date.today()
        for r in rows:
            secs = [Section(s["heading"], [Block(**b) for b in s["blocks"]]) for s in json.loads(r["sections_json"])]
            page_chunks = chunk_sections(r["url"], r["title"], secs, self.s.chunk_words, self.s.chunk_overlap_words)
            for i, c in enumerate(page_chunks):
                c.ord = i
            chunks.extend(page_chunks)
            all_facts.extend(extract_facts(r["url"], r["title"], r["text"]))
            stale.extend(scan_page(r["url"], r["text"], today, self.s.stale_after_days))
        if not chunks:
            return None, "No content to index. Live index unchanged."
        vid = self.store.build(chunks, len(rows), note)

        # smoke test before going live
        idx = self.store.load(vid)
        prev = self.db.one("SELECT n_chunks FROM index_versions WHERE status='live' ORDER BY id DESC LIMIT 1")
        problems = []
        if prev and len(chunks) < 0.5 * prev["n_chunks"]:
            problems.append(f"chunk count fell from {prev['n_chunks']} to {len(chunks)}")
        if not any(idx.search(q, k=1) for q in SMOKE_QUERIES):
            problems.append("smoke-test queries returned nothing")
        if problems:
            self.store.mark_failed(vid, "; ".join(problems))
            return None, "New index failed checks (" + "; ".join(problems) + "). Live index unchanged."

        with self.db.tx() as c:
            c.executemany("INSERT INTO facts (version_id, url, subject, attribute, value) VALUES (?, ?, ?, ?, ?)",
                          [(vid, f.url, f.subject, f.attribute, f.value) for f in all_facts])
            # a flag an admin already reviewed stays reviewed while the page still says the same thing
            reviewed = {(r["url"], r["evidence"]) for r in c.execute(
                "SELECT url, evidence FROM stale_flags WHERE status='reviewed'").fetchall()}
            c.executemany(
                "INSERT INTO stale_flags (version_id, url, kind, found_date, evidence, status) VALUES (?, ?, ?, ?, ?, ?)",
                [(vid, f.url, f.kind, f.when.isoformat(), f.evidence,
                  "reviewed" if (f.url, f.evidence) in reviewed else "open") for f in stale])
            for conf in find_conflicts(all_facts):
                c.execute(
                    "INSERT INTO conflicts (version_id, subject, attribute, detail_json, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
                    (vid, conf["subject"], conf["attribute"], json.dumps(conf), time.time()),
                )
        self.store.promote(vid)
        return vid, f"Index v{vid} live: {len(rows)} pages, {len(chunks)} chunks."
