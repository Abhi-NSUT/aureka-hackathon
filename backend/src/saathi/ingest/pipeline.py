"""Crawl / import pipeline.

discover (sitemaps) -> policy filter -> fetch (robots, conditional GET) -> extract -> dedup
-> change detection -> build a new index version -> fact + conflict scan -> smoke test -> go live.
A failed or suspicious build never replaces the live index."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import asdict
from pathlib import Path

from ..config import Settings
from ..db import DB
from ..index.store import IndexStore
from .chunker import chunk_sections
from .extract import Block, ExtractedPage, Section, extract_html, extract_pdf
from .facts import extract_facts, find_conflicts
from .fetcher import Fetcher
from .sitemap import UrlPolicy, normalize_url, parse_sitemap

log = logging.getLogger("saathi.ingest")

SMOKE_QUERIES = ["account", "interest rate", "charges"]


class CrawlPipeline:
    def __init__(self, settings: Settings, db: DB, store: IndexStore, transport=None):
        self.s = settings
        self.db = db
        self.store = store
        self.policy = UrlPolicy(settings.allowed_hosts, settings.exclude_patterns)
        self.transport = transport  # injectable for tests
        self.running: int | None = None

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

    def _finish(self, run_id: int, status: str, stats: dict, version: int | None, message: str = "") -> None:
        self.db.execute(
            """UPDATE crawl_runs SET finished_at=?, status=?, discovered=?, fetched=?, changed=?, unchanged=?,
               duplicates=?, removed=?, blocked=?, failed=?, index_version=?, message=? WHERE id=?""",
            (time.time(), status, stats["discovered"], stats["fetched"], stats["changed"], stats["unchanged"],
             stats["duplicates"], stats["removed"], stats["blocked"], stats["failed"], version, message, run_id),
        )

    def _upsert_page(self, url: str, page: ExtractedPage, source: str, etag=None, last_modified=None,
                     lastmod_sitemap=None) -> str:
        """Returns 'changed', 'unchanged' or 'duplicate'."""
        now = time.time()
        h = page.content_hash
        dup = self.db.one("SELECT url FROM pages WHERE content_hash=? AND url!=? AND status='ok'", (h, url))
        if dup:
            self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (url, dup["url"]))
            return "duplicate"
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
        stats = dict(discovered=0, fetched=0, changed=0, unchanged=0, duplicates=0, removed=0, blocked=0, failed=0)
        fetcher = Fetcher(self.s.user_agent, self.s.crawl_concurrency, self.s.crawl_delay_s,
                          self.s.request_timeout_s, transport=self.transport)
        try:
            if urls:
                targets = {normalize_url(u): None for u in urls}
                complete = False
            else:
                targets, complete = await self.discover(fetcher, run_id)
            stats["discovered"] = len(targets)
            if not targets:
                self._finish(run_id, "failed", stats, None,
                             "No URLs discovered (sitemap unreachable or blocked). Live index unchanged.")
                return run_id

            processed: set[str] = set()

            async def one(url: str, lastmod: str | None) -> None:
                prev = self.db.one("SELECT etag, last_modified FROM pages WHERE url=? AND status='ok'", (url,))
                res = await fetcher.fetch(url, prev["etag"] if prev else None, prev["last_modified"] if prev else None)
                if res.kind == "not_modified":
                    stats["unchanged"] += 1
                    self.db.execute("UPDATE pages SET last_fetched=? WHERE url=?", (time.time(), url))
                    return
                if res.kind != "ok":
                    stats["blocked" if res.kind == "blocked" else "failed"] += 1
                    if res.kind == "not_found":
                        self.db.execute("UPDATE pages SET status='removed' WHERE url=?", (url,))
                    self._err(run_id, url, res.kind, res.detail or f"HTTP {res.status}")
                    return
                final = normalize_url(res.final_url or url)
                if final != url:
                    ok, why = self.policy.allowed(final)
                    if not ok:
                        self._err(run_id, url, "redirect_excluded", f"redirects to {final}: {why}")
                        return
                    self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (url, final))
                stats["fetched"] += 1
                try:
                    if res.content_type == "application/pdf" or final.lower().endswith(".pdf"):
                        page = extract_pdf(res.body, title_hint=final.rsplit("/", 1)[-1])
                    elif "html" in res.content_type or not res.content_type:
                        page = extract_html(res.body)
                    else:
                        self._err(run_id, url, "skipped", f"content-type {res.content_type}")
                        return
                except Exception as e:  # malformed document
                    stats["failed"] += 1
                    self._err(run_id, url, "extract_error", repr(e))
                    return
                if page.noindex or not page.sections:
                    self._err(run_id, url, "skipped", "noindex or empty page")
                    return
                canonical = normalize_url(page.canonical) if page.canonical else final
                if canonical != final and self.policy.allowed(canonical)[0]:
                    self.db.execute("INSERT OR REPLACE INTO url_aliases (alias, url) VALUES (?, ?)", (final, canonical))
                    final = canonical
                if final in processed:  # e.g. a redirect and its target both listed in the sitemap
                    stats["duplicates"] += 1
                    return
                processed.add(final)
                outcome = self._upsert_page(final, page, "crawl", res.etag, res.last_modified, lastmod)
                stats[{"changed": "changed", "unchanged": "unchanged", "duplicate": "duplicates"}[outcome]] += 1

            await asyncio.gather(*(one(u, lm) for u, lm in targets.items()))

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
        stats["discovered"] = len(files)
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
        for r in rows:
            secs = [Section(s["heading"], [Block(**b) for b in s["blocks"]]) for s in json.loads(r["sections_json"])]
            page_chunks = chunk_sections(r["url"], r["title"], secs, self.s.chunk_words, self.s.chunk_overlap_words)
            for i, c in enumerate(page_chunks):
                c.ord = i
            chunks.extend(page_chunks)
            all_facts.extend(extract_facts(r["url"], r["title"], r["text"]))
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
            for conf in find_conflicts(all_facts):
                c.execute(
                    "INSERT INTO conflicts (version_id, subject, attribute, detail_json, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
                    (vid, conf["subject"], conf["attribute"], json.dumps(conf), time.time()),
                )
        self.store.promote(vid)
        return vid, f"Index v{vid} live: {len(rows)} pages, {len(chunks)} chunks."
