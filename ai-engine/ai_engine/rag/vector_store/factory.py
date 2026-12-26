"""VectorStore provider factory (PostgreSQL pgvector by default, ChromaDB optional)."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_engine.rag.vector_store.base import VectorStore
from ai_engine.rag.vector_store.chroma_store import ChromaVectorStore
from ai_engine.rag.vector_store.pgvector_store import PgVectorStore


def build_vector_store(
    *,
    provider: str = "pgvector",
    database_url: str | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    chroma_host: str = "localhost",
    chroma_port: int = 8001,
) -> VectorStore:
    """Instantiate configured VectorStore (`pgvector` or `chroma`)."""
    if provider.strip().lower() == "chroma":
        return ChromaVectorStore(host=chroma_host, port=chroma_port)
    return PgVectorStore(database_url=database_url, session_factory=session_factory)
