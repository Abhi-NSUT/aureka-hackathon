"""Versioned hybrid index: BM25 keyword search + vector search, fused with reciprocal rank
fusion. Each crawl builds a new version beside the live one; going live (or rolling back) is a
pointer swap in the index_versions table."""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from ..db import DB
from ..ingest.chunker import Chunk, chunk_context
from ..lang import GLOSSARY, normalize_query, stem, tokenize
from .embeddings import Embedder


@dataclass
class Hit:
    chunk: Chunk
    score: float       # fused score
    bm25: float        # normalised 0..1 within the query
    cosine: float      # raw cosine similarity
    coverage: float    # share of query terms present in the chunk


def _doc_tokens(text: str) -> list[str]:
    out = []
    for t in tokenize(text):
        out.extend(stem(x) for x in GLOSSARY.get(t, t).split())
    return out


FIGURE_RX = re.compile(r"\d\s*%|₹\s?\d|\brs\.?\s?\d|\binr\s?\d|\b\d[\d,]*(\.\d+)?\s*(lakh|crore|days?|months?|years?)\b|"
                       r"\b(nil|free|waived)\b", re.I)
FINE_PRINT_RX = re.compile(r"\b(terms|conditions|disclaimer|t&c|tnc)\b", re.I)


class HybridIndex:
    def __init__(self, version_id: int, chunks: list[Chunk], vectors: np.ndarray, embedder: Embedder):
        self.version_id = version_id
        self.chunks = chunks
        self.vectors = vectors
        self.embedder = embedder
        self.doc_tokens = [_doc_tokens(chunk_context(c)) for c in chunks]
        self.vocab = {t for toks in self.doc_tokens for t in toks if t.isalpha()}
        self.bm25 = BM25Okapi(self.doc_tokens) if chunks else None
        self.token_sets = [set(t) for t in self.doc_tokens]
        self.idf: dict[str, float] = dict(self.bm25.idf) if self.bm25 else {}
        # page title + URL words: a page named "Savings Account Interest Rates" should beat a long page
        # that merely repeats those words
        self.title_sets = [set(_doc_tokens(c.title + " " + c.url.rsplit("/", 1)[-1].replace("-", " "))) for c in chunks]
        self.fine_print = np.array([bool(FINE_PRINT_RX.search(c.section or "")) for c in chunks]) if chunks else np.zeros(0, bool)
        # Lines that state a figure (table rows, "label: value" lines), each searchable on its own with its page
        # title, so a fee row deep inside a long PDF can be found directly.
        self.rows: list[tuple[int, str]] = []
        seen = set()
        for ci, c in enumerate(chunks):
            for line in c.text.split("\n"):
                line = line.strip()
                if not FIGURE_RX.search(line) or len(line.split()) > 40 or (c.url, line) in seen:
                    continue
                if " | " in line or ":" in line or len(line.split()) <= 25:
                    seen.add((c.url, line))
                    self.rows.append((ci, line))
        self.row_tokens = [_doc_tokens(f"{line} {chunks[ci].title}") for ci, line in self.rows]
        self.row_bm25 = BM25Okapi(self.row_tokens) if self.rows else None

    def search_rows(self, query: str, k: int = 8) -> list[tuple[float, int, str]]:
        """Figure-bearing lines for a question: (share of query words in the line or its page title, chunk, line)."""
        if not self.row_bm25:
            return []
        q = [t for t in normalize_query(query, self.vocab) if t.isalpha()]
        if not q:
            return []
        scores = self.row_bm25.get_scores(q)
        out = []
        for i in np.argsort(-scores)[:k]:
            if scores[i] <= 0:
                break
            toks = set(self.row_tokens[i])
            out.append((sum(t in toks for t in set(q)) / len(set(q)), self.rows[i][0], self.rows[i][1]))
        return out

    def search(self, query: str, k: int = 6, extra_terms: list[str] | None = None) -> list[Hit]:
        if not self.chunks:
            return []
        q_tokens = normalize_query(query, self.vocab) + (extra_terms or [])
        n = len(self.chunks)
        bm = self.bm25.get_scores(q_tokens) if q_tokens else np.zeros(n)
        bm_max = float(bm.max()) if len(bm) and bm.max() > 0 else 1.0
        qv = self.embedder.embed([" ".join(q_tokens) or query], kind="query")[0]
        cos = self.vectors @ qv
        rank_bm = np.argsort(-bm)
        rank_cos = np.argsort(-cos)
        fused = np.zeros(n)
        for ranks in (rank_bm, rank_cos):
            for r, idx in enumerate(ranks[:50]):
                fused[idx] += 1.0 / (60 + r)
        q_title = {t for t in q_tokens if t.isalpha() and len(t) > 2}
        if q_title:
            wt = {t: self.idf.get(t, 1.0) for t in q_title}
            total = sum(wt.values()) or 1.0
            title_cov = np.array([sum(wt[t] for t in q_title & ts) / total for ts in self.title_sets])
            # third ranking: pages whose title matches best (ties broken by text relevance) join the shortlist
            rank_title = [i for i in np.lexsort((-bm, -title_cov)) if title_cov[i] >= 0.5][:20]
            for r, idx in enumerate(rank_title):
                fused[idx] += 0.6 / (60 + r)
        if not FINE_PRINT_RX.search(query):
            fused[self.fine_print] *= 0.8  # terms and disclaimers only when asked for
        top = np.argsort(-fused)[:k]
        q_set = {t for t in q_tokens if t.isalpha() or any(ch.isdigit() for ch in t)}
        hits = []
        for idx in top:
            if fused[idx] <= 0:
                continue
            cov = len(q_set & self.token_sets[idx]) / len(q_set) if q_set else 0.0
            hits.append(Hit(self.chunks[idx], float(fused[idx]), float(bm[idx] / bm_max), float(cos[idx]), cov))
        return hits


class IndexStore:
    """Builds, persists and loads index versions. Embeddings are cached by text hash, so a
    refresh only embeds chunks whose text actually changed."""

    def __init__(self, db: DB, embedder: Embedder):
        self.db = db
        self.embedder = embedder
        self._live: HybridIndex | None = None
        self._lock = threading.Lock()

    def _embed_cached(self, texts: list[str]) -> np.ndarray:
        keys = [f"{self.embedder.name}:{hashlib.sha1(t.encode()).hexdigest()}" for t in texts]
        found: dict[str, np.ndarray] = {}
        for i in range(0, len(keys), 500):
            batch = keys[i:i + 500]
            rows = self.db.all(f"SELECT key, vec FROM emb_cache WHERE key IN ({','.join('?' * len(batch))})", tuple(batch))
            for r in rows:
                found[r["key"]] = np.frombuffer(r["vec"], dtype=np.float32)
        missing = [i for i, k in enumerate(keys) if k not in found]
        if missing:
            vecs = self.embedder.embed([texts[i] for i in missing])
            with self.db.tx() as c:
                for i, v in zip(missing, vecs):
                    v = np.asarray(v, dtype=np.float32)
                    found[keys[i]] = v
                    c.execute("INSERT OR REPLACE INTO emb_cache (key, vec) VALUES (?, ?)", (keys[i], v.tobytes()))
        dim = self.embedder.dim
        return np.vstack([found[k] for k in keys]) if keys else np.zeros((0, dim), dtype=np.float32)

    def build(self, chunks: list[Chunk], n_pages: int, note: str = "") -> int:
        import time

        cur = self.db.execute(
            "INSERT INTO index_versions (created_at, status, n_pages, n_chunks, note) VALUES (?, 'building', ?, ?, ?)",
            (time.time(), n_pages, len(chunks), note),
        )
        vid = cur.lastrowid
        self._embed_cached([chunk_context(c) for c in chunks])  # warm cache
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO chunks (id, version_id, url, title, section, text, ord) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(ch.id, vid, ch.url, ch.title, ch.section, ch.text, ch.ord) for ch in chunks],
            )
        return vid

    def load(self, version_id: int) -> HybridIndex:
        rows = self.db.all("SELECT * FROM chunks WHERE version_id=? ORDER BY url, ord", (version_id,))
        chunks = [Chunk(r["id"], r["url"], r["title"], r["section"], r["text"], r["ord"]) for r in rows]
        vectors = self._embed_cached([chunk_context(c) for c in chunks])
        return HybridIndex(version_id, chunks, vectors, self.embedder)

    def promote(self, version_id: int) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE index_versions SET status='retired' WHERE status='previous'")
            c.execute("UPDATE index_versions SET status='previous' WHERE status='live'")
            c.execute("UPDATE index_versions SET status='live' WHERE id=?", (version_id,))
        with self._lock:
            self._live = None

    def mark_failed(self, version_id: int, note: str) -> None:
        self.db.execute("UPDATE index_versions SET status='failed', note=? WHERE id=?", (note, version_id))

    def rollback(self) -> int:
        prev = self.db.one("SELECT id FROM index_versions WHERE status='previous' ORDER BY id DESC LIMIT 1")
        if not prev:
            raise ValueError("no previous index version to roll back to")
        with self.db.tx() as c:
            c.execute("UPDATE index_versions SET status='retired' WHERE status='live'")
            c.execute("UPDATE index_versions SET status='live' WHERE id=?", (prev["id"],))
        with self._lock:
            self._live = None
        return prev["id"]

    def live(self) -> HybridIndex | None:
        with self._lock:
            vid = self.db.live_version()
            if vid is None:
                return None
            if self._live is None or self._live.version_id != vid:
                self._live = self.load(vid)
            return self._live
