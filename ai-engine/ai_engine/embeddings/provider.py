"""Embedding provider abstraction allowing Ollama or local Hugging Face models."""

from typing import Protocol


class EmbeddingProvider(Protocol):
    """Protocol for local embedding backends."""

    model_name: str
    model_version: str
    dimensions: int

    async def warmup(self) -> int:
        """Verify model availability and return embedding vector dimensions."""
        ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate dense vector embeddings for a batch of document chunks."""
        ...

    async def embed_query(self, query: str) -> list[float]:
        """Generate a dense vector embedding for a search query."""
        ...
