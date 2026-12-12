"""SQLite storage for pages, index versions, crawl runs, conflicts, feedback and config versions."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    url            TEXT PRIMARY KEY,      -- canonical URL
    title          TEXT,
    text           TEXT,                  -- cleaned text, kept for re-chunking
    sections_json  TEXT,                  -- structured sections from the extractor
    content_hash   TEXT,
    etag           TEXT,
    last_modified  TEXT,
    lastmod_sitemap TEXT,
    lang           TEXT,
    source         TEXT DEFAULT 'crawl',  -- crawl | import
    status         TEXT DEFAULT 'ok',     -- ok | removed | blocked | error
    first_seen     REAL,
    last_fetched   REAL,
    last_changed   REAL
);
CREATE TABLE IF NOT EXISTS url_aliases (
    alias TEXT PRIMARY KEY,
    url   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS crawl_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger     TEXT,
    mode        TEXT,
    started_at  REAL,
    finished_at REAL,
    status      TEXT,          -- running | ok | partial | failed
    discovered  INTEGER DEFAULT 0,
    fetched     INTEGER DEFAULT 0,
    changed     INTEGER DEFAULT 0,
    unchanged   INTEGER DEFAULT 0,
    duplicates  INTEGER DEFAULT 0,
    removed     INTEGER DEFAULT 0,
    blocked     INTEGER DEFAULT 0,
    failed      INTEGER DEFAULT 0,
    index_version INTEGER,
    message     TEXT,
    phase       TEXT,          -- discovering | downloading | indexing | done
    processed   INTEGER DEFAULT 0,
    updated_at  REAL
);
CREATE TABLE IF NOT EXISTS crawl_errors (
    run_id INTEGER,
    url    TEXT,
    kind   TEXT,
    detail TEXT
);
CREATE TABLE IF NOT EXISTS index_versions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  REAL,
    status      TEXT,          -- building | live | previous | failed | retired
    n_pages     INTEGER,
    n_chunks    INTEGER,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
    id          TEXT,
    version_id  INTEGER,
    url         TEXT,
    title       TEXT,
    section     TEXT,
    text        TEXT,
    ord         INTEGER,
    PRIMARY KEY (id, version_id)
);
CREATE TABLE IF NOT EXISTS facts (
    version_id INTEGER,
    url        TEXT,
    subject    TEXT,
    attribute  TEXT,
    value      TEXT
);
CREATE TABLE IF NOT EXISTS conflicts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id  INTEGER,
    subject     TEXT,
    attribute   TEXT,
    detail_json TEXT,
    status      TEXT DEFAULT 'open',
    created_at  REAL
);
CREATE TABLE IF NOT EXISTS stale_flags (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id  INTEGER,
    url         TEXT,
    kind        TEXT,          -- expired | old | old_fy
    found_date  TEXT,          -- ISO date stated on the page
    evidence    TEXT,
    status      TEXT DEFAULT 'open'  -- open | reviewed
);
CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         REAL,
    session    TEXT,
    message_id TEXT,
    rating     INTEGER,
    reason     TEXT
);
-- The last hour of answers (question already masked), so a thumbs-down can be reviewed with its question and
-- answer. Rows older than the review window are deleted; nothing else keeps message text.
CREATE TABLE IF NOT EXISTS recent_answers (
    id          TEXT PRIMARY KEY,
    ts          REAL NOT NULL,
    lang        TEXT,
    outcome     TEXT,
    question    TEXT,
    answer      TEXT,
    citations   TEXT
);
CREATE INDEX IF NOT EXISTS recent_answers_ts ON recent_answers(ts);
-- Answers customers marked 👎, for the team to fix (curated answer, content fix) or dismiss.
CREATE TABLE IF NOT EXISTS review_queue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          REAL NOT NULL,
    message_id  TEXT UNIQUE,
    lang        TEXT,
    outcome     TEXT,
    question    TEXT,
    answer      TEXT,
    citations   TEXT,
    reason      TEXT,
    status      TEXT DEFAULT 'open',   -- open | fixed | dismissed
    resolved_by TEXT,
    resolved_at REAL,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS chat_log (
    ts          REAL,
    session     TEXT,          -- hashed
    lang        TEXT,
    intent      TEXT,
    outcome     TEXT,          -- answered | not_found | routed | refused | blocked
    confidence  REAL,
    latency_ms  INTEGER,
    n_citations INTEGER,
    answer_id   TEXT,          -- joins feedback.message_id; no message text is stored
    cached      INTEGER DEFAULT 0
);
-- Answers to first-turn questions, keyed by a hash of (index version, language, masked wording).
CREATE TABLE IF NOT EXISTS answer_cache (
    key         TEXT PRIMARY KEY,
    version_id  INTEGER,
    body        TEXT,
    created_at  REAL,
    hits        INTEGER DEFAULT 0,
    guard       TEXT,          -- semantic cache: language, question type, products, numbers, negation
    vec         BLOB           -- semantic cache: the question's vector (float32)
);
-- Questions the website could not answer, kept only as masked search keywords (no message text),
-- so admins can see which content is missing. Purged after gap_retention_days.
CREATE TABLE IF NOT EXISTS content_gaps (
    ts       REAL,
    lang     TEXT,
    outcome  TEXT,             -- not_found | partial
    subject  TEXT,             -- what is missing: words the website never uses ("education"), else the first keywords
    keywords TEXT              -- the question's keywords, e.g. "education loan interest rate"
);
CREATE INDEX IF NOT EXISTS content_gaps_ts ON content_gaps(ts);
CREATE INDEX IF NOT EXISTS chat_log_ts ON chat_log(ts);
CREATE TABLE IF NOT EXISTS gap_reviews (
    subject  TEXT PRIMARY KEY,
    status   TEXT,             -- handled
    admin    TEXT,
    ts       REAL
);
-- Server errors and rate-limit refusals, for the operations dashboard (path and status only).
CREATE TABLE IF NOT EXISTS api_events (
    ts       REAL,
    path     TEXT,
    status   INTEGER
);
CREATE INDEX IF NOT EXISTS api_events_ts ON api_events(ts);
CREATE TABLE IF NOT EXISTS emb_cache (
    key TEXT PRIMARY KEY,           -- embedder name + text hash
    vec BLOB
);
CREATE TABLE IF NOT EXISTS config_versions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL,
    author     TEXT,
    status     TEXT,           -- pending | canary | live | previous | retired | rejected | superseded | rolled_back
    body_json  TEXT,
    note       TEXT
);

-- Approved answers for common questions, served before search (see answer/curated.py).
CREATE TABLE IF NOT EXISTS curated_answers (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    question       TEXT NOT NULL,
    phrasings_json TEXT,           -- other wordings of the same question
    answers_json   TEXT NOT NULL,  -- {"en": ..., "hi": ..., "hinglish": ...}
    sources_json   TEXT NOT NULL,  -- page URLs the answer comes from
    status         TEXT,           -- pending | approved | stale | retired
    proposed_by    TEXT,
    approved_by    TEXT,
    approved_at    REAL,
    fingerprint    TEXT,           -- hash of the source pages' text at approval
    served         INTEGER DEFAULT 0,
    note           TEXT,
    created_at     REAL
);

-- Conversation memory for follow-up questions, shared by all server processes.
-- sid is a hash of the widget's session id; turns hold already-masked questions. Expired rows are purged.
CREATE TABLE IF NOT EXISTS chat_sessions (
    sid         TEXT PRIMARY KEY,
    turns       TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_sessions_updated ON chat_sessions(updated_at);

-- Rate-limit token buckets shared by all server processes; key is a hash of publishable key + client IP.
CREATE TABLE IF NOT EXISTS rate_buckets (
    key         TEXT PRIMARY KEY,
    tokens      REAL NOT NULL,
    updated_at  REAL NOT NULL
);
"""


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")  # several server processes share this file
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after a database was first created."""
        have = {r[1] for r in self._conn.execute("PRAGMA table_info(crawl_runs)")}
        for col, decl in (("phase", "TEXT"), ("processed", "INTEGER DEFAULT 0"), ("updated_at", "REAL")):
            if col not in have:
                self._conn.execute(f"ALTER TABLE crawl_runs ADD COLUMN {col} {decl}")
        have = {r[1] for r in self._conn.execute("PRAGMA table_info(chat_log)")}
        for col, decl in (("answer_id", "TEXT"), ("cached", "INTEGER DEFAULT 0")):
            if col not in have:
                self._conn.execute(f"ALTER TABLE chat_log ADD COLUMN {col} {decl}")
        have = {r[1] for r in self._conn.execute("PRAGMA table_info(answer_cache)")}
        for col, decl in (("guard", "TEXT"), ("vec", "BLOB")):
            if col not in have:
                self._conn.execute(f"ALTER TABLE answer_cache ADD COLUMN {col} {decl}")
        have = {r[1] for r in self._conn.execute("PRAGMA table_info(config_versions)")}
        for col, decl in (("canary_percent", "INTEGER DEFAULT 100"), ("approved_by", "TEXT"), ("approved_at", "REAL"),
                          ("promoted_by", "TEXT"), ("promoted_at", "REAL"), ("served", "INTEGER DEFAULT 0")):
            if col not in have:
                self._conn.execute(f"ALTER TABLE config_versions ADD COLUMN {col} {decl}")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except Exception:
                self._conn.execute("ROLLBACK")
                raise

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    # ---- index versions ----
    def live_version(self) -> int | None:
        row = self.one("SELECT id FROM index_versions WHERE status='live' ORDER BY id DESC LIMIT 1")
        return row["id"] if row else None

    # ---- config versions ----
    def live_config(self) -> dict[str, Any]:
        row = self.one("SELECT body_json FROM config_versions WHERE status='live' ORDER BY id DESC LIMIT 1")
        return json.loads(row["body_json"]) if row else {}

    def remember_answer(self, aid: str, lang: str, outcome: str, question: str, answer: str, citations: list,
                        window_s: int) -> None:
        now = time.time()
        self.execute("INSERT OR REPLACE INTO recent_answers (id, ts, lang, outcome, question, answer, citations) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)", (aid, now, lang, outcome, question, answer, json.dumps(citations)))
        self.execute("DELETE FROM recent_answers WHERE ts < ?", (now - window_s,))

    def queue_for_review(self, message_id: str, reason: str | None) -> bool:
        """Copy a disliked answer into the review queue; False if it is older than the review window."""
        row = self.one("SELECT * FROM recent_answers WHERE id=?", (message_id,))
        if not row:
            return False
        self.execute("INSERT OR IGNORE INTO review_queue (ts, message_id, lang, outcome, question, answer, citations, "
                     "reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (time.time(), message_id, row["lang"], row["outcome"],
                                                                 row["question"], row["answer"], row["citations"], reason))
        return True

    def log_chat(self, **kw: Any) -> None:
        kw.setdefault("ts", time.time())
        cols = ",".join(kw)
        qs = ",".join("?" for _ in kw)
        self.execute(f"INSERT INTO chat_log ({cols}) VALUES ({qs})", tuple(kw.values()))
