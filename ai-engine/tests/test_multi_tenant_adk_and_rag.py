"""Multi-tenant isolation tests for embeddings cache, RAG filtering, and Google ADK guards."""

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from uuid import uuid4

import pytest
from ai_engine.agents.coordinator import RovoOrchestrator, build_rovo_coordinator
from ai_engine.agents.tools.context import ToolExecutionContext, build_adk_tenant_tool_guard
from ai_engine.embeddings.cache import InMemoryEmbeddingCache, text_cache_key
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.retrieval.semantic_retriever import SemanticRetriever
from ai_engine.rag.vector_store.base import InMemoryVectorStore, VectorRecord
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_embedding_cache_keys_are_tenant_isolated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = InMemoryEmbeddingCache()
    calls: list[list[str]] = []

    async def fake_embed(inputs: list[str]) -> list[list[float]]:
        calls.append(inputs)
        return [[0.1, 0.2, 0.3] for _ in inputs]

    provider = OllamaEmbeddingProvider(model_name="embeddinggemma-2:latest", cache=cache)
    monkeypatch.setattr(provider, "_call_embed_api", fake_embed)

    assert text_cache_key("m1", "secret", tenant_id="ws-a") != text_cache_key(
        "m1", "secret", tenant_id="ws-b"
    )

    await provider.embed_documents(["confidential architecture"], tenant_id="ws-a")
    # Same text under a different tenant must NOT read ws-a's cache entry
    await provider.embed_documents(["confidential architecture"], tenant_id="ws-b")
    assert len(calls) == 2

    # Same tenant hits cache on repeat
    await provider.embed_documents(["confidential architecture"], tenant_id="ws-a")
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_semantic_retriever_enforces_tenant_and_owner_filters() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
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
                "INSERT INTO rag_index_versions VALUES ('v1_test', 'embeddinggemma-2:latest', "
                "3, 'col_mt', 'active', 1, 0, 0, '2026-01-01', '2026-01-01')"
            )
        )
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    ws_a, ws_b = uuid4(), uuid4()
    alice, bob = uuid4(), uuid4()
    page_a, page_b, doc_a_alice, doc_a_bob = uuid4(), uuid4(), uuid4(), uuid4()
    space_a, space_b = uuid4(), uuid4()

    store = InMemoryVectorStore()
    await store.upsert_chunks(
        "col_mt",
        [
            VectorRecord(
                chunk_id="pa",
                text="Tenant A page",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": str(ws_a),
                    "space_id": str(space_a),
                    "page_id": str(page_a),
                    "page_title": "Page A",
                    "page_version": 1,
                    "document_type": "page",
                },
            ),
            VectorRecord(
                chunk_id="pb",
                text="Tenant B confidential page",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": str(ws_b),
                    "space_id": str(space_b),
                    "page_id": str(page_b),
                    "page_title": "Page B",
                    "page_version": 1,
                    "document_type": "page",
                },
            ),
            VectorRecord(
                chunk_id="da",
                text="Alice private doc in Tenant A",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": str(ws_a),
                    "space_id": str(alice),
                    "page_id": str(doc_a_alice),
                    "owner_id": str(alice),
                    "page_title": "Alice Doc",
                    "page_version": 1,
                    "document_type": "user_document",
                },
            ),
            VectorRecord(
                chunk_id="db",
                text="Bob private doc in Tenant A",
                embedding=[1.0, 0.0, 0.0],
                metadata={
                    "workspace_id": str(ws_a),
                    "space_id": str(bob),
                    "page_id": str(doc_a_bob),
                    "owner_id": str(bob),
                    "page_title": "Bob Doc",
                    "page_version": 1,
                    "document_type": "user_document",
                },
            ),
        ],
    )

    class _ConstEmbedder:
        model_name = "embeddinggemma-2:latest"
        model_version = "embeddinggemma-2:latest"
        dimensions = 3

        async def warmup(self) -> int:
            return 3

        async def embed_documents(
            self, texts: list[str], *, tenant_id: str | None = None
        ) -> list[list[float]]:
            return [[1.0, 0.0, 0.0] for _ in texts]

        async def embed_query(self, query: str, *, tenant_id: str | None = None) -> list[float]:
            return [1.0, 0.0, 0.0]

    retriever = SemanticRetriever(embedding_provider=_ConstEmbedder(), vector_store=store)
    async with factory() as db:
        # Even with a permissive acl_filter, vector-level multi-tenant filter blocks Tenant B & Bob
        res = await retriever.search(
            db,
            query="confidential",
            workspace_id=ws_a,
            user_id=alice,
            acl_filter=lambda ids: __import__("asyncio").sleep(0, result=set(ids)),
            top_k=10,
        )
    returned_ids = {r.page_id for r in res}
    assert returned_ids == {page_a, doc_a_alice}
    await engine.dispose()


class _FakeAdapterWithTenantAssert:
    def __init__(self, allowed_ws: str, foreign_page: str) -> None:
        self.allowed_ws = allowed_ws
        self.foreign_page = foreign_page

    async def assert_in_tenant(self, *, resource_type: str, resource_id: str) -> None:
        if resource_id == self.foreign_page:
            raise PermissionError(f"{resource_type} {resource_id} belongs to another tenant.")


class _NoopLlm(BaseLlm):
    model: str = "noop"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part.from_text(text="ok")]),
            partial=False,
        )


@pytest.mark.asyncio
async def test_google_adk_multi_tenant_token_session_and_tool_guard() -> None:
    ws_a = uuid4()
    alice = uuid4()
    bob = uuid4()
    foreign_page = str(uuid4())

    # 1. Token mismatch fails closed before ADK runs
    bad_ctx = ToolExecutionContext(
        user_id=alice,
        workspace_id=ws_a,
        conversation_id=uuid4(),
        correlation_id="c1",
        backend=_FakeAdapterWithTenantAssert(str(ws_a), foreign_page),  # type: ignore[arg-type]
        access_token="jwt-token",
        token_claims={"sub": str(bob), "jti": "jti-1"},
    )
    orch = RovoOrchestrator(model_override=_NoopLlm())
    events = [ev async for ev in orch.stream_chat(ctx=bad_ctx, user_message="hello")]
    assert any(
        e.event == "error" and e.data.get("code") == "MULTI_TENANT_SECURITY_VIOLATION"
        for e in events
    )

    # 2. ADK before_tool_callback attached to coordinator & all 5 sub-agents blocks foreign tenant
    good_ctx = ToolExecutionContext(
        user_id=alice,
        workspace_id=ws_a,
        conversation_id=uuid4(),
        correlation_id="c2",
        backend=_FakeAdapterWithTenantAssert(str(ws_a), foreign_page),  # type: ignore[arg-type]
        access_token="jwt-token",
        token_claims={"sub": str(alice), "jti": "jti-2"},
    )
    coordinator = build_rovo_coordinator(model=_NoopLlm(), ctx=good_ctx)
    assert coordinator.before_tool_callback is not None
    for sub in coordinator.sub_agents:
        assert getattr(sub, "before_tool_callback", None) is not None

    guard = build_adk_tenant_tool_guard(good_ctx)
    fake_tool = SimpleNamespace(name="get_page")

    # Tampered ADK session state is blocked
    bad_state_tc = SimpleNamespace(state={"tenant_id": str(uuid4()), "user_id": str(alice)})
    blocked_state = await guard(fake_tool, {"page_id": str(uuid4())}, bad_state_tc)
    assert blocked_state is not None
    assert "MULTI_TENANT_SECURITY_VIOLATION" in blocked_state["error"]

    # Cross-tenant page_id inside valid session state is blocked before tool execution
    valid_tc = SimpleNamespace(state={"tenant_id": str(ws_a), "user_id": str(alice)})
    blocked_resource = await guard(fake_tool, {"page_id": foreign_page}, valid_tc)
    assert blocked_resource is not None
    assert "MULTI_TENANT_SECURITY_VIOLATION" in blocked_resource["error"]

    # Authorized tenant resource passes guard cleanly (returns None)
    allowed_res = await guard(fake_tool, {"page_id": str(uuid4())}, valid_tc)
    assert allowed_res is None
