"""Tests for Google ADK 6-agent Rovo hierarchy, authorized tools, citations, and SSE streaming."""

from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

import pytest
from ai_engine.agents.coordinator import RovoOrchestrator, build_rovo_coordinator
from ai_engine.agents.tools.context import ToolExecutionContext, validate_citations
from ai_engine.agents.tools.rovo_tools import build_rovo_tools
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types


class _FakeBackendAdapter:
    def __init__(self, allowed_page_id: str, denied_page_id: str) -> None:
        self.allowed_page_id = allowed_page_id
        self.denied_page_id = denied_page_id

    async def search_pages(
        self, *, query: str, space_id: str | None, limit: int, mode: str
    ) -> list[dict[str, Any]]:
        return [
            {
                "page_id": self.allowed_page_id,
                "space_id": "sp-1",
                "page_title": "Rovo Architecture",
                "section_title": "Coordinator",
                "heading_path": "Rovo Architecture > Coordinator",
                "page_version": 2,
                "snippet": "RovoCoordinatorAgent orchestrates 5 specialist agents.",
                "score": 0.94,
            }
        ]

    async def get_page(self, *, page_id: str) -> dict[str, Any]:
        if page_id == self.denied_page_id:
            raise PermissionError("403 Forbidden: Access denied to restricted page.")
        return {
            "page_id": page_id,
            "space_id": "sp-1",
            "title": "Rovo Architecture",
            "version": 2,
            "content_md": "# Rovo\n\nUses Google ADK and Gemma 4.",
        }

    async def get_page_metadata(self, *, page_id: str) -> dict[str, Any]:
        return {"page_id": page_id, "title": "Rovo Architecture", "version": 2}

    async def get_page_history(self, *, page_id: str, limit: int) -> list[dict[str, Any]]:
        return [{"version_number": 2}, {"version_number": 1}]

    async def list_spaces(self) -> list[dict[str, Any]]:
        return [{"id": "sp-1", "key": "ARCH", "name": "Architecture"}]

    async def list_workspace_pages(
        self, *, space_id: str | None, parent_id: str | None
    ) -> list[dict[str, Any]]:
        return [{"id": self.allowed_page_id, "title": "Rovo Architecture"}]

    async def get_user_permissions(self, *, page_id: str | None) -> dict[str, Any]:
        return {"can_read": page_id != self.denied_page_id, "can_edit": True}

    async def search_related_pages(self, *, page_id: str, top_k: int) -> list[dict[str, Any]]:
        return []

    async def create_page_draft(
        self, *, space_id: str, title: str, content_md: str, parent_id: str | None
    ) -> dict[str, Any]:
        return {"id": "new-draft-1", "page_id": "new-draft-1", "title": title, "status": "draft"}

    async def stage_page_update(
        self, *, page_id: str, title: str | None, content_md: str | None, expected_version: int
    ) -> dict[str, Any]:
        return {
            "confirmation_id": "conf-upd-1",
            "action": "update_page",
            "page_id": page_id,
            "diff": "+Updated line",
        }

    async def stage_page_delete(self, *, page_id: str) -> dict[str, Any]:
        return {
            "confirmation_id": "conf-del-1",
            "action": "delete_page",
            "page_id": page_id,
        }


class _FakeAdkLlm(BaseLlm):
    model: str = "fake-gemma4"
    page_id: str = ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        # First turn: call hybrid_search; second turn: emit streamed text tokens
        has_tool_response = any(
            getattr(p, "function_response", None) is not None
            for c in llm_request.contents
            for p in (c.parts or [])
        )
        if not has_tool_response:
            yield LlmResponse(
                partial=False,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="hybrid_search",
                            args={"query": "Rovo architecture"},
                        )
                    ],
                ),
            )
            return

        text1 = "Rovo uses Google ADK "
        text2 = f"and Gemma 4 [{self.page_id}]."
        if stream:
            yield LlmResponse(
                partial=True,
                content=types.Content(role="model", parts=[types.Part.from_text(text=text1)]),
            )
            yield LlmResponse(
                partial=True,
                content=types.Content(role="model", parts=[types.Part.from_text(text=text2)]),
            )
        yield LlmResponse(
            partial=False,
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=text1 + text2)],
            ),
        )


@pytest.mark.asyncio
async def test_six_adk_agents_tools_acl_and_citation_validation() -> None:
    allowed_id, denied_id = str(uuid4()), str(uuid4())
    ctx = ToolExecutionContext(
        user_id=uuid4(),
        workspace_id=uuid4(),
        conversation_id=uuid4(),
        correlation_id="req_test",
        backend=_FakeBackendAdapter(allowed_id, denied_id),
    )

    coordinator = build_rovo_coordinator(model=_FakeAdkLlm(page_id=allowed_id), ctx=ctx)
    assert coordinator.name == "RovoCoordinatorAgent"
    assert len(coordinator.sub_agents) == 5

    tools = build_rovo_tools(ctx)
    assert len(tools) == 15

    # Unauthorized page read fails cleanly
    denied_res = await tools["get_page"](denied_id)
    assert "error" in denied_res

    # Destructive/write actions stage confirmation instead of mutating silently
    upd_res = await tools["update_page"](allowed_id, expected_version=2, content_md="New")
    assert upd_res["confirmation_id"] == "conf-upd-1"
    del_res = await tools["delete_page"](allowed_id)
    assert del_res["confirmation_id"] == "conf-del-1"
    assert len(ctx.pending_actions) == 2

    # Citation validator ignores fabricated UUIDs
    await tools["get_page"](allowed_id)
    validated = validate_citations(
        f"Verified [{allowed_id}] and fabricated [99999999-9999-9999-9999-999999999999]",
        ctx.citations,
    )
    assert [c["page_id"] for c in validated] == [allowed_id]


@pytest.mark.asyncio
async def test_rovo_orchestrator_streams_adk_tool_and_tokens() -> None:
    allowed_id, denied_id = str(uuid4()), str(uuid4())
    ctx = ToolExecutionContext(
        user_id=uuid4(),
        workspace_id=uuid4(),
        conversation_id=uuid4(),
        correlation_id="req_stream",
        backend=_FakeBackendAdapter(allowed_id, denied_id),
    )
    orchestrator = RovoOrchestrator(model_override=_FakeAdkLlm(page_id=allowed_id))

    events = [
        ev
        async for ev in orchestrator.stream_chat(
            ctx=ctx, user_message="Explain Rovo architecture"
        )
    ]
    event_types = [e.event for e in events]
    assert "agent_status" in event_types
    assert "tool_status" in event_types
    assert "sources" in event_types
    assert "token" in event_types
    assert event_types[-1] == "done"

    done_payload = events[-1].data
    assert "Rovo uses Google ADK" in done_payload["content"]
    assert len(done_payload["citations"]) == 1
    assert done_payload["citations"][0]["page_id"] == allowed_id
