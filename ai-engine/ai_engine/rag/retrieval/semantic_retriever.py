"""Permission-aware semantic vector retriever (Phase 3)."""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import EmbeddingProvider, embed_query_for_tenant
from ai_engine.rag.vector_store.base import VectorStore, build_vector_where_filter

AclFilterFn = Callable[[list[UUID]], Awaitable[set[UUID]]]


@dataclass(frozen=True)
class RetrievedChunk:
    """Authorized retrieved chunk with source metadata."""

    chunk_id: str
    page_id: UUID
    space_id: UUID
    page_title: str
    section_title: str
    heading_path: str
    page_version: int
    text: str
    score: float
    metadata: dict[str, Any]


class SemanticRetriever:
    """Executes dense vector search followed by mandatory DB ACL validation."""

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        vector_store: VectorStore,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store

    async def search(
        self,
        db: AsyncSession,
        *,
        query: str,
        workspace_id: UUID,
        acl_filter: AclFilterFn,
        user_id: UUID | None = None,
        space_id: UUID | None = None,
        top_k: int = 10,
        candidate_multiplier: int = 4,
        on_step: Callable[[str, str, str, int | None], None] | None = None,
    ) -> list[RetrievedChunk]:
        """Embed query, fetch top candidates from VectorStore, and filter strictly via DB ACLs."""

        def _log(step: str, status: str, detail: str = "", duration_ms: int | None = None) -> None:
            if on_step is not None:
                on_step(step, status, detail, duration_ms)

        ver_row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()
        if ver_row is None:
            _log("index_check", "skipped", "No active RAG vector index", None)
            return []
        _log("index_check", "completed", f"Active index: {ver_row.chroma_collection}", None)

        t_emb = time.perf_counter()
        query_vec = await embed_query_for_tenant(
            self.embedding_provider, query, tenant_id=str(workspace_id)
        )
        _log(
            "query_embedding",
            "completed",
            f"Embedded query ({len(query_vec)} dims)",
            int((time.perf_counter() - t_emb) * 1000),
        )
        where_filter = build_vector_where_filter(
            workspace_id, space_id=space_id, user_id=user_id
        )

        t_dense = time.perf_counter()
        candidates = await self.vector_store.query_dense(
            str(ver_row.chroma_collection),
            query_vec,
            top_k=max(top_k * candidate_multiplier, 30),
            where=where_filter,
        )
        _log(
            "dense_search",
            "completed",
            f"{len(candidates)} vector candidates",
            int((time.perf_counter() - t_dense) * 1000),
        )
        if not candidates:
            return []

        t_acl = time.perf_counter()
        candidate_page_ids = list({UUID(str(c.metadata["page_id"])) for c in candidates})
        allowed_pages = await acl_filter(candidate_page_ids)
        _log(
            "acl_revalidation",
            "completed",
            f"{len(allowed_pages)}/{len(candidate_page_ids)} pages authorized",
            int((time.perf_counter() - t_acl) * 1000),
        )

        authorized: list[RetrievedChunk] = []
        for item in candidates:
            pid = UUID(str(item.metadata["page_id"]))
            if pid not in allowed_pages:
                continue
            authorized.append(
                RetrievedChunk(
                    chunk_id=item.chunk_id,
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
            )
            if len(authorized) >= top_k:
                break
        return authorized
