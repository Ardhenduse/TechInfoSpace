"""Integration tests for permission-aware semantic search and indexing endpoints."""

import pytest
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.retrieval.hybrid_retriever import HybridRetriever
from ai_engine.rag.retrieval.semantic_retriever import SemanticRetriever
from ai_engine.rag.vector_store.base import InMemoryVectorStore
from ai_engine.workers.outbox_worker import OutboxWorker
from app.services.search_service import set_search_overrides
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


class _FakeEmbedder:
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
            1.0 if "postgres" in lower or "outbox" in lower else 0.1,
            1.0 if "secret" in lower or "key" in lower else 0.1,
            0.5,
        ]


async def _register(client: AsyncClient, email: str, username: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "full_name": username.title(),
            "password": "StrongPassword123!",
        },
    )
    data = resp.json()
    return data["tokens"]["access_token"], data["user"]["id"]


@pytest.mark.asyncio
async def test_semantic_search_respects_page_restrictions(
    client: AsyncClient, db_session: AsyncSession, temp_storage_root
) -> None:
    owner_token, owner_id = await _register(client, "sowner@example.com", "sowner")
    viewer_token, viewer_id = await _register(client, "sviewer@example.com", "sviewer")
    owner_h = {"Authorization": f"Bearer {owner_token}"}
    viewer_h = {"Authorization": f"Bearer {viewer_token}"}

    ws = (
        await client.post("/api/v1/workspaces", json={"name": "Search WS"}, headers=owner_h)
    ).json()
    wid = ws["id"]
    await client.post(
        f"/api/v1/workspaces/{wid}/members",
        json={"user_id": viewer_id, "role": "viewer"},
        headers=owner_h,
    )
    space = (
        await client.post(
            "/api/v1/spaces",
            json={"workspace_id": wid, "key": "KB", "name": "Knowledge Base"},
            headers=owner_h,
        )
    ).json()
    sid = space["id"]

    p_open = (
        await client.post(
            "/api/v1/pages",
            json={
                "space_id": sid,
                "title": "PostgreSQL Outbox Guide",
                "content_md": "# Outbox\n\nPostgreSQL outbox worker handles indexing.",
                "status": "published",
            },
            headers=owner_h,
        )
    ).json()

    p_secret = (
        await client.post(
            "/api/v1/pages",
            json={
                "space_id": sid,
                "title": "Secret API Keys",
                "content_md": "# Secret\n\nConfidential Postgres secret key rotation.",
                "status": "published",
            },
            headers=owner_h,
        )
    ).json()

    # Restrict p_secret to owner only
    await client.put(
        f"/api/v1/pages/{p_secret['id']}/restrictions",
        json={
            "is_restricted": True,
            "restrictions": [
                {"principal_type": "user", "principal_id": owner_id, "access_level": "read"}
            ],
        },
        headers=owner_h,
    )

    # Index outbox events using InMemoryVectorStore
    embedder = _FakeEmbedder()
    vstore = InMemoryVectorStore()
    indexing = IndexingService(
        storage_root=temp_storage_root, embedding_provider=embedder, vector_store=vstore
    )
    class _SessionCtx:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return None

    worker = OutboxWorker(session_factory=lambda: _SessionCtx(), indexing_service=indexing)  # type: ignore[arg-type]
    await worker.run_batch()

    retriever = SemanticRetriever(embedding_provider=embedder, vector_store=vstore)
    hybrid = HybridRetriever(embedding_provider=embedder, vector_store=vstore)
    set_search_overrides(
        vector_store=vstore,
        semantic_retriever=retriever,
        hybrid_retriever=hybrid,
    )
    try:
        # Owner sees both pages in semantic mode
        owner_res = await client.get(
            "/api/v1/search",
            params={"q": "Postgres secret outbox", "workspace_id": wid, "mode": "semantic"},
            headers=owner_h,
        )
        assert owner_res.status_code == 200
        owner_ids = {h["page_id"] for h in owner_res.json()["hits"]}
        assert p_open["id"] in owner_ids
        assert p_secret["id"] in owner_ids

        # Hybrid search defaults to hybrid mode and still strictly blocks p_secret for viewer
        hybrid_viewer = await client.get(
            "/api/v1/search",
            params={"q": "Postgres secret outbox", "workspace_id": wid, "mode": "hybrid"},
            headers=viewer_h,
        )
        assert hybrid_viewer.status_code == 200
        hybrid_ids = {h["page_id"] for h in hybrid_viewer.json()["hits"]}
        assert p_open["id"] in hybrid_ids
        assert p_secret["id"] not in hybrid_ids

        # Viewer must NEVER see restricted p_secret in semantic mode either
        viewer_res = await client.get(
            "/api/v1/search",
            params={"q": "Postgres secret outbox", "workspace_id": wid, "mode": "semantic"},
            headers=viewer_h,
        )
        assert viewer_res.status_code == 200
        viewer_ids = {h["page_id"] for h in viewer_res.json()["hits"]}
        assert p_open["id"] in viewer_ids
        assert p_secret["id"] not in viewer_ids

        # Indexing status & manual reindex check
        st = await client.get(f"/api/v1/indexing/status/{p_open['id']}", headers=owner_h)
        assert st.status_code == 200
        assert st.json()["status"] == "indexed"

        reidx = await client.post(
            f"/api/v1/indexing/reindex/{p_open['id']}", headers=owner_h
        )
        assert reidx.status_code == 202
    finally:
        set_search_overrides()
