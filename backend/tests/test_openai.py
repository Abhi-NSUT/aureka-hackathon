"""OpenAI connectors, tested against simulated responses: no request leaves the machine."""
import json

import httpx
import numpy as np
import pytest

from saathi.answer.engine import AnswerEngine
from saathi.index.embeddings import OpenAIEmbedder
from saathi.llm import make_openai_compat
from saathi.safety.moderation import Moderator


def test_openai_llm_is_paid_and_uses_reasoning_parameters(settings, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    settings.llm_provider = "openai"
    with pytest.raises(RuntimeError, match="paid"):
        make_openai_compat(settings)
    settings.allow_paid_calls = True
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), auth=request.headers["authorization"], url=str(request.url))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok [1]"}}]})

    llm = make_openai_compat(settings, transport=httpx.MockTransport(handler))
    assert llm.complete("sys", [{"role": "user", "content": "q"}], max_tokens=100) == "ok [1]"
    assert seen["url"] == "https://api.openai.com/v1/chat/completions" and seen["auth"] == "Bearer sk-test"
    assert seen["model"] == "gpt-6-luna" and seen["max_completion_tokens"] > 100
    assert "max_tokens" not in seen and "temperature" not in seen


def test_openai_embeddings_batch_shorten_and_normalise(settings, monkeypatch):
    settings.openai_api_key = settings.openai_api_key.__class__("sk-test")
    with pytest.raises(RuntimeError, match="paid"):
        OpenAIEmbedder(settings)
    settings.allow_paid_calls = True
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body)
        data = [{"index": i, "embedding": [3.0, 4.0] + [0.0] * (body["dimensions"] - 2)} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": list(reversed(data))})

    emb = OpenAIEmbedder(settings, transport=httpx.MockTransport(handler))
    v = emb.embed([f"text {i}" for i in range(300)])
    assert v.shape == (300, 512) and len(calls) == 3 and calls[0]["dimensions"] == 512
    assert np.allclose(np.linalg.norm(v, axis=1), 1.0) and emb.name == "openai-text-embedding-3-small-512"


def _moderator(settings, result):
    settings.openai_api_key = settings.openai_api_key.__class__("sk-test")
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["input"])
        if result is None:
            return httpx.Response(503)
        return httpx.Response(200, json={"results": [result]})
    return Moderator(settings, transport=httpx.MockTransport(handler)), sent


def test_moderation_blocks_harm_and_sends_only_masked_text(settings, db, demo_store):
    mod, sent = _moderator(settings, {"flagged": True, "categories": {"harassment": True, "violence": False}})
    a = AnswerEngine(settings, db, demo_store, moderator=mod).answer("m1", "you idiots, my card 4111 1111 1111 1111")
    assert a.outcome == "blocked" and a.intent == "moderated"
    assert "4111" not in sent[0]                                        # the card number was masked first


def test_self_harm_gets_a_helpline_not_a_refusal(settings, db, demo_store):
    mod, _ = _moderator(settings, {"flagged": True, "categories": {"self-harm/intent": True}})
    a = AnswerEngine(settings, db, demo_store, moderator=mod).answer("m2", "I lost everything and want to end it")
    assert "14416" in a.text


def test_moderation_outage_does_not_stop_the_chat(settings, db, demo_store):
    mod, _ = _moderator(settings, None)
    a = AnswerEngine(settings, db, demo_store, moderator=mod).answer("m3", "What is the personal loan interest rate?")
    assert a.outcome == "answered" and "10.99%" in a.text
