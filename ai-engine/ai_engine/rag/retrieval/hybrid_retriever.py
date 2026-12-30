"""Hybrid retrieval combining dense vectors, BM25/FTS, RRF, ACL revalidation, and reranking."""

import asyncio
import hashlib
import json
import time
from collections.abc import Callable
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import EmbeddingProvider, embed_query_for_tenant
from ai_engine.rag.retrieval.keyword_retriever import KeywordCandidate, KeywordRetriever
from ai_engine.rag.retrieval.query_processor import QueryProcessor
from ai_engine.rag.retrieval.reranker import (
    LexicalCrossEncoderFallback,
    RerankCandidate,
    Reranker,
)
from ai_engine.rag.retrieval.semantic_retriever import AclFilterFn, RetrievedChunk
from ai_engine.rag.vector_store.base import (
    VectorQueryResult,
    VectorStore,
    build_vector_where_filter,
)


def _cache_key(
    workspace_id: UUID,
    perm_epoch: str,
    user_id: UUID | None,
    query: str,
    space_id: UUID | None,
    top_k: int,
) -> str:
    raw = f"{workspace_id}:{space_id or 'all'}:{top_k}:{query.strip().lower()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"ragq:{workspace_id}:{perm_epoch}:{user_id or 'anon'}:{digest}"


class HybridRetriever:
    """Executes parallel dense + lexical retrieval, RRF fusion, ACL validation, and reranking."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        vector_store: VectorStore,
        keyword_retriever: KeywordRetriever | None = None,
        query_processor: QueryProcessor | None = None,
        reranker: Reranker | None = None,
        redis_url: str | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self.keyword_retriever = keyword_retriever or KeywordRetriever()
        self.query_processor = query_processor or QueryProcessor()
        self.reranker = reranker or LexicalCrossEncoderFallback()
        self.redis_url = redis_url
        self.rrf_k = rrf_k

    async def _get_perm_epoch(self, workspace_id: UUID) -> str:
        if not self.redis_url:
            return "0"
        try:
            client = aioredis.from_url(
                self.redis_url, decode_responses=True, socket_connect_timeout=1.0
            )
            val = await client.get(f"perm_epoch:{workspace_id}")
            await client.aclose()
            return str(val or "0")
        except Exception:
            return "0"

    async def _get_cached(self, key: str) -> list[RetrievedChunk] | None:
        if not self.redis_url:
            return None
        try:
            client = aioredis.from_url(
                self.redis_url, decode_responses=True, socket_connect_timeout=1.0
            )
            raw = await client.get(key)
            await client.aclose()
            if not raw:
                return None
            items = json.loads(raw)
            return [
                RetrievedChunk(
                    chunk_id=item["chunk_id"],
                    page_id=UUID(item["page_id"]),
                    space_id=UUID(item["space_id"]),
                    page_title=item["page_title"],
                    section_title=item["section_title"],
                    heading_path=item["heading_path"],
                    page_version=int(item["page_version"]),
                    text=item["text"],
                    score=float(item["score"]),
                    metadata=item.get("metadata", {}),
                )
                for item in items
            ]
        except Exception:
            return None

    async def _set_cached(self, key: str, chunks: list[RetrievedChunk], ttl: int = 120) -> None:
        if not self.redis_url or not chunks:
            return
        try:
            payload = [
                {
                    "chunk_id": c.chunk_id,
                    "page_id": str(c.page_id),
                    "space_id": str(c.space_id),
                    "page_title": c.page_title,
                    "section_title": c.section_title,
                    "heading_path": c.heading_path,
                    "page_version": c.page_version,
                    "text": c.text,
                    "score": c.score,
                    "metadata": c.metadata,
                }
                for c in chunks
            ]
            client = aioredis.from_url(
                self.redis_url, decode_responses=True, socket_connect_timeout=1.0
            )
            await client.set(key, json.dumps(payload), ex=ttl)
            await client.aclose()
        except Exception:
            return

    async def search(
        self,
        db: AsyncSession,
        *,
        query: str,
        workspace_id: UUID,
        acl_filter: AclFilterFn,
        user_id: UUID | None = None,
        space_id: UUID | None = None,
        top_k: int = 8,
        candidate_k: int = 40,
        exact_phrase: bool = False,
        min_score: float = 0.0,
        on_step: Callable[[str, str, str, int | None], None] | None = None,
    ) -> list[RetrievedChunk]:
        """Run hybrid search with RRF, strict ACL filtering, deduplication, and reranking."""

        def _log(step: str, status: str, detail: str = "", duration_ms: int | None = None) -> None:
            if on_step is not None:
                on_step(step, status, detail, duration_ms)

        t_q = time.perf_counter()
        processed = await self.query_processor.process(query)
        q_ms = int((time.perf_counter() - t_q) * 1000)
        if not processed.requires_rag:
            _log(
                "query_classification",
                "skipped",
                f"intent={processed.intent} (RAG skipped for conversational query)",
                q_ms,
            )
            return []

        rewrite_note = (
            f" -> '{processed.rewritten}'"
            if processed.rewritten != processed.original.strip()
            else ""
        )
        _log(
            "query_classification",
            "completed",
            (
                f"intent={processed.intent}, weights(dense={processed.dense_weight}, "
                f"keyword={processed.keyword_weight}){rewrite_note}"
            ),
            q_ms,
        )

        perm_epoch = await self._get_perm_epoch(workspace_id)
        cache_k = _cache_key(
            workspace_id, perm_epoch, user_id, processed.rewritten, space_id, top_k
        )
        if not exact_phrase:
            t_cache = time.perf_counter()
            cached = await self._get_cached(cache_k)
            cache_ms = int((time.perf_counter() - t_cache) * 1000)
            if cached is not None:
                _log(
                    "cache_lookup",
                    "completed",
                    f"Redis cache hit ({len(cached)} chunks, perm_epoch={perm_epoch})",
                    cache_ms,
                )
                return cached
            _log(
                "cache_lookup",
                "completed",
                (
                    f"Cache miss (perm_epoch={perm_epoch})"
                    if self.redis_url
                    else "Cache disabled (no Redis)"
                ),
                cache_ms,
            )
        else:
            _log("cache_lookup", "skipped", "Bypassed for exact_phrase query", None)

        ver_row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()
        if ver_row is None:
            _log("index_check", "skipped", "No active RAG vector index; using keyword FTS only", None)
        else:
            _log("index_check", "completed", f"Active index: {ver_row.chroma_collection}", None)

        where_filter = build_vector_where_filter(
            workspace_id, space_id=space_id, user_id=user_id
        )

        async def _run_dense() -> list[VectorQueryResult]:
            if ver_row is None:
                _log("query_embedding", "skipped", "No active RAG vector index", None)
                _log("dense_search", "skipped", "0 vector candidates", None)
                return []
            t_emb = time.perf_counter()
            vec = await embed_query_for_tenant(
                self.embedding_provider, processed.rewritten, tenant_id=str(workspace_id)
            )
            emb_ms = int((time.perf_counter() - t_emb) * 1000)
            _log("query_embedding", "completed", f"Embedded query ({len(vec)} dims)", emb_ms)

            t_dense = time.perf_counter()
            hits = await self.vector_store.query_dense(
                str(ver_row.chroma_collection),
                vec,
                top_k=candidate_k,
                where=where_filter,
            )
            dense_ms = int((time.perf_counter() - t_dense) * 1000)
            top_score = f", top_score={hits[0].score:.3f}" if hits else ""
            _log("dense_search", "completed", f"{len(hits)} vector candidates{top_score}", dense_ms)
            return hits

        async def _run_keyword() -> list[KeywordCandidate]:
            t_kw = time.perf_counter()
            kw_hits = await self.keyword_retriever.search(
                db,
                query=processed.rewritten,
                workspace_id=workspace_id,
                space_id=space_id,
                top_k=candidate_k,
                exact_phrase=exact_phrase,
            )
            kw_ms = int((time.perf_counter() - t_kw) * 1000)
            _log("keyword_search", "completed", f"{len(kw_hits)} FTS keyword candidates", kw_ms)
            return kw_hits

        dense_results, keyword_results = await asyncio.gather(_run_dense(), _run_keyword())

        # Build unified candidate map keyed by chunk_id
        rrf_scores: dict[str, float] = {}
        chunk_map: dict[str, RetrievedChunk] = {}
        page_to_best_chunk: dict[UUID, str] = {}

        for rank, item in enumerate(dense_results, start=1):
            pid = UUID(str(item.metadata["page_id"]))
            cid = item.chunk_id
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (
                processed.dense_weight / (self.rrf_k + rank)
            )
            chunk_map[cid] = RetrievedChunk(
                chunk_id=cid,
                page_id=pid,
                space_id=UUID(str(item.metadata["space_id"])),
                page_title=str(item.metadata.get("page_title", "")),
                section_title=str(item.metadata.get("section_title", "")),
                heading_path=str(item.metadata.get("heading_path", "")),
                page_version=int(item.metadata.get("page_version", 1)),
                text=item.text,
                score=item.score,
                metadata=item.metadata,
            )
            page_to_best_chunk.setdefault(pid, cid)

        for rank, kw_item in enumerate(keyword_results, start=1):
            cid = page_to_best_chunk.get(kw_item.page_id) or f"kw:{kw_item.page_id}"
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (
                processed.keyword_weight / (self.rrf_k + rank)
            )
            if cid not in chunk_map:
                chunk_map[cid] = RetrievedChunk(
                    chunk_id=cid,
                    page_id=kw_item.page_id,
                    space_id=kw_item.space_id,
                    page_title=kw_item.page_title,
                    section_title=kw_item.page_title,
                    heading_path=kw_item.page_title,
                    page_version=1,
                    text=kw_item.snippet,
                    score=kw_item.score,
                    metadata={"source": "keyword_fts"},
                )

        if not chunk_map:
            _log("rrf_fusion", "completed", "0 candidate chunks found", None)
            return []

        _log(
            "rrf_fusion",
            "completed",
            f"Fused {len(chunk_map)} unique chunks (rrf_k={self.rrf_k})",
            None,
        )

        # Mandatory PostgreSQL ACL revalidation before reranking or LLM exposure
        t_acl = time.perf_counter()
        all_page_ids = list({c.page_id for c in chunk_map.values()})
        allowed_pages = await acl_filter(all_page_ids)
        acl_ms = int((time.perf_counter() - t_acl) * 1000)

        authorized_candidates = [
            chunk for chunk in chunk_map.values() if chunk.page_id in allowed_pages
        ]
        _log(
            "acl_revalidation",
            "completed",
            (
                f"{len(allowed_pages)}/{len(all_page_ids)} pages authorized "
                f"({len(authorized_candidates)} chunks kept)"
            ),
            acl_ms,
        )
        if not authorized_candidates:
            return []

        # Deduplicate identical normalized text blocks before reranking
        seen_texts: set[str] = set()
        deduped: list[RetrievedChunk] = []
        authorized_candidates.sort(
            key=lambda c: rrf_scores.get(c.chunk_id, 0.0), reverse=True
        )
        for cand in authorized_candidates:
            norm = " ".join(cand.text.split()).lower()
            if norm in seen_texts:
                continue
            seen_texts.add(norm)
            deduped.append(cand)

        _log(
            "deduplication",
            "completed",
            f"{len(authorized_candidates)} -> {len(deduped)} unique chunks",
            None,
        )

        t_rr = time.perf_counter()
        rerank_inputs = [
            RerankCandidate(
                chunk_id=c.chunk_id,
                text=c.text,
                base_score=rrf_scores.get(c.chunk_id, 0.0),
            )
            for c in deduped[:candidate_k]
        ]
        reranked = await self.reranker.rerank(
            processed.rewritten, rerank_inputs, top_k=top_k
        )
        rr_ms = int((time.perf_counter() - t_rr) * 1000)
        final_chunks: list[RetrievedChunk] = []
        for rr in reranked:
            if rr.score < min_score:
                continue
            base = chunk_map[rr.chunk_id]
            final_chunks.append(
                RetrievedChunk(
                    chunk_id=base.chunk_id,
                    page_id=base.page_id,
                    space_id=base.space_id,
                    page_title=base.page_title,
                    section_title=base.section_title,
                    heading_path=base.heading_path,
                    page_version=base.page_version,
                    text=base.text,
                    score=round(rr.score, 4),
                    metadata=base.metadata,
                )
            )

        top_titles = ", ".join(
            f"{c.page_title or 'Untitled'} ({c.score:.3f})" for c in final_chunks[:3]
        )
        _log(
            "reranking",
            "completed",
            f"Selected top {len(final_chunks)} chunks" + (f": {top_titles}" if top_titles else ""),
            rr_ms,
        )

        if not exact_phrase:
            await self._set_cached(cache_k, final_chunks)
        return final_chunks
