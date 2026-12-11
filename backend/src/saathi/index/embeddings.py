"""Embedding providers.

- LocalEmbedder (default, free): hashed character n-grams. Robust to typos and to Hinglish
  spelling variants, needs no network. Good enough for a prototype; not a semantic model.
- BedrockEmbedder (paid, opt-in): Amazon Titan Text Embeddings v2, multilingual.
"""

from __future__ import annotations

import json
import math
import zlib
from typing import Protocol

import numpy as np

from ..config import Settings
from ..lang import GLOSSARY, tokenize


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str], kind: str = "document") -> np.ndarray: ...


class LocalEmbedder:
    def __init__(self, dim: int = 2048, ngrams: tuple[int, ...] = (3, 4, 5)):
        self.dim = dim
        self.ngrams = ngrams
        self.name = f"local-hash-{dim}"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = []
        for t in tokenize(text):
            toks.extend(GLOSSARY.get(t, t).split())
        counts: dict[int, float] = {}
        for t in toks:
            padded = f"<{t}>"
            feats = [padded] if len(t) <= 2 else []
            for n in self.ngrams:
                feats += [padded[i:i + n] for i in range(max(1, len(padded) - n + 1))]
            for f in feats:
                h = zlib.crc32(f.encode())
                idx = h % self.dim
                sign = 1.0 if (h >> 31) & 1 else -1.0
                counts[idx] = counts.get(idx, 0.0) + sign
        for idx, c in counts.items():
            v[idx] = math.copysign(1 + math.log(abs(c)), c) if c else 0.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str], kind: str = "document") -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vec(t) for t in texts])


class BedrockEmbedder:
    def __init__(self, settings: Settings, dim: int = 512):
        settings.require_paid("Bedrock embeddings")
        import boto3

        self.client = boto3.client("bedrock-runtime", region_name=settings.aws_region)
        self.model = settings.bedrock_embed_model
        self.dim = dim
        self.name = f"bedrock-{self.model}-{dim}"

    def embed(self, texts: list[str], kind: str = "document") -> np.ndarray:
        out = []
        for t in texts:
            body = json.dumps({"inputText": t[:8000], "dimensions": self.dim, "normalize": True})
            r = self.client.invoke_model(modelId=self.model, body=body)
            out.append(json.loads(r["body"].read())["embedding"])
        return np.asarray(out, dtype=np.float32)


class OpenAIEmbedder:
    """OpenAI text embeddings (paid, from the team's credits), shortened to `openai_embed_dim` dimensions."""

    def __init__(self, settings: Settings, transport=None):
        import httpx

        settings.require_paid("OpenAI embeddings")
        key = settings.openai_key()
        if not key:
            raise RuntimeError("SAATHI_EMBED_PROVIDER=openai needs SAATHI_OPENAI_API_KEY (or OPENAI_API_KEY) in backend/.env.")
        self.model, self.dim = settings.openai_embed_model, settings.openai_embed_dim
        self.name = f"openai-{self.model}-{self.dim}"
        self.client = httpx.Client(base_url=settings.openai_base_url.rstrip("/") + "/",
                                   headers={"Authorization": f"Bearer {key}"}, timeout=30.0, transport=transport)

    def embed(self, texts: list[str], kind: str = "document") -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        out: list[list[float]] = []
        for i in range(0, len(texts), 128):  # batched: one request per 128 chunks
            batch = [t[:8000] or " " for t in texts[i:i + 128]]
            r = self.client.post("embeddings", json={"model": self.model, "input": batch, "dimensions": self.dim})
            if r.status_code != 200:
                raise RuntimeError(f"OpenAI embeddings: HTTP {r.status_code}: {r.text[:200]}")
            out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
        v = np.asarray(out, dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def make_embedder(settings: Settings) -> Embedder:
    if settings.embed_provider == "bedrock":
        return BedrockEmbedder(settings)
    if settings.embed_provider == "openai":
        return OpenAIEmbedder(settings)
    return LocalEmbedder()
