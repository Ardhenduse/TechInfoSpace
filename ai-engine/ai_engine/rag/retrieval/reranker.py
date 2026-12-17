"""Local cross-encoder reranker with deterministic lexical fallback."""

import asyncio
import re
from dataclasses import dataclass
from typing import Protocol

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


@dataclass(frozen=True)
class RerankCandidate:
    """Candidate chunk passed into the reranker."""

    chunk_id: str
    text: str
    base_score: float


@dataclass(frozen=True)
class RerankScore:
    """Reranked output score."""

    chunk_id: str
    score: float


class Reranker(Protocol):
    """Interface for local candidate reranking."""

    async def rerank(
        self, query: str, candidates: list[RerankCandidate], *, top_k: int = 8
    ) -> list[RerankScore]: ...


class LexicalCrossEncoderFallback:
    """Fast local reranker scoring exact term coverage, proximity, and fusion rank."""

    async def rerank(
        self, query: str, candidates: list[RerankCandidate], *, top_k: int = 8
    ) -> list[RerankScore]:
        if not candidates:
            return []
        q_tokens = [t.lower() for t in _TOKEN_RE.findall(query)]
        q_set = set(q_tokens)
        q_lower = query.lower().strip()

        scored: list[RerankScore] = []
        for cand in candidates:
            text_lower = cand.text.lower()
            doc_tokens = set(t.lower() for t in _TOKEN_RE.findall(cand.text))
            overlap = len(q_set & doc_tokens) / max(1, len(q_set))
            phrase_boost = 0.35 if q_lower and q_lower in text_lower else 0.0
            bigram_boost = 0.0
            if len(q_tokens) >= 2:
                bigrams = [f"{q_tokens[i]} {q_tokens[i + 1]}" for i in range(len(q_tokens) - 1)]
                hits = sum(1 for bg in bigrams if bg in text_lower)
                bigram_boost = 0.25 * (hits / len(bigrams))

            final_score = 0.55 * overlap + phrase_boost + bigram_boost + min(0.25, cand.base_score)
            scored.append(RerankScore(chunk_id=cand.chunk_id, score=final_score))

        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]


class CrossEncoderReranker:
    """Local sentence-transformers CrossEncoder with graceful fallback if unavailable."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        self.model_name = model_name
        self._model = None
        self._load_failed = False
        self._fallback = LexicalCrossEncoderFallback()

    def _get_model(self):
        if self._model is not None or self._load_failed:
            return self._model
        try:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(self.model_name, local_files_only=True)
        except Exception:
            self._load_failed = True
        return self._model

    async def rerank(
        self, query: str, candidates: list[RerankCandidate], *, top_k: int = 8
    ) -> list[RerankScore]:
        if not candidates:
            return []
        model = await asyncio.to_thread(self._get_model)
        if model is None:
            return await self._fallback.rerank(query, candidates, top_k=top_k)

        pairs = [(query, cand.text) for cand in candidates]
        scores = await asyncio.to_thread(model.predict, pairs)
        ranked = [
            RerankScore(chunk_id=cand.chunk_id, score=float(sc))
            for cand, sc in zip(candidates, scores, strict=True)
        ]
        ranked.sort(key=lambda s: s.score, reverse=True)
        return ranked[:top_k]
