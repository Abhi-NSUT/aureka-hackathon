"""Repeat-question cache and the time limit on model calls."""
import time

import httpx
import pytest

from saathi.answer.engine import AnswerEngine
from saathi.ingest.pipeline import CrawlPipeline
from saathi.llm import LLMError, OpenAICompatLLM

from .conftest import DEMO


def test_repeat_first_question_is_served_from_cache(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("c1", "What is the personal loan interest rate?")
    b = e.answer("c2", "what is the PERSONAL loan interest rate")      # case and punctuation ignored
    assert not a.cached and b.cached and b.text == a.text and b.id != a.id
    assert [c.url for c in b.citations] == [c.url for c in a.citations]
    assert "2%" in e.answer("c2", "and the processing fee?").text       # the cached turn still carries context


def test_follow_ups_and_secrets_are_never_cached(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("f1", "What is the personal loan interest rate?")
    e.answer("f1", "and the processing fee?")
    assert not e.answer("f2", "and the processing fee?").cached          # the follow-up was not stored
    before = db.one("SELECT COUNT(*) n FROM answer_cache")["n"]
    e.answer("p1", "my otp is 482913, what is the personal loan rate?")
    assert db.one("SELECT COUNT(*) n FROM answer_cache")["n"] == before    # a message with a secret is not stored


def test_new_index_version_makes_the_cache_stale(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("v1", "What is the personal loan interest rate?")
    CrawlPipeline(settings, db, demo_store).import_dir(DEMO)            # a new live version
    assert not e.answer("v2", "What is the personal loan interest rate?").cached


def test_cache_can_be_turned_off(settings, db, demo_store):
    settings.answer_cache_ttl_s = 0
    e = AnswerEngine(settings, db, demo_store)
    e.answer("o1", "What is the personal loan interest rate?")
    assert not e.answer("o2", "What is the personal loan interest rate?").cached


class SlowLLM:
    name = "slow"

    def complete(self, system, messages, max_tokens=1024, fast=False, deadline=None):
        time.sleep(max(0.0, (deadline or time.monotonic()) - time.monotonic()) + 0.05)
        raise LLMError("timed out")


def test_slow_model_falls_back_to_the_offline_answer_in_time(settings, db, demo_store):
    settings.answer_deadline_s = 0.5
    a = AnswerEngine(settings, db, demo_store, llm=SlowLLM()).answer("d1", "What is the personal loan interest rate?")
    assert "10.99%" in a.text and a.latency_ms < 2000


def test_connector_respects_the_deadline_across_retries():
    calls = []

    def handler(request):
        calls.append(request.extensions.get("timeout"))
        return httpx.Response(503, text="busy")

    llm = OpenAICompatLLM("groq", "https://api.test/v1", "m", "k", None, timeout_s=30, max_retries=5,
                          transport=httpx.MockTransport(handler))
    t0 = time.monotonic()
    with pytest.raises(LLMError):
        llm.complete("s", [{"role": "user", "content": "q"}], deadline=time.monotonic() + 2.0)
    assert time.monotonic() - t0 < 2.5 and len(calls) <= 2                    # stopped retrying at the deadline
    assert calls[0]["read"] <= 2.0                                           # each request capped by time left


def test_sources_carry_when_they_were_checked(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("k1", "What is the personal loan interest rate?")
    assert a.citations and all(c.checked_at and not c.overdue for c in a.citations)
    db.execute("UPDATE pages SET last_fetched = ?", (time.time() - 3 * 86400,))   # refresh stopped 3 days ago
    b = e.answer("k2", "What is the personal loan interest rate?")             # cached, but dated afresh
    assert b.cached and all(c.overdue for c in b.citations)


def test_cache_matches_key_words_not_exact_wording(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    a = e.answer("w1", "What is the personal loan interest rate?")
    b = e.answer("w2", "personal loan interest rates")                 # same key words, other phrasing
    assert b.cached and b.text == a.text


def test_cache_keeps_different_questions_apart(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("d1", "What is the FD interest rate?")
    assert not e.answer("d2", "What is the FD interest rate for senior citizens?").cached  # extra word
    e.answer("d3", "FD rate for 1 year")
    assert not e.answer("d4", "FD rate for 2 years").cached                                # other number
    e.answer("d5", "Is there a processing fee on personal loans?")
    assert not e.answer("d6", "Is there no processing fee on personal loans?").cached     # negation
    assert not e.answer("d7", "Where can I find the personal loan interest rate?").cached  # adds a page link
    e.answer("d8", "home loan for a car")
    assert not e.answer("d9", "car loan for a home").cached                                # word order of products


class MeaningStub:
    """Stands in for the multilingual model: questions about the same topic get the same vector."""
    TOPICS = [("interest", "personal"), ("fee", "processing"), ("document",)]

    def embed(self, texts, kind="document"):
        import numpy as np
        out = []
        for t in texts:
            v = np.zeros(len(self.TOPICS) + 1, dtype=np.float32)
            hit = [i for i, words in enumerate(self.TOPICS) if all(w in t for w in words)]
            v[hit[0] if hit else -1] = 1.0
            out.append(v)
        return np.vstack(out)


def _semantic_engine(settings, db, demo_store):
    settings.semantic_cache = True
    e = AnswerEngine(settings, db, demo_store)
    e.question_embedder = MeaningStub()
    return e


def test_semantic_cache_reuses_an_answer_for_the_same_meaning(settings, db, demo_store):
    e = _semantic_engine(settings, db, demo_store)
    a = e.answer("s1", "What is the personal loan interest rate?")
    b = e.answer("s2", "How much interest do I pay on a personal loan?")   # other words, same meaning
    assert b.cached and b.text == a.text


def test_semantic_cache_never_crosses_numbers_products_or_question_type(settings, db, demo_store):
    e = _semantic_engine(settings, db, demo_store)
    e.answer("g1", "personal loan interest for 2 years")
    assert not e.answer("g2", "personal loan interest for 5 years").cached   # same vector, other number
    e.answer("g3", "What is the personal loan interest rate?")
    assert not e.answer("g4", "Is there no personal loan interest discount?").cached  # negation
    assert not e.answer("g5", "Which personal loan interest offer is best for me?").cached  # advice, not info


def test_semantic_cache_is_off_by_default(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("o1", "What is the personal loan interest rate?")
    assert not e.answer("o2", "How much interest do I pay on a personal loan?").cached
    assert e.question_embedder is None                                       # the model is never loaded


def test_changing_ranking_settings_does_not_serve_old_answers(settings, db, demo_store):
    e = AnswerEngine(settings, db, demo_store)
    e.answer("r1", "What is the personal loan interest rate?")
    settings.top_k = settings.top_k + 2
    assert not e.answer("r2", "What is the personal loan interest rate?").cached


def test_cached_answers_from_older_answer_code_are_never_served(monkeypatch, tmp_path):
    import saathi.answer.engine as eng
    from saathi.config import Settings
    from saathi.api import Services
    svc = Services(Settings(_env_file=None, data_dir=tmp_path, refresh_hour_ist=-1))
    key = svc.engine._cache_key("compare fd and savings account", "en", "informational")
    guard = svc.engine._cache_guard("compare fd and savings account", "en", "informational")
    monkeypatch.setattr(eng, "ANSWER_LOGIC", "different-code")
    assert svc.engine._cache_key("compare fd and savings account", "en", "informational") != key
    assert svc.engine._cache_guard("compare fd and savings account", "en", "informational") != guard
