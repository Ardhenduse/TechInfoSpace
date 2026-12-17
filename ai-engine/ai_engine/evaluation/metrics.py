"""Retrieval, grounding, citation, and latency metrics for RAG evaluation."""

import math
import re

_WORD_RE = re.compile(r"[a-zA-Z0-9_]+")


def recall_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float:
    """Fraction of expected documents retrieved within top-K."""
    if not relevant_ids:
        return 1.0 if not retrieved_ids else 0.0
    top = set(retrieved_ids[:k])
    rel = set(relevant_ids)
    return len(top & rel) / len(rel)


def precision_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float:
    """Fraction of top-K retrieved documents that are relevant."""
    top = retrieved_ids[:k]
    if not top:
        return 0.0 if relevant_ids else 1.0
    rel = set(relevant_ids)
    return sum(1 for item in top if item in rel) / len(top)


def reciprocal_rank(retrieved_ids: list[str], relevant_ids: list[str]) -> float:
    """Reciprocal of the rank of the first relevant document."""
    if not relevant_ids:
        return 1.0 if not retrieved_ids else 0.0
    rel = set(relevant_ids)
    for idx, doc_id in enumerate(retrieved_ids, start=1):
        if doc_id in rel:
            return 1.0 / idx
    return 0.0


def ndcg_at_k(retrieved_ids: list[str], relevant_ids: list[str], k: int) -> float:
    """Normalized Discounted Cumulative Gain at K with binary relevance."""
    if not relevant_ids:
        return 1.0 if not retrieved_ids else 0.0
    rel = set(relevant_ids)
    dcg = 0.0
    seen: set[str] = set()
    for idx, doc_id in enumerate(retrieved_ids[:k], start=1):
        if doc_id in rel and doc_id not in seen:
            seen.add(doc_id)
            dcg += 1.0 / math.log2(idx + 1)

    ideal_hits = min(k, len(rel))
    idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_hits + 1))
    return dcg / idcg if idcg > 0 else 0.0


def faithfulness_score(answer: str, context: str) -> float:
    """Token grounding ratio: fraction of answer content words supported in retrieved context."""
    ans_words = {w.lower() for w in _WORD_RE.findall(answer) if len(w) > 3}
    if not ans_words:
        return 1.0
    ctx_words = {w.lower() for w in _WORD_RE.findall(context)}
    return len(ans_words & ctx_words) / len(ans_words)


def citation_correctness(cited_ids: list[str], authorized_retrieved_ids: list[str]) -> float:
    """Fraction of cited page IDs that were genuinely present in authorized context."""
    if not cited_ids:
        return 1.0
    allowed = set(authorized_retrieved_ids)
    return sum(1 for cid in cited_ids if cid in allowed) / len(cited_ids)


def percentile(values: list[float], p: float) -> float:
    """Compute percentile (0..100) from a list of floats."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((p / 100.0) * len(ordered))) - 1))
    return ordered[idx]
