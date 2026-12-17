"""Integration tests for Rovo SSE streaming chat, conversation persistence, and confirmations."""

from collections.abc import AsyncGenerator

import pytest
from ai_engine.agents.coordinator import RovoOrchestrator
from app.services.rovo_service import set_rovo_orchestrator_override
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from httpx import AsyncClient


class _TestAdkModel(BaseLlm):
    model: str = "fake-gemma4"
    page_id: str = ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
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
                            name="get_page",
                            args={"page_id": self.page_id},
                        )
                    ],
                ),
            )
            return

        txt = f"Summary from [{self.page_id}]: Rovo runs locally."
        if stream:
            yield LlmResponse(
                partial=True,
                content=types.Content(role="model", parts=[types.Part.from_text(text=txt)]),
            )
        yield LlmResponse(
            partial=False,
            content=types.Content(role="model", parts=[types.Part.from_text(text=txt)]),
        )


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
async def test_rovo_sse_chat_persistence_and_isolation(client: AsyncClient) -> None:
    token1, _ = await _register(client, "rovo1@example.com", "rovo1")
    token2, _ = await _register(client, "rovo2@example.com", "rovo2")
    h1 = {"Authorization": f"Bearer {token1}"}
    h2 = {"Authorization": f"Bearer {token2}"}

    ws = (await client.post("/api/v1/workspaces", json={"name": "Rovo WS"}, headers=h1)).json()
    space = (
        await client.post(
            "/api/v1/spaces",
            json={"workspace_id": ws["id"], "key": "DOC", "name": "Docs"},
            headers=h1,
        )
    ).json()
    page = (
        await client.post(
            "/api/v1/pages",
            json={
                "space_id": space["id"],
                "title": "Local AI Setup",
                "content_md": "# Local AI\n\nRuns Gemma 4 via Ollama.",
                "status": "published",
            },
            headers=h1,
        )
    ).json()

    set_rovo_orchestrator_override(
        RovoOrchestrator(model_override=_TestAdkModel(page_id=page["id"]))
    )
    try:
        async with client.stream(
            "POST",
            "/api/v1/rovo/chat",
            json={"workspace_id": ws["id"], "message": "Summarize Local AI Setup"},
            headers=h1,
        ) as resp:
            assert resp.status_code == 200
            raw_sse = (await resp.aread()).decode("utf-8")

        assert "event: token" in raw_sse
        assert "event: sources" in raw_sse
        assert "event: done" in raw_sse
        assert "Rovo runs locally." in raw_sse

        convs = await client.get("/api/v1/rovo/conversations", headers=h1)
        assert convs.status_code == 200
        assert len(convs.json()) == 1
        conv_id = convs.json()[0]["id"]

        detail = await client.get(f"/api/v1/rovo/conversations/{conv_id}", headers=h1)
        assert detail.status_code == 200
        assert len(detail.json()["messages"]) == 2
        assert detail.json()["messages"][1]["citations"][0]["page_id"] == page["id"]

        # Another user must not access user1's conversation
        forbidden = await client.get(f"/api/v1/rovo/conversations/{conv_id}", headers=h2)
        assert forbidden.status_code == 404
    finally:
        set_rovo_orchestrator_override(None)
