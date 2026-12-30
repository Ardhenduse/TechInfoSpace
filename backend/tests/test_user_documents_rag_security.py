"""Security & RAG lifecycle tests for private per-user uploaded documents."""

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from ai_engine.agents.coordinator import RovoOrchestrator
from ai_engine.embeddings.cache import InMemoryEmbeddingCache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser
from ai_engine.rag.retrieval.hybrid_retriever import HybridRetriever
from ai_engine.rag.retrieval.reranker import CrossEncoderReranker
from ai_engine.rag.retrieval.semantic_retriever import SemanticRetriever
from ai_engine.rag.vector_store.base import InMemoryVectorStore
from app.services import rovo_service, search_service, user_document_service
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


class _ContextEchoLlm(BaseLlm):
    model: str = "fake-rovo-sec"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        user_text = ""
        for content in llm_request.contents:
            for part in content.parts or []:
                if getattr(part, "text", None):
                    user_text += part.text + "\n"
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=f"Echo context checked: {user_text[:120]}")],
            ),
            partial=False,
        )


@pytest.mark.asyncio
async def test_user_document_upload_rag_delete_and_strict_user_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage_dir = tmp_path / "storage"
    vector_store = InMemoryVectorStore()

    async def fake_embed_docs(texts: list[str]) -> list[list[float]]:
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            if "secret" in low or "alpha" in low or "salary" in low:
                vecs.append([0.99, 0.01, 0.0])
            else:
                vecs.append([0.7, 0.7, 0.0])
        return vecs

    async def fake_embed_query(_text: str) -> list[float]:
        return [0.99, 0.01, 0.0]

    embedder = OllamaEmbeddingProvider(
        model_name="embeddinggemma-2:latest",
        cache=InMemoryEmbeddingCache(),
    )
    embedder.dimensions = 3
    monkeypatch.setattr(embedder, "_call_embed_api", fake_embed_docs)
    monkeypatch.setattr(embedder, "embed_query", fake_embed_query)

    async def fake_parse_bytes(
        self: DoclingHttpParser, *, filename: str, data: bytes, mime_type: str = ""
    ) -> str:
        return f"# {filename}\n\n{data.decode('utf-8', errors='replace')}"

    monkeypatch.setattr(DoclingHttpParser, "parse_bytes", fake_parse_bytes)
    parser = DoclingHttpParser(base_url="http://docling.local:5001")

    indexing = IndexingService(
        storage_root=storage_dir,
        embedding_provider=embedder,
        vector_store=vector_store,
        docling_parser=parser,
    )
    user_document_service.set_user_document_indexing_override(indexing)
    search_service.set_search_overrides(
        vector_store=vector_store,
        semantic_retriever=SemanticRetriever(
            embedding_provider=embedder, vector_store=vector_store
        ),
        hybrid_retriever=HybridRetriever(
            embedding_provider=embedder,
            vector_store=vector_store,
            reranker=CrossEncoderReranker(),
        ),
    )

    try:
        # 1. Register Alice & Bob in the same workspace
        r1 = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "alice_docs@example.com",
                "username": "alicedocs",
                "full_name": "Alice",
                "password": "StrongPassword123!",
            },
        )
        alice_token = r1.json()["tokens"]["access_token"]
        alice_headers = {"Authorization": f"Bearer {alice_token}"}

        r2 = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "bob_docs@example.com",
                "username": "bobdocs",
                "full_name": "Bob",
                "password": "StrongPassword123!",
            },
        )
        bob_id = r2.json()["user"]["id"]
        bob_token = r2.json()["tokens"]["access_token"]
        bob_headers = {"Authorization": f"Bearer {bob_token}"}

        ws = await client.post(
            "/api/v1/workspaces", json={"name": "Shared Knowledge"}, headers=alice_headers
        )
        ws_id = ws.json()["id"]
        add_bob = await client.post(
            f"/api/v1/workspaces/{ws_id}/members",
            json={"user_id": bob_id, "role": "editor"},
            headers=alice_headers,
        )
        assert add_bob.status_code == 201

        sp = await client.post(
            "/api/v1/spaces",
            json={"workspace_id": ws_id, "key": "ENG", "name": "Engineering"},
            headers=alice_headers,
        )
        space_id = sp.json()["id"]

        # Create & index a shared Wiki page visible to both Alice and Bob
        pg = await client.post(
            "/api/v1/pages",
            json={
                "space_id": space_id,
                "title": "Shared Architecture",
                "content_md": "# Architecture\n\nShared wiki architecture guidelines.",
                "status": "published",
            },
            headers=alice_headers,
        )
        page_id = pg.json()["id"]
        await indexing.index_page(db_session, page_id=UUID(page_id))
        await db_session.commit()

        # 2. Alice uploads a private PDF document -> RAG runs immediately upon upload
        up = await client.post(
            "/api/v1/documents",
            data={"workspace_id": ws_id},
            files={
                "file": (
                    "alice_private_roadmap.pdf",
                    b"Project Alpha secret launch budget 2027",
                    "application/pdf",
                )
            },
            headers=alice_headers,
        )
        assert up.status_code == 201, up.text
        alice_doc = up.json()
        alice_doc_id = alice_doc["id"]
        assert alice_doc["status"] == "indexed"
        assert alice_doc["chunk_count"] >= 1

        stored_file = (
            storage_dir
            / "user_documents"
            / r1.json()["user"]["id"]
            / f"{alice_doc_id}_alice_private_roadmap.pdf"
        )
        assert stored_file.is_file()

        # 3. Bob uploads his own private document in the same workspace
        up_bob = await client.post(
            "/api/v1/documents",
            data={"workspace_id": ws_id},
            files={
                "file": (
                    "bob_personal_notes.docx",
                    b"Bob private compensation alpha salary memo",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            headers=bob_headers,
        )
        assert up_bob.status_code == 201, up_bob.text
        bob_doc_id = up_bob.json()["id"]
        assert up_bob.json()["status"] == "indexed"

        # 4. Alice lists & searches: gets Shared Wiki Page + Alice's doc, NEVER Bob's doc
        alice_list = await client.get(
            "/api/v1/documents", params={"workspace_id": ws_id}, headers=alice_headers
        )
        assert [d["id"] for d in alice_list.json()] == [alice_doc_id]

        alice_search_hybrid = await client.get(
            "/api/v1/search",
            params={"q": "secret alpha", "workspace_id": ws_id, "mode": "hybrid"},
            headers=alice_headers,
        )
        alice_hit_ids = {h["page_id"] for h in alice_search_hybrid.json()["hits"]}
        assert alice_doc_id in alice_hit_ids
        assert page_id in alice_hit_ids
        assert bob_doc_id not in alice_hit_ids

        alice_search_sem = await client.get(
            "/api/v1/search",
            params={"q": "secret alpha", "workspace_id": ws_id, "mode": "semantic"},
            headers=alice_headers,
        )
        alice_sem_ids = {h["page_id"] for h in alice_search_sem.json()["hits"]}
        assert alice_doc_id in alice_sem_ids
        assert bob_doc_id not in alice_sem_ids

        # 5. Bob lists, searches, or tries download/delete on Alice's doc -> isolated!
        bob_list = await client.get(
            "/api/v1/documents", params={"workspace_id": ws_id}, headers=bob_headers
        )
        assert [d["id"] for d in bob_list.json()] == [bob_doc_id]

        bob_dl = await client.get(
            f"/api/v1/documents/{alice_doc_id}/download", headers=bob_headers
        )
        assert bob_dl.status_code == 404

        bob_del = await client.delete(
            f"/api/v1/documents/{alice_doc_id}", headers=bob_headers
        )
        assert bob_del.status_code == 404

        bob_search = await client.get(
            "/api/v1/search",
            params={"q": "secret alpha", "workspace_id": ws_id, "mode": "hybrid"},
            headers=bob_headers,
        )
        bob_hit_ids = {h["page_id"] for h in bob_search.json()["hits"]}
        assert bob_doc_id in bob_hit_ids
        assert page_id in bob_hit_ids
        assert alice_doc_id not in bob_hit_ids

        # 6. Verify Rovo SSE chat respects per-user isolation via BackendRovoAdapter
        async def fake_stream_agy(*_args: Any, **_kwargs: Any):
            return None

        rovo_service.set_rovo_orchestrator_override(
            RovoOrchestrator(model_override=_ContextEchoLlm())
        )
        sse_bob = await client.post(
            "/api/v1/rovo/chat",
            json={"workspace_id": ws_id, "message": "What are my private documents?"},
            headers=bob_headers,
        )
        assert sse_bob.status_code == 200
        assert alice_doc_id not in sse_bob.text

        # 7. Alice deletes her document -> both file and vector chunks are removed
        col = f"v1_{embedder.model_name.replace(':', '_').replace('-', '_')}"
        before_count = await vector_store.count(f"techinfospace_{col}")
        assert before_count >= 3  # page + alice_doc + bob_doc

        del_alice = await client.delete(
            f"/api/v1/documents/{alice_doc_id}", headers=alice_headers
        )
        assert del_alice.status_code == 200
        assert del_alice.json()["deleted"] is True
        assert del_alice.json()["file_deleted"] is True
        assert del_alice.json()["vectors_deleted"] is True
        assert not stored_file.exists()

        after_search = await client.get(
            "/api/v1/search",
            params={"q": "secret alpha", "workspace_id": ws_id, "mode": "semantic"},
            headers=alice_headers,
        )
        assert alice_doc_id not in {h["page_id"] for h in after_search.json()["hits"]}

        # 8. Async upload returns immediately with status='indexing' and schedules background RAG
        scheduled: list[dict[str, object]] = []

        async def fake_bg_task(**kwargs: object) -> None:
            scheduled.append(kwargs)

        monkeypatch.setattr(user_document_service, "_run_indexing_background", fake_bg_task)
        async_up = await client.post(
            "/api/v1/documents",
            data={"workspace_id": ws_id, "async_rag": "true"},
            files={"file": ("fast_async.pdf", b"Async PDF content", "application/pdf")},
            headers=alice_headers,
        )
        assert async_up.status_code == 201
        assert async_up.json()["status"] == "indexing"
        assert len(scheduled) == 1
    finally:
        user_document_service.set_user_document_indexing_override(None)
        search_service.set_search_overrides()
        rovo_service.set_rovo_orchestrator_override(None)
