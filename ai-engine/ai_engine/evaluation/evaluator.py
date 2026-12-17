"""Automated RAG evaluation harness measuring retrieval quality, security, and latency."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ai_engine.evaluation.dataset import EvalCase
from ai_engine.evaluation.metrics import (
    citation_correctness,
    faithfulness_score,
    ndcg_at_k,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from ai_engine.rag.retrieval.semantic_retriever import RetrievedChunk

RetrieverFn = Callable[[str], Awaitable[list[RetrievedChunk]]]
GeneratorFn = Callable[[str, list[RetrievedChunk]], Awaitable[tuple[str, list[str]]]]


@dataclass(frozen=True)
class EvalSummary:
    """Aggregate metrics across all evaluated cases."""

    total_cases: int
    recall_at_k: float
    precision_at_k: float
    mrr: float
    ndcg_at_k: float
    faithfulness: float
    citation_accuracy: float
    unauthorized_leakages: int
    p50_retrieval_ms: float
    p95_retrieval_ms: float
    p50_e2e_ms: float
    p95_e2e_ms: float


class RagEvaluator:
    """Executes golden evaluation datasets and computes IR, grounding, and leakage metrics."""

    async def evaluate(
        self,
        cases: list[EvalCase],
        *,
        retriever_fn: RetrieverFn,
        generator_fn: GeneratorFn | None = None,
        k: int = 5,
    ) -> EvalSummary:
        if not cases:
            return EvalSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0)

        recalls: list[float] = []
        precisions: list[float] = []
        mrrs: list[float] = []
        ndcgs: list[float] = []
        faithfulness_scores: list[float] = []
        citation_scores: list[float] = []
        retrieval_latencies: list[float] = []
        e2e_latencies: list[float] = []
        leakages = 0

        for case in cases:
            t0 = time.perf_counter()
            chunks = await retriever_fn(case.query)
            t_ret = (time.perf_counter() - t0) * 1000.0
            retrieval_latencies.append(t_ret)

            retrieved_page_ids: list[str] = []
            for c in chunks:
                pid = str(c.page_id)
                if pid not in retrieved_page_ids:
                    retrieved_page_ids.append(pid)

            forbidden = set(case.forbidden_page_ids)
            if any(pid in forbidden for pid in retrieved_page_ids):
                leakages += 1

            recalls.append(recall_at_k(retrieved_page_ids, case.expected_page_ids, k))
            precisions.append(precision_at_k(retrieved_page_ids, case.expected_page_ids, k))
            mrrs.append(reciprocal_rank(retrieved_page_ids, case.expected_page_ids))
            ndcgs.append(ndcg_at_k(retrieved_page_ids, case.expected_page_ids, k))

            if generator_fn is not None:
                answer, cited_ids = await generator_fn(case.query, chunks)
                context_text = "\n".join(c.text for c in chunks)
                faithfulness_scores.append(faithfulness_score(answer, context_text))
                citation_scores.append(citation_correctness(cited_ids, retrieved_page_ids))
            else:
                faithfulness_scores.append(1.0)
                citation_scores.append(1.0)

            e2e_latencies.append((time.perf_counter() - t0) * 1000.0)

        n = len(cases)
        return EvalSummary(
            total_cases=n,
            recall_at_k=round(sum(recalls) / n, 4),
            precision_at_k=round(sum(precisions) / n, 4),
            mrr=round(sum(mrrs) / n, 4),
            ndcg_at_k=round(sum(ndcgs) / n, 4),
            faithfulness=round(sum(faithfulness_scores) / n, 4),
            citation_accuracy=round(sum(citation_scores) / n, 4),
            unauthorized_leakages=leakages,
            p50_retrieval_ms=round(percentile(retrieval_latencies, 50), 2),
            p95_retrieval_ms=round(percentile(retrieval_latencies, 95), 2),
            p50_e2e_ms=round(percentile(e2e_latencies, 50), 2),
            p95_e2e_ms=round(percentile(e2e_latencies, 95), 2),
        )
