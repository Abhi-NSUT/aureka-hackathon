"""Curated answers: approved wording for the most common questions, served before search.

A teammate proposes an answer with the bank pages it comes from; a different admin approves it. Approval is
refused when a number in the answer does not appear on those pages. Once approved, the answer is served for
questions with the same key words (any phrasing, any of its example wordings). If a source page changes after
approval, the answer stops being served and is flagged for review, so an old figure is never repeated.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from ..db import DB
from ..lang import normalize_query
from ..safety.output import SENTENCE_END, numbers_in
from .compare import products_in

LANGS = ("en", "hi", "hinglish")
GENERIC = {"bank", "au", "small", "finance", "home", "loan", "personal", "car", "vehicle", "gold", "business",
           "credit", "debit", "card", "account", "savings", "saving", "current", "fixed", "recurring", "deposit",
           "fd", "rd", "year", "month", "day", "customer", "rs", "inr"}


class CuratedError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class Match:
    id: int
    text: str
    sources: list[dict[str, str]]   # [{"url", "title", "snippet"}]


def _key(text: str) -> frozenset[str]:
    return frozenset(normalize_query(text) or re.findall(r"\w+", text.lower()))


def _guard(text: str) -> tuple:
    """What must be identical, whatever the wording: products in order, numbers, negation."""
    return (tuple(products_in(text)), tuple(sorted(set(re.findall(r"\d+(?:\.\d+)?", text)))),
            bool(re.search(r"\b(not|no|without|nahi|nahin|bina)\b|नहीं|बिना", text, re.I)))


def _windows(texts: list[str]) -> list[tuple[set[str], str]]:
    """Short passages of the source pages and the numbers in each: one sentence or table row, with the line
    before it when that line is a short label ("Late payment charges:" above its figures)."""
    out = []
    for text in texts:
        units = [u.strip() for line in text.split("\n") for u in re.split(SENTENCE_END, line) if u.strip()]
        for i, unit in enumerate(units):
            win = f"{units[i - 1]} {unit}" if i and len(units[i - 1].split()) <= 8 else unit
            nums = numbers_in(win)
            if nums:
                out.append((nums, win))
    return out


def _supported(sentence: str, windows: list[tuple[set[str], str]]) -> bool:
    """A sentence's numbers must appear together, in one passage that is about the same thing. Long documents
    mention many figures; "20%" somewhere on a 100-page PDF does not make "the late fee is 20%" true."""
    nums = numbers_in(sentence)
    if not nums:
        return True
    # the topic, not the product: "home loan" is on every line of a home-loan page
    words = set(normalize_query(sentence)) - GENERIC - set(re.findall(r"\d+", sentence))
    need = min(2, len(words))
    return any(nums <= wn and len(words & set(normalize_query(win))) >= need for wn, win in windows)


class Curated:
    def __init__(self, db: DB, admins: dict[str, str] | None = None, require_approval: bool = True,
                 min_overlap: float = 0.8):
        self.db = db
        self.require_approval = require_approval and len(admins or {}) >= 2
        self.min_overlap = min_overlap

    # ------------------------------------------------------------------ helpers
    def _pages(self, urls: list[str]) -> dict[str, dict[str, Any]]:
        out = {}
        for u in urls:
            row = self.db.one("SELECT url, title, text FROM pages WHERE url=? AND status='ok'", (u,))
            if row:
                out[u] = row
        return out

    @staticmethod
    def _fingerprint(pages: dict[str, dict[str, Any]]) -> str:
        h = hashlib.sha256()
        for u in sorted(pages):
            h.update(u.encode() + b"\0" + (pages[u]["text"] or "").encode() + b"\0")
        return h.hexdigest()

    def _row(self, cid: int) -> dict[str, Any]:
        row = self.db.one("SELECT * FROM curated_answers WHERE id=?", (cid,))
        if not row:
            raise CuratedError(404, "no such curated answer")
        return row

    @staticmethod
    def _public(row: dict[str, Any]) -> dict[str, Any]:
        d = dict(row)
        for k in ("phrasings", "answers", "sources"):
            d[k] = json.loads(d.pop(f"{k}_json") or ("{}" if k == "answers" else "[]"))
        d.pop("fingerprint", None)
        return d

    # ------------------------------------------------------------------ writes
    def propose(self, by: str, question: str, answers: dict[str, str], sources: list[str],
                phrasings: list[str] | None = None, note: str = "") -> int:
        question = (question or "").strip()
        answers = {k: v.strip() for k, v in (answers or {}).items() if k in LANGS and (v or "").strip()}
        sources = [s.strip() for s in sources or [] if s.strip()]
        if not question or "en" not in answers:
            raise CuratedError(422, "a question and an English answer are required")
        if not sources:
            raise CuratedError(422, "at least one source page is required")
        missing = [u for u in sources if u not in self._pages([u])]
        if missing:
            raise CuratedError(422, "these source pages are not in the index: " + ", ".join(missing))
        if len(question) > 300 or any(len(a) > 2000 for a in answers.values()):
            raise CuratedError(422, "question or answer too long")
        cur = self.db.execute(
            "INSERT INTO curated_answers (question, phrasings_json, answers_json, sources_json, status, proposed_by,"
            " note, created_at) VALUES (?,?,?,?, 'pending', ?, ?, ?)",
            (question, json.dumps([p.strip() for p in phrasings or [] if p.strip()], ensure_ascii=False),
             json.dumps(answers, ensure_ascii=False), json.dumps(sources), by, note[:300], time.time()))
        return cur.lastrowid

    def approve(self, cid: int, by: str) -> None:
        row = self._row(cid)
        if row["status"] not in ("pending", "stale"):
            raise CuratedError(409, f"cannot approve an answer that is {row['status']}")
        if self.require_approval and by == row["proposed_by"]:
            raise CuratedError(403, "a different admin must approve this answer")
        sources = json.loads(row["sources_json"])
        pages = self._pages(sources)
        if len(pages) != len(sources):
            raise CuratedError(409, "a source page is no longer in the index")
        windows = _windows([p["text"] or "" for p in pages.values()])
        for lang, text in json.loads(row["answers_json"]).items():
            for sentence in re.split(SENTENCE_END, text):
                if not _supported(sentence, windows):
                    raise CuratedError(422, f"the {lang} answer states {', '.join(sorted(numbers_in(sentence)))} but no "
                                            f"passage on its source pages has those numbers with the same topic: "
                                            f"\"{sentence.strip()[:120]}\"")
        self.db.execute("UPDATE curated_answers SET status='approved', approved_by=?, approved_at=?, fingerprint=? "
                        "WHERE id=?", (by, time.time(), self._fingerprint(pages), cid))

    def retire(self, cid: int, by: str) -> None:
        self._row(cid)
        self.db.execute("UPDATE curated_answers SET status='retired', approved_by=?, approved_at=? WHERE id=?",
                        (by, time.time(), cid))

    # ------------------------------------------------------------------ reads
    def list(self) -> list[dict[str, Any]]:
        self.refresh_stale()
        return [self._public(r) for r in self.db.all("SELECT * FROM curated_answers ORDER BY id DESC")]

    def refresh_stale(self) -> int:
        """Approved answers whose source pages changed (or left the index) stop being served."""
        n = 0
        for row in self.db.all("SELECT id, sources_json, fingerprint FROM curated_answers WHERE status='approved'"):
            sources = json.loads(row["sources_json"])
            pages = self._pages(sources)
            if len(pages) != len(sources) or self._fingerprint(pages) != row["fingerprint"]:
                self.db.execute("UPDATE curated_answers SET status='stale' WHERE id=?", (row["id"],))
                n += 1
        return n

    def match(self, text: str, lang: str) -> Match | None:
        rows = self.db.all("SELECT * FROM curated_answers WHERE status='approved'")
        if not rows:
            return None
        key, guard = _key(text), _guard(text)
        if not key:
            return None
        best, best_score = None, 0.0
        for row in rows:
            for phrase in [row["question"], *json.loads(row["phrasings_json"] or "[]")]:
                k = _key(phrase)
                if not k or _guard(phrase) != guard:
                    continue
                score = len(key & k) / len(key | k)
                if score > best_score:
                    best, best_score = row, score
        if not best or best_score < self.min_overlap:
            return None
        sources = json.loads(best["sources_json"])
        pages = self._pages(sources)
        if len(pages) != len(sources) or self._fingerprint(pages) != best["fingerprint"]:
            self.db.execute("UPDATE curated_answers SET status='stale' WHERE id=?", (best["id"],))
            return None
        answers = json.loads(best["answers_json"])
        self.db.execute("UPDATE curated_answers SET served = COALESCE(served, 0) + 1 WHERE id=?", (best["id"],))
        return Match(best["id"], answers.get(lang) or answers["en"],
                     [{"url": u, "title": pages[u]["title"], "snippet": (pages[u]["text"] or "")[:240]} for u in sources])
