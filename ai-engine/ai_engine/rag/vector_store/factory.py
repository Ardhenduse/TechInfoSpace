"""VectorStore provider factory (Qdrant primary, PostgreSQL pgvector secondary, ChromaDB optional)."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_engine.rag.vector_store.base import VectorStore
from ai_engine.rag.vector_store.chroma_store import ChromaVectorStore
from ai_engine.rag.vector_store.pgvector_store import PgVectorStore
from ai_engine.rag.vector_store.qdrant_store import QdrantVectorStore


def build_vector_store(
    *,
    provider: str = "qdrant",
    database_url: str | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    qdrant_host: str = "localhost",
    qdrant_port: int = 6333,
    qdrant_grpc_port: int = 6334,
    qdrant_api_key: str | None = None,
    qdrant_prefer_grpc: bool = False,
    qdrant_url: str | None = None,
    qdrant_path: str | None = None,
    chroma_host: str = "localhost",
    chroma_port: int = 8001,
) -> VectorStore:
    """Instantiate configured VectorStore (`qdrant`, `pgvector`, or `chroma`)."""
    normalized = provider.strip().lower()
    if normalized == "qdrant":
        return QdrantVectorStore(
            host=qdrant_host,
            port=qdrant_port,
            grpc_port=qdrant_grpc_port,
            api_key=qdrant_api_key,
            prefer_grpc=qdrant_prefer_grpc,
            url=qdrant_url,
            path=qdrant_path,
        )
    if normalized == "pgvector":
        return PgVectorStore(database_url=database_url, session_factory=session_factory)
    if normalized == "chroma":
        return ChromaVectorStore(host=chroma_host, port=chroma_port)
    raise ValueError(
        f"Unsupported VECTOR_STORE_PROVIDER={provider!r}. Expected 'qdrant', 'pgvector', or 'chroma'."
    )
