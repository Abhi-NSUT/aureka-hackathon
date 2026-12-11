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
