"""Tests for PostgreSQL pgvector VectorStore, Docling HTTP parser, and attachment indexing."""

from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from ai_engine.embeddings.cache import InMemoryEmbeddingCache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser, is_parseable_document
from ai_engine.rag.vector_store.base import VectorRecord
from ai_engine.rag.vector_store.pgvector_store import PgVectorStore
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


async def _init_sqlite_tables(engine) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "CREATE TABLE workspaces (id TEXT PRIMARY KEY, name TEXT, slug TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE spaces (id TEXT PRIMARY KEY, workspace_id TEXT, "
                "is_private BOOLEAN NOT NULL)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE pages (id TEXT PRIMARY KEY, workspace_id TEXT, space_id TEXT, "
                "parent_id TEXT, title TEXT, status TEXT, version INTEGER, storage_rel_path TEXT, "
                "current_content_hash TEXT, owner_id TEXT, is_restricted BOOLEAN, "
                "deleted_at TEXT, created_at TEXT, updated_at TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE page_attachments (id TEXT PRIMARY KEY, page_id TEXT, filename TEXT, "
                "mime_type TEXT, byte_size INTEGER, sha256 TEXT, storage_rel_path TEXT, "
                "uploaded_by TEXT, created_at TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE page_restrictions (page_id TEXT, principal_type TEXT, "
                "principal_id TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE space_permissions (space_id TEXT, principal_type TEXT, "
                "principal_id TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE rag_index_versions (index_version TEXT PRIMARY KEY, "
                "embedding_model TEXT, embedding_dim INTEGER, chroma_collection TEXT, "
                "status TEXT, is_active BOOLEAN, document_count INTEGER, chunk_count INTEGER, "
                "activated_at TEXT, created_at TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE page_index_state (page_id TEXT PRIMARY KEY, index_version TEXT, "
                "indexed_version INTEGER, indexed_content_hash TEXT, chunk_count INTEGER, "
                "status TEXT, last_error TEXT, indexed_at TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE page_search_documents (page_id TEXT PRIMARY KEY, workspace_id TEXT, "
                "space_id TEXT, title TEXT, normalized_text TEXT, updated_at TEXT)"
            )
        )
        await conn.execute(
            text(
                "CREATE TABLE rag_vector_chunks (id TEXT PRIMARY KEY, collection_name TEXT, "
                "chunk_id TEXT, workspace_id TEXT, space_id TEXT, page_id TEXT, "
                "page_version INTEGER, document_type TEXT, attachment_id TEXT, "
                "chunk_text TEXT, metadata_json TEXT, embedding_json TEXT, updated_at TEXT)"
            )
        )


@pytest.mark.asyncio
async def test_pgvector_store_crud_filters_and_stale_versions() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    await _init_sqlite_tables(engine)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    store = PgVectorStore(session_factory=factory)
    assert await store.health() is True

    col = "techinfospace_v1_test"
    await store.ensure_collection(col)

    pid = str(uuid4())
    wid = str(uuid4())
    sid = str(uuid4())
    await store.upsert_chunks(
        col,
        [
            VectorRecord(
                chunk_id="c1",
                text="Architecture overview",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": wid,
                    "space_id": sid,
                    "page_id": pid,
                    "page_version": 1,
                    "document_type": "page",
                    "allowed_access_groups": f"workspace:{wid}",
                },
            ),
            VectorRecord(
                chunk_id="c2_v2",
                text="Updated architecture overview",
                embedding=[0.9, 0.1, 0.0],
                metadata={
                    "workspace_id": wid,
                    "space_id": sid,
                    "page_id": pid,
                    "page_version": 2,
                    "document_type": "page",
                    "allowed_access_groups": f"workspace:{wid}",
                },
            ),
            VectorRecord(
                chunk_id="att_1",
                text="PDF diagram specification",
                embedding=[0.8, 0.2, 0.0],
                metadata={
                    "workspace_id": wid,
                    "space_id": sid,
                    "page_id": pid,
                    "page_version": 1,
                    "document_type": "attachment",
                    "attachment_id": str(uuid4()),
                    "allowed_access_groups": f"workspace:{wid}",
                },
            ),
        ],
    )
    assert await store.count(col) == 3

    # Stale cleanup keeps page v2 and preserves attachment chunk
    await store.delete_stale_versions(col, pid, keep_page_version=2)
    assert await store.count(col) == 2

    hits = await store.query_dense(
        col,
        [1.0, 0.0, 0.0],
        top_k=5,
        where={"$and": [{"workspace_id": {"$eq": wid}}, {"space_id": {"$eq": sid}}]},
    )
    assert len(hits) == 2
    assert hits[0].chunk_id == "c2_v2"

    await store.update_metadata_by_page(col, pid, {"allowed_access_groups": "user:alice"})
    updated_hits = await store.query_dense(col, [1.0, 0.0, 0.0], top_k=1)
    assert updated_hits[0].metadata["allowed_access_groups"] == "user:alice"

    await store.delete_by_page(col, pid)
    assert await store.count(col) == 0
    await engine.dispose()


@pytest.mark.asyncio
async def test_docling_http_parser_and_attachment_indexing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert is_parseable_document("spec.pdf") is True
    assert is_parseable_document("run.exe") is False

    # Plain markdown parses directly without HTTP
    parser = DoclingHttpParser(base_url="http://docling.local:5001")
    assert await parser.parse_bytes(filename="note.md", data=b"# Hi\n\nBody") == "# Hi\n\nBody"

    # Mock Docling HTTP multipart response for PDF
    captured: dict[str, Any] = {}

    class _FakeAsyncClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeAsyncClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(self, url: str, **kwargs: Any) -> httpx.Response:
            captured["url"] = url
            captured["files"] = kwargs.get("files")
            return httpx.Response(
                status_code=200,
                json={"document": {"md_content": "# PDF Spec\n\nDocling parsed section."}},
            )

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    md_out = await parser.parse_bytes(
        filename="arch.pdf", data=b"%PDF-1.4 fake", mime_type="application/pdf"
    )
    assert "Docling parsed section." in md_out
    assert captured["url"] == "http://docling.local:5001/v1/convert/file"

    # Test attachment outbox indexing end-to-end into PgVectorStore
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    await _init_sqlite_tables(engine)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    wid = uuid4()
    sid = uuid4()
    pid = uuid4()
    aid = uuid4()
    owner_id = uuid4()
    att_rel = f"workspaces/{wid}/spaces/{sid}/pages/{pid}/attachments/{aid}_arch.pdf"
    att_path = tmp_path / att_rel
    att_path.parent.mkdir(parents=True, exist_ok=True)
    att_path.write_bytes(b"%PDF-1.4 binary")

    async with factory() as db:
        await db.execute(
            text("INSERT INTO spaces (id, workspace_id, is_private) VALUES (:id, :wid, 0)"),
            {"id": sid.hex, "wid": wid.hex},
        )
        await db.execute(
            text(
                "INSERT INTO pages (id, workspace_id, space_id, parent_id, title, status, "
                "version, storage_rel_path, current_content_hash, owner_id, is_restricted, "
                "deleted_at, created_at, updated_at) "
                "VALUES (:id, :wid, :sid, NULL, 'System Architecture', 'published', 1, 'x.md', "
                "'h', :oid, 0, NULL, '2026-01-01', '2026-01-01')"
            ),
            {"id": pid.hex, "wid": wid.hex, "sid": sid.hex, "oid": owner_id.hex},
        )
        await db.execute(
            text(
                "INSERT INTO page_attachments (id, page_id, filename, mime_type, byte_size, "
                "sha256, storage_rel_path, uploaded_by, created_at) "
                "VALUES (:id, :pid, 'arch.pdf', 'application/pdf', 15, 'sha', :rel, :oid, "
                "'2026-01-01')"
            ),
            {"id": aid.hex, "pid": pid.hex, "rel": att_rel, "oid": owner_id.hex},
        )
        await db.commit()

    async def fake_embed(texts: list[str]) -> list[list[float]]:
        return [[0.5, 0.5, 0.5, 0.5] for _ in texts]

    embedder = OllamaEmbeddingProvider(
        model_name="embeddinggemma-2:latest",
        cache=InMemoryEmbeddingCache(),
    )
    embedder.dimensions = 4
    monkeypatch.setattr(embedder, "_call_embed_api", fake_embed)
    store = PgVectorStore(session_factory=factory)
    indexing = IndexingService(
        storage_root=tmp_path,
        embedding_provider=embedder,
        vector_store=store,
        docling_parser=parser,
    )

    async with factory() as db:
        res = await indexing.handle_outbox_event(
            db,
            event_type="attachment.upserted",
            aggregate_type="attachment",
            aggregate_id=aid,
            workspace_id=wid,
            payload={"page_id": str(pid), "attachment_id": str(aid)},
        )
        await db.commit()

    assert res["status"] == "indexed_attachment"
    assert res["chunks"] >= 1
    hits = await store.query_dense("techinfospace_v1_embeddinggemma_2_latest", [0.5, 0.5, 0.5, 0.5])
    assert any(h.metadata.get("document_type") == "attachment" for h in hits)
    await engine.dispose()


@pytest.mark.asyncio
async def test_docling_http_parser_falls_back_to_async_on_504(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class _FakeAsyncFallbackClient:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        async def __aenter__(self) -> "_FakeAsyncFallbackClient":
            return self

        async def __aexit__(self, *_args: Any) -> None:
            return None

        async def post(self, url: str, **_kwargs: Any) -> httpx.Response:
            calls.append(f"POST {url}")
            if url.endswith("/v1/convert/file"):
                return httpx.Response(status_code=504, json={"detail": "sync timeout"})
            if url.endswith("/v1/convert/file/async"):
                return httpx.Response(
                    status_code=200,
                    json={"task_id": "task-123", "task_type": "convert", "task_status": "pending"},
                )
            raise AssertionError(f"Unexpected POST url: {url}")

        async def get(self, url: str, **_kwargs: Any) -> httpx.Response:
            calls.append(f"GET {url}")
            if url.endswith("/v1/status/poll/task-123"):
                return httpx.Response(
                    status_code=200,
                    json={"task_id": "task-123", "task_type": "convert", "task_status": "success"},
                )
            if url.endswith("/v1/result/task-123"):
                return httpx.Response(
                    status_code=200,
                    json={"document": {"md_content": "# Large PDF\n\nParsed via async fallback."}},
                )
            raise AssertionError(f"Unexpected GET url: {url}")

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncFallbackClient)
    parser = DoclingHttpParser(base_url="http://docling.local:5001")
    md = await parser.parse_bytes(
        filename="large.pdf", data=b"%PDF-1.4 large", mime_type="application/pdf"
    )
    assert "Parsed via async fallback." in md
    assert calls == [
        "POST http://docling.local:5001/v1/convert/file",
        "POST http://docling.local:5001/v1/convert/file/async",
        "GET http://docling.local:5001/v1/status/poll/task-123",
        "GET http://docling.local:5001/v1/result/task-123",
    ]
