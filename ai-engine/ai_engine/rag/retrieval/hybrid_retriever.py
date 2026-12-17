"""Hybrid retrieval combining dense vectors, BM25/FTS, RRF, ACL revalidation, and reranking."""

import asyncio
import hashlib
import json
from typing import Any
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import EmbeddingProvider
from ai_engine.rag.retrieval.keyword_retriever import KeywordRetriever
from ai_engine.rag.retrieval.query_processor import QueryProcessor
from ai_engine.rag.retrieval.reranker import (
    LexicalCrossEncoderFallback,
    RerankCandidate,
    Reranker,
)
from ai_engine.rag.retrieval.semantic_retriever import AclFilterFn, RetrievedChunk
from ai_engine.rag.vector_store.base import VectorQueryResult, VectorStore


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
    ) -> list[RetrievedChunk]:
        """Run hybrid search with RRF, strict ACL filtering, deduplication, and reranking."""
        processed = await self.query_processor.process(query)
        if not processed.requires_rag:
            return []

        perm_epoch = await self._get_perm_epoch(workspace_id)
        cache_k = _cache_key(
            workspace_id, perm_epoch, user_id, processed.rewritten, space_id, top_k
        )
        if not exact_phrase:
            cached = await self._get_cached(cache_k)
            if cached is not None:
                return cached

        ver_row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()

        where_filter: dict[str, Any]
        if space_id is not None:
            where_filter = {
                "$and": [
                    {"workspace_id": {"$eq": str(workspace_id)}},
                    {"space_id": {"$eq": str(space_id)}},
                ]
            }
        else:
            where_filter = {"workspace_id": str(workspace_id)}

        async def _run_dense() -> list[VectorQueryResult]:
            if ver_row is None:
                return []
            vec = await self.embedding_provider.embed_query(processed.rewritten)
            return await self.vector_store.query_dense(
                str(ver_row.chroma_collection),
                vec,
                top_k=candidate_k,
                where=where_filter,
            )

        dense_results, keyword_results = await asyncio.gather(
            _run_dense(),
            self.keyword_retriever.search(
                db,
                query=processed.rewritten,
                workspace_id=workspace_id,
                space_id=space_id,
                top_k=candidate_k,
                exact_phrase=exact_phrase,
            ),
        )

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
            return []

        # Mandatory PostgreSQL ACL revalidation before reranking or LLM exposure
        all_page_ids = list({c.page_id for c in chunk_map.values()})
        allowed_pages = await acl_filter(all_page_ids)

        authorized_candidates = [
            chunk for chunk in chunk_map.values() if chunk.page_id in allowed_pages
        ]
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

        if not exact_phrase:
            await self._set_cached(cache_k, final_chunks)
        return final_chunks
