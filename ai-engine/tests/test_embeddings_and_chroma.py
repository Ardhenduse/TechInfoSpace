"""Tests for OllamaEmbeddingProvider caching/batching and ChromaVectorStore."""

from pathlib import Path
from unittest.mock import patch

import pytest
from ai_engine.embeddings.cache import InMemoryEmbeddingCache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.vector_store.base import VectorRecord
from ai_engine.rag.vector_store.chroma_store import ChromaVectorStore


@pytest.mark.asyncio
async def test_ollama_provider_batches_and_uses_cache() -> None:
    cache = InMemoryEmbeddingCache()
    provider = OllamaEmbeddingProvider(
        model_name="embeddinggemma-2:latest",
        batch_size=2,
        cache=cache,
    )

    call_inputs: list[list[str]] = []

    async def fake_embed(inputs: list[str]) -> list[list[float]]:
        call_inputs.append(inputs)
        return [[float(len(t)), 1.0, 0.5] for t in inputs]

    with patch.object(provider, "_call_embed_api", side_effect=fake_embed):
        vecs1 = await provider.embed_documents(["alpha", "beta", "gamma"])
        assert len(vecs1) == 3
        assert len(call_inputs) == 2  # batches of 2 and 1

        # Second call for same texts should hit cache completely (0 new API calls)
        vecs2 = await provider.embed_documents(["alpha", "gamma"])
        assert len(vecs2) == 2
        assert len(call_inputs) == 2


@pytest.mark.asyncio
async def test_chroma_persistent_upsert_filter_and_delete(tmp_path: Path) -> None:
    store = ChromaVectorStore(persist_directory=str(tmp_path / "chroma"))
    col = "test_col_v1"
    await store.ensure_collection(col)

    await store.upsert_chunks(
        col,
        [
            VectorRecord(
                chunk_id="c1",
                text="Kubernetes deployment guide",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 1,
                },
            ),
            VectorRecord(
                chunk_id="c2",
                text="Old version chunk",
                embedding=[0.9, 0.1, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 0,
                },
            ),
            VectorRecord(
                chunk_id="c3",
                text="Other workspace doc",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": "ws2",
                    "space_id": "sp2",
                    "page_id": "pg2",
                    "page_version": 1,
                },
            ),
        ],
    )
    assert await store.count(col) == 3

    await store.delete_stale_versions(col, "pg1", keep_page_version=1)
    assert await store.count(col) == 2

    hits = await store.query_dense(
        col, [1.0, 0.0, 0.0], top_k=5, where={"workspace_id": "ws1"}
    )
    assert len(hits) == 1
    assert hits[0].chunk_id == "c1"

    await store.delete_by_page(col, "pg1")
    assert await store.count(col) == 1
