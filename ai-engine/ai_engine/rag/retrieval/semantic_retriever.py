"""Permission-aware semantic vector retriever (Phase 3)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import EmbeddingProvider
from ai_engine.rag.vector_store.base import VectorStore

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
        space_id: UUID | None = None,
        top_k: int = 10,
        candidate_multiplier: int = 4,
    ) -> list[RetrievedChunk]:
        """Embed query, fetch top candidates from VectorStore, and filter strictly via DB ACLs."""
        ver_row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()
        if ver_row is None:
            return []

        query_vec = await self.embedding_provider.embed_query(query)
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

        candidates = await self.vector_store.query_dense(
            str(ver_row.chroma_collection),
            query_vec,
            top_k=max(top_k * candidate_multiplier, 30),
            where=where_filter,
        )
        if not candidates:
            return []

        candidate_page_ids = list({UUID(str(c.metadata["page_id"])) for c in candidates})
        allowed_pages = await acl_filter(candidate_page_ids)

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
