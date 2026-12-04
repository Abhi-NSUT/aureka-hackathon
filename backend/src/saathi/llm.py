"""Language-model providers.

The default is no model at all ("offline"): answers are assembled extractively from the
retrieved pages, which costs nothing. Bedrock and the Anthropic API are paid and refuse to
start unless SAATHI_ALLOW_PAID_CALLS=true.
"""

from __future__ import annotations

from typing import Iterator, Protocol

from .config import Settings


class LLM(Protocol):
    name: str

    def complete(self, system: str, messages: list[dict], max_tokens: int = 1024, fast: bool = False) -> str: ...

    def stream(self, system: str, messages: list[dict], max_tokens: int = 1024) -> Iterator[str]: ...


class _AnthropicLike:
    """Shared Messages-API logic for the Bedrock (Mantle) and first-party Anthropic clients."""

    def __init__(self, client, answer_model: str, router_model: str, name: str):
        self.client = client
        self.answer_model = answer_model
        self.router_model = router_model
        self.name = name

    def complete(self, system: str, messages: list[dict], max_tokens: int = 1024, fast: bool = False) -> str:
        r = self.client.messages.create(
            model=self.router_model if fast else self.answer_model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": "low"},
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
    settings.require_paid(f"LLM provider '{settings.llm_provider}'")
    if settings.llm_provider == "bedrock":
        from anthropic import AnthropicBedrockMantle

        client = AnthropicBedrockMantle(aws_region=settings.aws_region, timeout=30.0, max_retries=2)
        return _AnthropicLike(client, settings.bedrock_answer_model, settings.bedrock_router_model, "bedrock")
    from anthropic import Anthropic

    client = Anthropic(timeout=30.0, max_retries=2)
    return _AnthropicLike(client, settings.anthropic_answer_model, settings.anthropic_router_model, "anthropic")
