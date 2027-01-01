"""Tests for QdrantVectorStore (in-memory Qdrant client, no Docker required)."""

import pytest
from ai_engine.rag.vector_store.base import VectorRecord, build_vector_where_filter
from ai_engine.rag.vector_store.factory import build_vector_store
from ai_engine.rag.vector_store.qdrant_store import QdrantVectorStore


def test_vector_store_factory_defaults_to_qdrant() -> None:
    store = build_vector_store()
    assert isinstance(store, QdrantVectorStore)


def test_vector_store_factory_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="Unsupported VECTOR_STORE_PROVIDER"):
        build_vector_store(provider="invalid_store")


@pytest.mark.asyncio
async def test_qdrant_upsert_idempotent_filter_and_delete() -> None:
    store = QdrantVectorStore(location=":memory:")
    col = "techinfospace_v1_qdrant_test"

    assert await store.health() is True
    await store.ensure_collection(col)
    assert await store.count(col) == 0
    assert await store.query_dense(col, [1.0, 0.0, 0.0], top_k=5) == []

    await store.upsert_chunks(
        col,
        [
            VectorRecord(
                chunk_id="page1:v1:c0",
                text="Kubernetes deployment guide",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 1,
                    "document_type": "page",
                    "owner_id": "u1",
                },
            ),
            VectorRecord(
                chunk_id="page1:v0:c0",
                text="Old version chunk",
                embedding=[0.9, 0.1, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 0,
                    "document_type": "page",
                    "owner_id": "u1",
                },
            ),
            VectorRecord(
                chunk_id="page1:att1:c0",
                text="Attached PDF spec",
                embedding=[0.85, 0.15, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 0,
                    "document_type": "attachment",
                    "owner_id": "u1",
                },
            ),
            VectorRecord(
                chunk_id="udoc:u1:c0",
                text="Private user note",
                embedding=[0.95, 0.05, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "u1",
                    "page_id": "ud1",
                    "page_version": 1,
                    "document_type": "user_document",
                    "owner_id": "u1",
                },
            ),
            VectorRecord(
                chunk_id="page2:v1:c0",
                text="Other workspace doc",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": "ws2",
                    "space_id": "sp2",
                    "page_id": "pg2",
                    "page_version": 1,
                    "document_type": "page",
                    "owner_id": "u2",
                },
            ),
        ],
    )
    assert await store.count(col) == 5

    # Re-upserting same chunk_id updates in place without creating duplicates
    await store.upsert_chunks(
        col,
        [
            VectorRecord(
                chunk_id="page1:v1:c0",
                text="Kubernetes deployment guide updated",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": "ws1",
                    "space_id": "sp1",
                    "page_id": "pg1",
                    "page_version": 1,
                    "document_type": "page",
                    "owner_id": "u1",
                },
            )
        ],
    )
    assert await store.count(col) == 5

    # Deleting stale page versions removes v0 page chunk but keeps v1 page AND attachment
    await store.delete_stale_versions(col, "pg1", keep_page_version=1)
    assert await store.count(col) == 4

    # Private user document visible to owner u1, hidden from u2 and anonymous
    u1_hits = await store.query_dense(
        col,
        [1.0, 0.0, 0.0],
        top_k=10,
        where=build_vector_where_filter("ws1", user_id="u1"),
    )
    assert {h.chunk_id for h in u1_hits} == {"page1:v1:c0", "page1:att1:c0", "udoc:u1:c0"}
    assert u1_hits[0].chunk_id == "page1:v1:c0"
    assert u1_hits[0].text == "Kubernetes deployment guide updated"
    assert "_chunk_text" not in u1_hits[0].metadata

    u2_hits = await store.query_dense(
        col,
        [1.0, 0.0, 0.0],
        top_k=10,
        where=build_vector_where_filter("ws1", user_id="u2"),
    )
    assert {h.chunk_id for h in u2_hits} == {"page1:v1:c0", "page1:att1:c0"}

    # Metadata patch updates payload for all chunks belonging to pg1
    await store.update_metadata_by_page(col, "pg1", {"page_title": "K8s Guide"})
    patched_hits = await store.query_dense(
        col, [1.0, 0.0, 0.0], top_k=5, where={"page_id": "pg1"}
    )
    assert patched_hits
    assert all(h.metadata.get("page_title") == "K8s Guide" for h in patched_hits)

    # Space filter narrows down to sp1
    sp1_hits = await store.query_dense(
        col,
        [1.0, 0.0, 0.0],
        top_k=10,
        where=build_vector_where_filter("ws1", space_id="sp1", user_id="u1"),
    )
    assert {h.chunk_id for h in sp1_hits} == {"page1:v1:c0", "page1:att1:c0"}

    # delete_by_page removes both page chunks and attachments for pg1
    await store.delete_by_page(col, "pg1")
    assert await store.count(col) == 2

    await store.dispose()

