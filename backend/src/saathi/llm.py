"""Language-model providers.

The default is no model at all ("offline"): answers are assembled extractively from the
retrieved pages, which costs nothing.

Free options go through one OpenAI-compatible connector (OpenAICompatLLM):
  groq, gemini, openrouter (":free" models only) and ollama (runs locally).
Switching between them is a config change: SAATHI_LLM_PROVIDER plus an API key.

Bedrock, the Anthropic API and any other OpenAI-compatible endpoint are treated as paid and
refuse to start unless SAATHI_ALLOW_PAID_CALLS=true.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Iterator, Protocol
from urllib.parse import urlsplit

import httpx

from .config import Settings

log = logging.getLogger("saathi.llm")


class LLM(Protocol):
    name: str

    def complete(self, system: str, messages: list[dict], max_tokens: int = 1024, fast: bool = False,
                 deadline: float | None = None) -> str: ...

    def stream(self, system: str, messages: list[dict], max_tokens: int = 1024) -> Iterator[str]: ...


class _AnthropicLike:
    """Shared Messages-API logic for the Bedrock (Mantle) and first-party Anthropic clients."""

    def __init__(self, client, answer_model: str, router_model: str, name: str):
        self.client = client
        self.answer_model = answer_model
        self.router_model = router_model
        self.name = name

    def complete(self, system: str, messages: list[dict], max_tokens: int = 1024, fast: bool = False,
                 deadline: float | None = None) -> str:
        extra = {}
        if deadline is not None:
            left = deadline - time.monotonic()
            if left < 0.5:
                raise LLMError(f"{self.name}: no time left for the model")
            extra["timeout"] = left
        r = self.client.messages.create(
            model=self.router_model if fast else self.answer_model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": "low"},
            **extra,
        )
        if r.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in r.content if b.type == "text")

    def stream(self, system: str, messages: list[dict], max_tokens: int = 1024) -> Iterator[str]:
        with self.client.messages.stream(
            model=self.answer_model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": "low"},
        ) as s:
            yield from s.text_stream


def make_llm(settings: Settings) -> LLM | None:
    if settings.llm_provider == "offline":
        return None
    if settings.llm_provider in (*PRESETS, "openai_compat"):
        return make_openai_compat(settings)
    settings.require_paid(f"LLM provider '{settings.llm_provider}'")
    if settings.llm_provider == "bedrock":
        from anthropic import AnthropicBedrockMantle

        client = AnthropicBedrockMantle(aws_region=settings.aws_region, timeout=30.0, max_retries=2)
        return _AnthropicLike(client, settings.bedrock_answer_model, settings.bedrock_router_model, "bedrock")
    from anthropic import Anthropic

    client = Anthropic(timeout=30.0, max_retries=2)
    return _AnthropicLike(client, settings.anthropic_answer_model, settings.anthropic_router_model, "anthropic")


# ---------------------------------------------------------------------- OpenAI-compatible
@dataclass(frozen=True)
class Preset:
    base_url: str
    model: str
    key_env: str = ""            # provider's usual env var, used if SAATHI_LLM_API_KEY is not set
    signup: str = ""             # where a teammate gets a free key


# Model names change often on free tiers: override with SAATHI_LLM_MODEL when one is retired.
PRESETS: dict[str, Preset] = {
    "groq": Preset("https://api.groq.com/openai/v1", "openai/gpt-oss-120b", "GROQ_API_KEY",
                   "https://console.groq.com/keys"),
    "gemini": Preset("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-flash-latest",
                     "GEMINI_API_KEY", "https://aistudio.google.com/apikey"),
    "openrouter": Preset("https://openrouter.ai/api/v1", "openai/gpt-oss-120b:free", "OPENROUTER_API_KEY",
                         "https://openrouter.ai/settings/keys"),
    "ollama": Preset("http://localhost:11434/v1", "qwen2.5:7b"),
    # Paid (uses the team's OpenAI credits): needs SAATHI_ALLOW_PAID_CALLS=true.
    "openai": Preset("https://api.openai.com/v1", "gpt-6-luna", "OPENAI_API_KEY",
                     "https://platform.openai.com/api-keys"),
}
PAID_PRESETS = {"openai"}

THINK_RX = re.compile(r"<think>.*?</think>\s*", re.S)  # some open models put their reasoning in the reply


class LLMError(RuntimeError):
    """The model could not produce an answer (rate limit, outage, bad key). Callers fall back
    to the offline answer instead of failing the chat."""


class OpenAICompatLLM:
    """Chat Completions client for Groq, Gemini, OpenRouter, Ollama or any compatible endpoint."""

    def __init__(self, name: str, base_url: str, model: str, api_key: str = "", fast_model: str = "",
                 timeout_s: float = 30.0, max_retries: int = 2, transport: httpx.BaseTransport | None = None):
        self.name = name
        self.model = model
        self.fast_model = fast_model or model
        self.max_retries = max_retries
        self.timeout_s = timeout_s
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        if name == "openrouter":
            headers["X-Title"] = "AU Saathi prototype"
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/", headers=headers, timeout=timeout_s,
                                   transport=transport)

    def _body(self, model: str, system: str, messages: list[dict], max_tokens: int) -> dict:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
            "max_tokens": max_tokens,
            "temperature": 0.2,  # factual answers: little variation
        }
        if self.name == "openai":
            # OpenAI's current models are reasoning models: they take max_completion_tokens (which also
            # covers their thinking) and only the default temperature.
            del body["max_tokens"], body["temperature"]
            body["max_completion_tokens"] = max_tokens + 1024
            body["reasoning_effort"] = "low"
        elif "gpt-oss" in model:
            # reasoning models spend tokens thinking before they answer: keep that short
            body["reasoning_effort"] = "low"
            body["max_tokens"] = max_tokens + 1024
        return body

    def complete(self, system: str, messages: list[dict], max_tokens: int = 1024, fast: bool = False,
                 deadline: float | None = None) -> str:
        """`deadline` (time.monotonic()) caps the whole call, retries included: past it, LLMError."""
        body = self._body(self.fast_model if fast else self.model, system, messages, max_tokens)
        err = ""
        for attempt in range(self.max_retries + 1):
            retry_after = 0.0
            timeout = None
            if deadline is not None:
                left = deadline - time.monotonic()
                if left < 0.5:
                    raise LLMError(f"{self.name}: no time left for the model ({err or 'deadline'})")
                timeout = min(self.timeout_s, left)
            try:
                r = self.client.post("chat/completions", json=body, **({"timeout": timeout} if timeout else {}))
            except httpx.HTTPError as e:
                err = f"{type(e).__name__}: {e}"
            else:
                if r.status_code == 200:
                    try:
                        text = r.json()["choices"][0]["message"].get("content") or ""
                    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
                        raise LLMError(f"{self.name}: unexpected response ({e!r})") from None
                    return THINK_RX.sub("", text).strip()
                err = f"HTTP {r.status_code}: {r.text[:200]}"
                if r.status_code in (400, 401, 403, 404):  # bad request, key or model: retrying won't help
                    raise LLMError(f"{self.name}: {err}")
                if r.status_code == 429:
                    try:
                        retry_after = float(r.headers.get("retry-after", 0))
                    except ValueError:
                        pass
            if attempt == self.max_retries:
                break
            wait = max(1.5 * (2 ** attempt), retry_after)
            if wait > 10:  # long rate-limit wait: give the customer the offline answer now instead
                break
            if deadline is not None and time.monotonic() + wait > deadline - 0.5:
                break  # no time for another try
            time.sleep(wait)
        raise LLMError(f"{self.name}: {err}")

    def stream(self, system: str, messages: list[dict], max_tokens: int = 1024) -> Iterator[str]:
        yield self.complete(system, messages, max_tokens)


def _is_local(url: str) -> bool:
    return (urlsplit(url).hostname or "") in ("localhost", "127.0.0.1", "::1")


def make_openai_compat(settings: Settings, transport: httpx.BaseTransport | None = None) -> OpenAICompatLLM:
    provider = settings.llm_provider
    preset = PRESETS.get(provider, Preset("", ""))
    base_url = settings.llm_base_url or preset.base_url
    model = settings.llm_model or preset.model
    if not base_url or not model:
        raise RuntimeError(f"LLM provider '{provider}' needs SAATHI_LLM_BASE_URL and SAATHI_LLM_MODEL.")
    key = settings.llm_api_key.get_secret_value() or (os.environ.get(preset.key_env, "") if preset.key_env else "")
    if provider == "openai":
        key = key or settings.openai_key()
        settings.require_paid(f"OpenAI model '{model}'")

    if provider == "openai_compat" and not _is_local(base_url):
        settings.require_paid(f"OpenAI-compatible endpoint {urlsplit(base_url).hostname}")
    if provider == "openrouter":
        for m in {model, settings.llm_fast_model or model}:
            if not m.endswith(":free"):
                settings.require_paid(f"OpenRouter model '{m}' (only ':free' models cost nothing)")
    if not key and not _is_local(base_url):
        hint = f" Get a free key at {preset.signup} and" if preset.signup else ""
        env = f" or {preset.key_env}" if preset.key_env else ""
        raise RuntimeError(f"LLM provider '{provider}' needs an API key.{hint} set SAATHI_LLM_API_KEY{env} "
                           "in backend/.env (never commit it).")
    return OpenAICompatLLM(provider, base_url, model, key, settings.llm_fast_model, settings.llm_timeout_s,
                           settings.llm_max_retries, transport)
