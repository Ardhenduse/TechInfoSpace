"""Integration tests for Phase 6 AI summarization, drafts, edit assist, workflows, and discovery."""

import pytest
from app.services.rovo_assist_service import set_authoring_llm_override
from httpx import AsyncClient


async def _register(client: AsyncClient, email: str, username: str) -> str:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "username": username,
            "full_name": username.title(),
            "password": "StrongPassword123!",
        },
    )
    return resp.json()["tokens"]["access_token"]


@pytest.mark.asyncio
async def test_ai_summarize_draft_edit_assist_workflow_and_discovery(client: AsyncClient) -> None:
    token = await _register(client, "author6@example.com", "author6")
    headers = {"Authorization": f"Bearer {token}"}

    ws_resp = await client.post("/api/v1/workspaces", json={"name": "Phase6 WS"}, headers=headers)
    ws = ws_resp.json()
    wid = ws["id"]
    space = (
        await client.post(
            "/api/v1/spaces",
            json={"workspace_id": wid, "key": "P6", "name": "Engineering"},
            headers=headers,
        )
    ).json()
    sid = space["id"]

    p1 = (
        await client.post(
            "/api/v1/pages",
            json={
                "space_id": sid,
                "title": "Billing Summary Design",
                "content_md": "# Billing Summary\n\nCalculates monthly invoices.",
                "status": "published",
            },
            headers=headers,
        )
    ).json()

    # Short stub + near-duplicate title for Knowledge Discovery
    await client.post(
        "/api/v1/pages",
        json={
            "space_id": sid,
            "title": "Billing Summary Designs",
            "content_md": "TODO",
            "status": "published",
        },
        headers=headers,
    )

    async def _fake_llm(sys_prompt: str, user_prompt: str) -> str:
        if "Editor" in sys_prompt:
            return "# Billing Summary\n\nCalculates monthly invoices accurately with retries."
        return f"## AI Output\n\nGrounded summary for [{p1['id']}]."

    set_authoring_llm_override(_fake_llm)
    try:
        # 1. Summarize page
        sum_resp = await client.post(
            "/api/v1/rovo/summarize",
            json={"workspace_id": wid, "page_ids": [p1["id"]]},
            headers=headers,
        )
        assert sum_resp.status_code == 200
        assert p1["id"] in sum_resp.json()["content_md"]
        assert len(sum_resp.json()["citations"]) == 1

        # 2. Generate Markdown draft saved in space
        draft_resp = await client.post(
            "/api/v1/rovo/generate-draft",
            json={
                "workspace_id": wid,
                "space_id": sid,
                "doc_type": "architecture_doc",
                "title": "Generated Arch Draft",
                "instructions": "Document the billing pipeline",
                "save_as_draft": True,
            },
            headers=headers,
        )
        assert draft_resp.status_code == 200
        created_draft_id = draft_resp.json()["created_page_id"]
        assert created_draft_id is not None

        draft_page = await client.get(f"/api/v1/pages/{created_draft_id}", headers=headers)
        assert draft_page.status_code == 200
        assert draft_page.json()["status"] == "draft"

        # 3. Inline edit assist returns diff without overwriting p1
        edit_resp = await client.post(
            "/api/v1/rovo/edit-assist",
            json={"page_id": p1["id"], "operation": "add_details"},
            headers=headers,
        )
        assert edit_resp.status_code == 200
        assert (
            "+Calculates monthly invoices accurately with retries."
            in edit_resp.json()["diff_preview"]
        )
        unchanged = await client.get(f"/api/v1/pages/{p1['id']}", headers=headers)
        assert unchanged.json()["version"] == 1

        # 4. Multi-step workflow
        wf_resp = await client.post(
            "/api/v1/rovo/workflows/run",
            json={"workspace_id": wid, "goal": "Prepare billing summary architecture"},
            headers=headers,
        )
        assert wf_resp.status_code == 200
        assert len(wf_resp.json()["steps_executed"]) >= 3

        # 5. Knowledge Discovery + Related Pages
        disc = await client.get(f"/api/v1/workspaces/{wid}/discovery", headers=headers)
        assert disc.status_code == 200
        body = disc.json()
        assert len(body["duplicate_candidates"]) >= 1
        assert len(body["knowledge_gaps"]) >= 1

        rel = await client.get(f"/api/v1/pages/{p1['id']}/related", headers=headers)
        assert rel.status_code == 200
    finally:
        set_authoring_llm_override(None)
