import json

import httpx
import pytest

from saathi.answer.engine import AnswerEngine
from saathi.config import Settings
from saathi.llm import LLMError, OpenAICompatLLM, make_llm, make_openai_compat


def cfg(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def reply(text: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}}]})


def test_request_shape_and_reply_cleanup():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = json.loads(req.content)
        return reply("<think>planning</think>Answer [1]")

    llm = make_openai_compat(cfg(llm_provider="groq", llm_api_key="gsk_test"), transport=httpx.MockTransport(handler))
    out = llm.complete("SYSTEM", [{"role": "user", "content": "hi"}], max_tokens=100)
    assert out == "Answer [1]"  # reasoning removed
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer gsk_test"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYSTEM"}
    assert seen["body"]["reasoning_effort"] == "low"  # gpt-oss default model


def test_retries_rate_limit_then_succeeds(monkeypatch):
    monkeypatch.setattr("saathi.llm.time.sleep", lambda s: None)
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "1"}) if len(calls) < 2 else reply("ok")

    llm = OpenAICompatLLM("groq", "https://x.test/v1", "m", "k", transport=httpx.MockTransport(handler))
    assert llm.complete("s", []) == "ok" and len(calls) == 2


def test_long_rate_limit_gives_up_quickly(monkeypatch):
    monkeypatch.setattr("saathi.llm.time.sleep", lambda s: pytest.fail("should not wait a minute"))
    llm = OpenAICompatLLM("groq", "https://x.test/v1", "m", "k",
                          transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "60"})))
    with pytest.raises(LLMError):
        llm.complete("s", [])


def test_bad_key_is_not_retried():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(401, text="invalid api key")

    llm = OpenAICompatLLM("gemini", "https://x.test/v1", "m", "bad", transport=httpx.MockTransport(handler))
    with pytest.raises(LLMError, match="401"):
        llm.complete("s", [])
    assert len(calls) == 1


def test_missing_key_explains_where_to_get_one(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="console.groq.com"):
        make_llm(cfg(llm_provider="groq"))


def test_key_from_provider_env_var(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    llm = make_llm(cfg(llm_provider="gemini"))
    assert llm.client.headers["authorization"] == "Bearer g-key"


def test_ollama_needs_no_key_and_is_free():
    assert make_llm(cfg(llm_provider="ollama")).name == "ollama"


def test_paid_models_are_blocked_without_opt_in():
    with pytest.raises(RuntimeError, match="paid"):
        make_llm(cfg(llm_provider="openrouter", llm_api_key="k", llm_model="anthropic/claude-sonnet"))
    with pytest.raises(RuntimeError, match="paid"):
        make_llm(cfg(llm_provider="openai_compat", llm_api_key="k",
                          llm_base_url="https://api.example.com/v1", llm_model="m"))
    assert make_llm(cfg(llm_provider="openrouter", llm_api_key="k")).model.endswith(":free")


def test_engine_falls_back_to_offline_answer_when_model_fails(settings, db, demo_store):
    class Down:
        name = "groq"

        def complete(self, *a, **kw):
            raise LLMError("groq: HTTP 503")

    offline = AnswerEngine(settings, db, demo_store).answer("s1", "What are the FD interest rates?")
    fallback = AnswerEngine(settings, db, demo_store, llm=Down()).answer("s2", "What are the FD interest rates?")
    assert fallback.outcome == offline.outcome == "answered"
    assert fallback.text == offline.text and fallback.citations
