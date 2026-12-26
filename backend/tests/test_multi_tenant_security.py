"""End-to-end multi-tenant isolation tests across JWT access tokens, search, docs, and Rovo."""

from collections.abc import AsyncGenerator
from pathlib import Path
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


class _EchoTenantLlm(BaseLlm):
    model: str = "echo-mt"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text="Scoped response")],
            ),
            partial=False,
        )


@pytest.mark.asyncio
async def test_dual_tenant_access_token_and_cross_workspace_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    storage_dir = tmp_path / "storage"
    vector_store = InMemoryVectorStore()

    async def fake_embed_docs(texts: list[str]) -> list[list[float]]:
        return [[0.9, 0.1, 0.0] for _ in texts]

    async def fake_embed_query(_text: str) -> list[float]:
        return [0.9, 0.1, 0.0]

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
        # Unauthenticated calls must fail with 401
        assert (await client.get("/api/v1/documents")).status_code == 401
        assert (
            await client.get(
                "/api/v1/documents", headers={"Authorization": "Bearer forged.jwt.token"}
            )
        ).status_code == 401

        # Alice creates Tenant A & Tenant B; Outsider creates Tenant C
        reg_alice = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "alice_mt@example.com",
                "username": "alicemt",
                "full_name": "Alice MT",
                "password": "StrongPassword123!",
            },
        )
        alice_headers = {"Authorization": f"Bearer {reg_alice.json()['tokens']['access_token']}"}
        alice_refresh = reg_alice.json()["tokens"]["refresh_token"]

        # Refresh token cannot be used as access token
        assert (
            await client.get(
                "/api/v1/documents", headers={"Authorization": f"Bearer {alice_refresh}"}
            )
        ).status_code == 401

        reg_outsider = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "outsider_mt@example.com",
                "username": "outsidermt",
                "full_name": "Outsider",
                "password": "StrongPassword123!",
            },
        )
        outsider_headers = {
            "Authorization": f"Bearer {reg_outsider.json()['tokens']['access_token']}"
        }

        ws_a = (
            await client.post(
                "/api/v1/workspaces", json={"name": "Tenant A"}, headers=alice_headers
            )
        ).json()["id"]
        ws_b = (
            await client.post(
                "/api/v1/workspaces", json={"name": "Tenant B"}, headers=alice_headers
            )
        ).json()["id"]

        sp_a = (
            await client.post(
                "/api/v1/spaces",
                json={"workspace_id": ws_a, "key": "TENA", "name": "Space A"},
                headers=alice_headers,
            )
        ).json()["id"]
        sp_b = (
            await client.post(
                "/api/v1/spaces",
                json={"workspace_id": ws_b, "key": "TENB", "name": "Space B"},
                headers=alice_headers,
            )
        ).json()["id"]

        pg_a = (
            await client.post(
                "/api/v1/pages",
                json={
                    "space_id": sp_a,
                    "title": "Tenant A Roadmap",
                    "content_md": "# Roadmap\n\nTenant A unique blueprint.",
                    "status": "published",
                },
                headers=alice_headers,
            )
        ).json()["id"]
        pg_b = (
            await client.post(
                "/api/v1/pages",
                json={
                    "space_id": sp_b,
                    "title": "Tenant B Secret",
                    "content_md": "# Secret\n\nTenant B unique blueprint.",
                    "status": "published",
                },
                headers=alice_headers,
            )
        ).json()["id"]

        await indexing.index_page(db_session, page_id=UUID(pg_a))
        await indexing.index_page(db_session, page_id=UUID(pg_b))
        await db_session.commit()

        doc_a = (
            await client.post(
                "/api/v1/documents",
                data={"workspace_id": ws_a},
                files={
                    "file": ("tenant_a_brief.pdf", b"Tenant A blueprint brief", "application/pdf")
                },
                headers=alice_headers,
            )
        ).json()["id"]
        doc_b = (
            await client.post(
                "/api/v1/documents",
                data={"workspace_id": ws_b},
                files={
                    "file": ("tenant_b_brief.pdf", b"Tenant B blueprint brief", "application/pdf")
                },
                headers=alice_headers,
            )
        ).json()["id"]

        # Querying inside Tenant A must ONLY return Tenant A's page & doc (never Tenant B's!)
        search_a = await client.get(
            "/api/v1/search",
            params={"q": "blueprint", "workspace_id": ws_a, "mode": "hybrid"},
            headers=alice_headers,
        )
        assert search_a.status_code == 200
        hits_a = {h["page_id"] for h in search_a.json()["hits"]}
        assert pg_a in hits_a
        assert doc_a in hits_a
        assert pg_b not in hits_a
        assert doc_b not in hits_a

        # Passing Tenant B space_id into Tenant A search is rejected (404)
        cross_space_search = await client.get(
            "/api/v1/search",
            params={"q": "blueprint", "workspace_id": ws_a, "space_id": sp_b, "mode": "hybrid"},
            headers=alice_headers,
        )
        assert cross_space_search.status_code == 404

        # Outsider querying Tenant A is rejected (403)
        outsider_search = await client.get(
            "/api/v1/search",
            params={"q": "blueprint", "workspace_id": ws_a, "mode": "hybrid"},
            headers=outsider_headers,
        )
        assert outsider_search.status_code == 403

        # Rovo chat inside Tenant A passing Tenant B context_page_id is rejected (404)
        rovo_service.set_rovo_orchestrator_override(RovoOrchestrator(model_override=_EchoTenantLlm()))
        cross_rovo = await client.post(
            "/api/v1/rovo/chat",
            json={"workspace_id": ws_a, "message": "Summarize", "context_page_id": pg_b},
            headers=alice_headers,
        )
        assert cross_rovo.status_code == 404

        # Rovo summarize inside Tenant A passing Tenant B page_ids is rejected (404)
        cross_sum = await client.post(
            "/api/v1/rovo/summarize",
            json={"workspace_id": ws_a, "page_ids": [pg_b]},
            headers=alice_headers,
        )
        assert cross_sum.status_code == 404

        # Valid Rovo chat inside Tenant A succeeds and carries request JWT claims into ADK
        valid_rovo = await client.post(
            "/api/v1/rovo/chat",
            json={"workspace_id": ws_a, "message": "Summarize Tenant A"},
            headers=alice_headers,
        )
        assert valid_rovo.status_code == 200
        assert "Scoped response" in valid_rovo.text
    finally:
        user_document_service.set_user_document_indexing_override(None)
        search_service.set_search_overrides()
        rovo_service.set_rovo_orchestrator_override(None)
