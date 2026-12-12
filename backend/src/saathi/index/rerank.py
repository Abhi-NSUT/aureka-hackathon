"""Optional re-ranking: a cross-encoder reads the question and each candidate passage together and scores how
well the passage answers it, then the candidates are re-ordered. Free, multilingual, runs on this machine
(`uv sync --extra semantic`; the model downloads once to model_cache_dir). Off unless SAATHI_RERANK=true."""

from __future__ import annotations

import logging

from ..config import Settings
from ..ingest.chunker import chunk_context
from ..lang import normalize_query
from .store import Hit

log = logging.getLogger(__name__)


class Reranker:
    def __init__(self, settings: Settings):
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
        except ImportError as e:
            raise RuntimeError("SAATHI_RERANK=true needs `uv sync --extra semantic`.") from e
        self.model = TextCrossEncoder(settings.rerank_model, cache_dir=str(settings.model_cache_dir))
        self.keep_weight = settings.rerank_keep_weight

    def rerank(self, question: str, hits: list[Hit]) -> list[Hit]:
        if len(hits) < 2:
            return hits
        # The original wording plus its glossary-mapped English words, so romanised Hinglish is understood too.
        mapped = " ".join(normalize_query(question))
        query = question if mapped.lower() in question.lower() else f"{question} ({mapped})"
        docs = [chunk_context(h.chunk)[:1200] for h in hits]
        scores = list(self.model.rerank(query, docs, batch_size=16))
        # Blend with the first-stage order so one odd score cannot throw away a strong keyword match.
        n = len(hits)
        by_ce = sorted(range(n), key=lambda i: -scores[i])
        ce_rank = {i: r for r, i in enumerate(by_ce)}
        fused = {i: 1 / (60 + ce_rank[i]) + self.keep_weight / (60 + i) for i in range(n)}
        return [hits[i] for i in sorted(range(n), key=lambda i: -fused[i])]


def make_reranker(settings: Settings) -> Reranker | None:
    return Reranker(settings) if settings.rerank else None
