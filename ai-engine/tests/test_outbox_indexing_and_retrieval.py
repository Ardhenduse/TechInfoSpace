"""End-to-end Phase 3 test: OutboxWorker -> IndexingService -> SemanticRetriever + ACLs."""

from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from ai_engine.rag.indexing.indexing_service import IndexingService, compute_sha256_str
from ai_engine.rag.retrieval.semantic_retriever import SemanticRetriever
from ai_engine.rag.vector_store.base import InMemoryVectorStore
from ai_engine.workers.outbox_worker import OutboxWorker, _format_job_error
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


class FakeEmbeddingProvider:
    model_name = "embeddinggemma-2:latest"
    model_version = "embeddinggemma-2:latest"
    dimensions = 3

    async def warmup(self) -> int:
        return 3

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [await self.embed_query(t) for t in texts]

    async def embed_query(self, query: str) -> list[float]:
        lower = query.lower()
        return [
            1.0 if "oauth" in lower or "auth" in lower else 0.1,
            1.0 if "billing" in lower else 0.1,
            0.5,
        ]


async def _init_sqlite_schema(engine) -> None:
    stmts = [
        "CREATE TABLE spaces (id TEXT PRIMARY KEY, workspace_id TEXT, is_private INTEGER)",
        (
            "CREATE TABLE space_permissions (id TEXT PRIMARY KEY, space_id TEXT, "
            "principal_type TEXT, principal_id TEXT, role TEXT)"
        ),
        (
            "CREATE TABLE pages (id TEXT PRIMARY KEY, workspace_id TEXT, space_id TEXT, "
            "parent_id TEXT, title TEXT, status TEXT, version INTEGER, storage_rel_path TEXT, "
            "current_content_hash TEXT, owner_id TEXT, is_restricted INTEGER, deleted_at TEXT, "
            "created_at TEXT, updated_at TEXT)"
        ),
        (
            "CREATE TABLE page_restrictions (id TEXT PRIMARY KEY, page_id TEXT, "
            "principal_type TEXT, principal_id TEXT, access_level TEXT)"
        ),
        (
            "CREATE TABLE rag_index_versions (index_version TEXT PRIMARY KEY, "
            "embedding_model TEXT, embedding_dim INTEGER, chroma_collection TEXT, status TEXT, "
            "is_active INTEGER, document_count INTEGER, chunk_count INTEGER, "
            "activated_at TEXT, created_at TEXT)"
        ),
        (
            "CREATE TABLE page_index_state (page_id TEXT PRIMARY KEY, index_version TEXT, "
            "indexed_version INTEGER, indexed_content_hash TEXT, chunk_count INTEGER, "
            "status TEXT, last_error TEXT, indexed_at TEXT)"
        ),
        (
            "CREATE TABLE page_search_documents (page_id TEXT PRIMARY KEY, workspace_id TEXT, "
            "space_id TEXT, title TEXT, normalized_text TEXT, updated_at TEXT)"
        ),
        (
            "CREATE TABLE outbox_events (id TEXT PRIMARY KEY, aggregate_type TEXT, "
            "aggregate_id TEXT, workspace_id TEXT, event_type TEXT, payload TEXT, "
            "idempotency_key TEXT UNIQUE, status TEXT, attempts INTEGER, max_attempts INTEGER, "
            "next_retry_at TEXT, locked_at TEXT, locked_by TEXT, last_error TEXT, "
            "processed_at TEXT, created_at TEXT)"
        ),
    ]
    async with engine.begin() as conn:
        for s in stmts:
            await conn.execute(text(s))


@pytest.mark.asyncio
async def test_outbox_worker_indexing_idempotency_acl_and_deletion(tmp_path: Path) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    await _init_sqlite_schema(engine)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    storage_root = tmp_path / "storage"
    wid, sid = uuid4(), uuid4()
    p1_id, p2_id, owner_id = uuid4(), uuid4(), uuid4()

    p1_rel = f"workspaces/{wid}/spaces/{sid}/pages/{p1_id}/content.md"
    p2_rel = f"workspaces/{wid}/spaces/{sid}/pages/{p2_id}/content.md"
    (storage_root / p1_rel).parent.mkdir(parents=True, exist_ok=True)
    (storage_root / p2_rel).parent.mkdir(parents=True, exist_ok=True)

    p1_md = "# OAuth Guide\n\nRotate refresh tokens securely."
    p2_md = "# Restricted Billing\n\nConfidential billing keys."
    (storage_root / p1_rel).write_text(p1_md, encoding="utf-8")
    (storage_root / p2_rel).write_text(p2_md, encoding="utf-8")

    async with factory() as db:
        await db.execute(
            text("INSERT INTO spaces VALUES (:id, :wid, 0)"),
            {"id": sid.hex, "wid": wid.hex},
        )
        for pid, title, rel, md, restr in [
            (p1_id, "OAuth Guide", p1_rel, p1_md, 0),
            (p2_id, "Restricted Billing", p2_rel, p2_md, 1),
        ]:
            await db.execute(
                text(
                    "INSERT INTO pages VALUES (:id, :wid, :sid, NULL, :title, 'published', 1, "
                    ":rel, :h, :oid, :restr, NULL, '2026-12-17', '2026-12-17')"
                ),
                {
                    "id": pid.hex,
                    "wid": wid.hex,
                    "sid": sid.hex,
                    "title": title,
                    "rel": rel,
                    "h": compute_sha256_str(md),
                    "oid": owner_id.hex,
                    "restr": restr,
                },
            )
            await db.execute(
                text(
                    "INSERT INTO outbox_events VALUES (:eid, 'page', :pid, :wid, 'page.upserted', "
                    "'{}', :ikey, 'pending', 0, 5, '2020-01-01 00:00:00', NULL, NULL, NULL, NULL, "
                    "'2026-12-17 00:00:00')"
                ),
                {"eid": uuid4().hex, "pid": pid.hex, "wid": wid.hex, "ikey": f"k:{pid}"},
            )
        await db.commit()

    embedder = FakeEmbeddingProvider()
    vstore = InMemoryVectorStore()
    indexing = IndexingService(
        storage_root=storage_root, embedding_provider=embedder, vector_store=vstore
    )
    worker = OutboxWorker(session_factory=factory, indexing_service=indexing)

    processed = await worker.run_batch()
    assert processed == 2
    assert await vstore.count("techinfospace_v1_embeddinggemma_2_latest") == 2

    # Idempotency check: re-running index_page without changes skips re-embedding
    async with factory() as db:
        res = await indexing.index_page(db, page_id=p1_id)
        assert res["status"] == "skipped_unchanged"

        # Permission-aware semantic search filters out p2_id when user cannot access it
        retriever = SemanticRetriever(embedding_provider=embedder, vector_store=vstore)

        async def acl_only_p1(_: list):
            return {p1_id}

        hits = await retriever.search(
            db, query="OAuth and billing", workspace_id=wid, acl_filter=acl_only_p1, top_k=5
        )
        assert len(hits) == 1
        assert hits[0].page_id == p1_id

        # Deletion removes vectors cleanly
        await indexing.delete_page_from_index(db, page_id=p1_id)
        await db.commit()

    assert await vstore.count("techinfospace_v1_embeddinggemma_2_latest") == 1
    await engine.dispose()


def test_format_job_error_includes_request_url() -> None:
    req = httpx.Request("POST", "http://localhost:11434/api/embed")
    exc = httpx.ConnectError("All connection attempts failed", request=req)
    formatted = _format_job_error(exc)
    assert "All connection attempts failed" in formatted
    assert "http://localhost:11434/api/embed" in formatted


@pytest.mark.asyncio
async def test_ensure_active_index_version_handles_conflict(tmp_path: Path) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    await _init_sqlite_schema(engine)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with factory() as db:
        # Simulate an inactive/concurrent pre-existing row for the same index_version key
        await db.execute(
            text(
                "INSERT INTO rag_index_versions "
                "(index_version, embedding_model, embedding_dim, chroma_collection, "
                "status, is_active, document_count, chunk_count, activated_at, created_at) "
                "VALUES ('v1_embeddinggemma_2_latest', 'embeddinggemma-2:latest', 3, "
                "'techinfospace_v1_embeddinggemma_2_latest', 'inactive', 0, 0, 0, "
                "'2026-12-26', '2026-12-26')"
            )
        )
        await db.commit()

    indexing = IndexingService(
        storage_root=tmp_path / "storage",
        embedding_provider=FakeEmbeddingProvider(),
        vector_store=InMemoryVectorStore(),
    )
    async with factory() as db:
        ver, col = await indexing.ensure_active_index_version(db)
        assert ver == "v1_embeddinggemma_2_latest"
        assert col == "techinfospace_v1_embeddinggemma_2_latest"
    await engine.dispose()
