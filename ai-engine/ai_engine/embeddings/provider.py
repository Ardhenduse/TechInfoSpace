"""Embedding provider abstraction allowing Ollama or local Hugging Face models."""

import inspect
from typing import Protocol


class EmbeddingProvider(Protocol):
    """Protocol for local embedding backends."""

    model_name: str
    model_version: str
    dimensions: int

    async def warmup(self) -> int:
        """Verify model availability and return embedding vector dimensions."""
        ...

    async def embed_documents(
        self, texts: list[str], *, tenant_id: str | None = None
    ) -> list[list[float]]:
        """Generate dense vector embeddings for a batch of document chunks."""
        ...

    async def embed_query(self, query: str, *, tenant_id: str | None = None) -> list[float]:
        """Generate a dense vector embedding for a search query."""
        ...


async def embed_documents_for_tenant(
    provider: EmbeddingProvider, texts: list[str], *, tenant_id: str | None = None
) -> list[list[float]]:
    """Invoke embed_documents passing tenant_id when supported by the provider."""
    params = inspect.signature(provider.embed_documents).parameters
    if "tenant_id" in params:
        return await provider.embed_documents(texts, tenant_id=tenant_id)
    return await provider.embed_documents(texts)


async def embed_query_for_tenant(
    provider: EmbeddingProvider, query: str, *, tenant_id: str | None = None
) -> list[float]:
    """Invoke embed_query passing tenant_id when supported by the provider."""
    params = inspect.signature(provider.embed_query).parameters
    if "tenant_id" in params:
        return await provider.embed_query(query, tenant_id=tenant_id)
    return await provider.embed_query(query)
