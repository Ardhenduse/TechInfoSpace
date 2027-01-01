"""Permission-aware hybrid/semantic/keyword search service integrating ai-engine."""

import time
from collections.abc import Callable
from uuid import UUID

from ai_engine.embeddings.cache import build_embedding_cache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.retrieval.hybrid_retriever import HybridRetriever
from ai_engine.rag.retrieval.reranker import CrossEncoderReranker
from ai_engine.rag.retrieval.semantic_retriever import SemanticRetriever
from ai_engine.rag.vector_store.base import VectorStore
from ai_engine.rag.vector_store.factory import build_vector_store
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.connection import get_session_factory
from app.database.models.page import Page
from app.database.models.user import User
from app.schemas.search import SearchHit, SearchResponse
from app.services.acl_service import (
    filter_readable_rag_ids,
    require_workspace_role,
    resolve_page_access,
    verify_space_in_workspace,
)

_vector_store_override: VectorStore | None = None
_semantic_retriever_override: SemanticRetriever | None = None
_hybrid_retriever_override: HybridRetriever | None = None


def set_search_overrides(
    *,
    vector_store: VectorStore | None = None,
    semantic_retriever: SemanticRetriever | None = None,
    hybrid_retriever: HybridRetriever | None = None,
) -> None:
    """Allow dependency/test overrides for vector store or retrievers."""
    global _vector_store_override, _semantic_retriever_override, _hybrid_retriever_override
    _vector_store_override = vector_store
    _semantic_retriever_override = semantic_retriever
    _hybrid_retriever_override = hybrid_retriever


def _build_embedder_and_store() -> tuple[OllamaEmbeddingProvider, VectorStore]:
    settings = get_settings()
    embedder = OllamaEmbeddingProvider(
        base_url=settings.ollama_base_url,
        model_name=settings.ollama_embed_model,
        cache=build_embedding_cache(settings.redis_url),
    )
    store = _vector_store_override or build_vector_store(
        provider=settings.vector_store_provider,
        session_factory=get_session_factory(),
        qdrant_host=settings.qdrant_host,
        qdrant_port=settings.qdrant_port,
        qdrant_grpc_port=settings.qdrant_grpc_port,
        qdrant_api_key=settings.qdrant_api_key or None,
        qdrant_prefer_grpc=settings.qdrant_prefer_grpc,
        qdrant_url=settings.qdrant_url or None,
        chroma_host=settings.chroma_host,
        chroma_port=settings.chroma_port,
    )
    return embedder, store


def get_semantic_retriever() -> SemanticRetriever:
    """Build or return configured SemanticRetriever."""
    if _semantic_retriever_override is not None:
        return _semantic_retriever_override
    embedder, store = _build_embedder_and_store()
    return SemanticRetriever(embedding_provider=embedder, vector_store=store)


def get_hybrid_retriever() -> HybridRetriever:
    """Build or return configured HybridRetriever with cross-encoder reranking."""
    if _hybrid_retriever_override is not None:
        return _hybrid_retriever_override
    settings = get_settings()
    embedder, store = _build_embedder_and_store()
    return HybridRetriever(
        embedding_provider=embedder,
        vector_store=store,
        reranker=CrossEncoderReranker(),
        redis_url=settings.redis_url or None,
    )


async def search_workspace(
    db: AsyncSession,
    *,
    user: User,
    query: str,
    workspace_id: UUID,
    space_id: UUID | None = None,
    mode: str = "hybrid",
    exact_phrase: bool = False,
    limit: int = 10,
    on_step: Callable[[str, str, str, int | None], None] | None = None,
) -> SearchResponse:
    """Execute permission-aware hybrid, semantic, or keyword search."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    if space_id is not None:
        await verify_space_in_workspace(db, space_id=space_id, workspace_id=workspace_id)
    cleaned = query.strip()
    if not cleaned:
        return SearchResponse(query=query, mode=mode, total=0, hits=[])

    if mode == "keyword":
        t_kw = time.perf_counter()
        stmt = (
            select(Page)
            .where(
                Page.workspace_id == workspace_id,
                Page.deleted_at.is_(None),
                Page.status == "published",
                Page.title.ilike(f"%{cleaned}%"),
            )
            .limit(limit * 3)
        )
        if space_id is not None:
            stmt = stmt.where(Page.space_id == space_id)
        candidates = list((await db.scalars(stmt)).all())
        hits: list[SearchHit] = []
        for page in candidates:
            if (await resolve_page_access(db, user=user, page=page)).can_read:
                hits.append(
                    SearchHit(
                        page_id=page.id,
                        space_id=page.space_id,
                        page_title=page.title,
                        section_title=page.title,
                        heading_path=page.title,
                        page_version=page.version,
                        snippet=page.title,
                        score=1.0,
                    )
                )
                if len(hits) >= limit:
                    break
        if on_step is not None:
            on_step(
                "keyword_search",
                "completed",
                f"{len(hits)} title matches",
                int((time.perf_counter() - t_kw) * 1000),
            )
        return SearchResponse(query=cleaned, mode=mode, total=len(hits), hits=hits)

    async def _acl_filter(page_ids: list[UUID]) -> set[UUID]:
        return await filter_readable_rag_ids(
            db, user=user, resource_ids=page_ids, workspace_id=workspace_id
        )

    step_kwargs = {"on_step": on_step} if on_step is not None else {}
    if mode == "semantic":
        chunks = await get_semantic_retriever().search(
            db,
            query=cleaned,
            workspace_id=workspace_id,
            user_id=user.id,
            space_id=space_id,
            acl_filter=_acl_filter,
            top_k=limit,
            **step_kwargs,
        )
    else:
        chunks = await get_hybrid_retriever().search(
            db,
            query=cleaned,
            workspace_id=workspace_id,
            user_id=user.id,
            space_id=space_id,
            acl_filter=_acl_filter,
            top_k=limit,
            exact_phrase=exact_phrase,
            **step_kwargs,
        )

    hits = [
        SearchHit(
            page_id=c.page_id,
            space_id=c.space_id,
            page_title=c.page_title,
            section_title=c.section_title,
            heading_path=c.heading_path,
            page_version=c.page_version,
            snippet=c.text[:400],
            score=round(c.score, 4),
            chunk_id=c.chunk_id,
            document_type=str(c.metadata.get("document_type", "page")),
        )
        for c in chunks
    ]
    return SearchResponse(query=cleaned, mode=mode, total=len(hits), hits=hits)
