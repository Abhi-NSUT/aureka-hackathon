"""Conversation memory shared through SQLite, as several server processes would use it."""
import json
import time

from saathi.answer.engine import AnswerEngine, Sessions, SqliteSessions
from saathi.db import DB
from saathi.index.embeddings import LocalEmbedder
from saathi.index.store import IndexStore


def second_worker(settings, db):
    """Another process: its own DB connection, index store and engine, same database file."""
    db2 = DB(db.path)
    return AnswerEngine(settings, db2, IndexStore(db2, LocalEmbedder()))


def test_follow_up_answered_by_a_different_worker(settings, db, demo_store):
    a, b = AnswerEngine(settings, db, demo_store), second_worker(settings, db)
    a.answer("s1", "What is the personal loan interest rate?")
    ans = b.answer("s1", "and the processing fee?")
    assert "2%" in ans.text and any("personal-loan" in c.url for c in ans.citations)


def test_calculator_follow_up_survives_the_round_trip(settings, db, demo_store):
    a, b = AnswerEngine(settings, db, demo_store), second_worker(settings, db)
    a.answer("s2", "EMI for 20 lakh at 8.5% for 20 years")
    ans = b.answer("s2", "and for 15 years?")
    assert ans.outcome == "calculated" and "19,695" in ans.text


def test_sessions_are_separate(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("s3", "What is the personal loan interest rate?")
    assert len(e.sessions.get("s3")) == 1 and len(e.sessions.get("someone-else")) == 0


def test_ids_are_hashed_and_numbers_masked_in_storage(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("raw-session-id", "my card 4111 1111 1111 1111, what is the debit card fee?")
    rows = db.all("SELECT sid, turns FROM chat_sessions")
    assert rows and all("raw-session-id" not in r["sid"] for r in rows)
    assert "4111 1111" not in json.dumps(rows)


def test_expired_conversation_is_forgotten_and_purged(settings, db):
    s = SqliteSessions(db, ttl_s=60)
    db.execute("INSERT INTO chat_sessions(sid, turns, updated_at) VALUES(?,?,?)",
               (s._key("old"), json.dumps([{"question": "q", "search_query": "q", "topic_terms": [], "urls": []}]),
                time.time() - 3600))
    assert len(s.get("old")) == 0  # too old to use, and the purge removes it
    assert db.one("SELECT COUNT(*) AS n FROM chat_sessions")["n"] == 0


def test_unreadable_row_starts_afresh(settings, db):
    s = SqliteSessions(db, ttl_s=60)
    db.execute("INSERT INTO chat_sessions(sid, turns, updated_at) VALUES(?,?,?)", (s._key("bad"), "not json", time.time()))
    assert len(s.get("bad")) == 0


def test_memory_store_still_available(settings, db, demo_store):
    settings.session_store = "memory"
    e = AnswerEngine(settings, db, demo_store)
    assert isinstance(e.sessions, Sessions)
    e.answer("m1", "What is the personal loan interest rate?")
    assert "2%" in e.answer("m1", "and the processing fee?").text
