"""Integration tests for workspaces, spaces, pages, OCC, history, ACLs, and outbox."""

import pytest
from app.database.models.outbox import OutboxEvent
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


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
    assert resp.status_code == 201
    data = resp.json()
    return data["tokens"]["access_token"], data["user"]["id"]


@pytest.mark.asyncio
async def test_workspace_space_page_occ_history_and_outbox(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    token, _ = await _register(client, "owner@example.com", "owner")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create workspace
    ws_resp = await client.post(
        "/api/v1/workspaces",
        json={"name": "Engineering Hub", "description": "Core docs"},
        headers=headers,
    )
    assert ws_resp.status_code == 201
    workspace_id = ws_resp.json()["id"]

    # 2. Create space
    space_resp = await client.post(
        "/api/v1/spaces",
        json={"workspace_id": workspace_id, "key": "ENG", "name": "Engineering"},
        headers=headers,
    )
    assert space_resp.status_code == 201
    space_id = space_resp.json()["id"]

    # 3. Create parent + child page
    p1 = await client.post(
        "/api/v1/pages",
        json={
            "space_id": space_id,
            "title": "Architecture Overview",
            "content_md": "# Architecture\n\nInitial system design.",
            "status": "published",
            "labels": ["architecture", "core"],
        },
        headers=headers,
    )
    assert p1.status_code == 201
    page_id = p1.json()["id"]
    assert p1.json()["version"] == 1
    assert p1.json()["labels"] == ["architecture", "core"]

    p2 = await client.post(
        "/api/v1/pages",
        json={
            "space_id": space_id,
            "parent_id": page_id,
            "title": "RAG Pipeline",
            "content_md": "## Ingestion\n\nOutbox driven.",
            "status": "published",
        },
        headers=headers,
    )
    assert p2.status_code == 201
    assert p2.json()["depth"] == 1

    # Verify sidebar tree structure
    tree = await client.get(f"/api/v1/spaces/{space_id}/tree", headers=headers)
    assert tree.status_code == 200
    assert len(tree.json()) == 1
    assert len(tree.json()[0]["children"]) == 1

    # 4. Update with OCC and test conflict on stale expected_version
    upd = await client.put(
        f"/api/v1/pages/{page_id}",
        json={
            "expected_version": 1,
            "content_md": "# Architecture\n\nUpdated design v2.",
            "change_summary": "Added RAG details",
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["version"] == 2

    stale = await client.put(
        f"/api/v1/pages/{page_id}",
        json={"expected_version": 1, "content_md": "Stale overwrite"},
        headers=headers,
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "PAGE_VERSION_CONFLICT"

    # 5. History, diff, and restore
    hist = await client.get(f"/api/v1/pages/{page_id}/history", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 2

    v2_detail = await client.get(f"/api/v1/pages/{page_id}/history/2", headers=headers)
    assert v2_detail.status_code == 200
    assert "+Updated design v2." in v2_detail.json()["diff_from_previous"]

    restored = await client.post(f"/api/v1/pages/{page_id}/restore/1", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["version"] == 3
    assert "Initial system design." in restored.json()["content_md"]

    # 6. Verify transactional outbox events were queued
    outbox_rows = list((await db_session.scalars(select(OutboxEvent))).all())
    assert len(outbox_rows) >= 4
    assert all(ev.event_type == "page.upserted" for ev in outbox_rows)


@pytest.mark.asyncio
async def test_private_space_and_page_restrictions_and_comments(
    client: AsyncClient,
) -> None:
    owner_token, _ = await _register(client, "admin1@example.com", "admin1")
    viewer_token, viewer_id = await _register(client, "viewer1@example.com", "viewer1")
    owner_h = {"Authorization": f"Bearer {owner_token}"}
    viewer_h = {"Authorization": f"Bearer {viewer_token}"}

    ws = (
        await client.post("/api/v1/workspaces", json={"name": "Sec Org"}, headers=owner_h)
    ).json()
    wid = ws["id"]

    # Invite viewer as workspace viewer
    inv = await client.post(
        f"/api/v1/workspaces/{wid}/members",
        json={"user_id": viewer_id, "role": "viewer"},
        headers=owner_h,
    )
    assert inv.status_code == 201

    # Private space denies viewer unless explicitly granted
    priv_space = (
        await client.post(
            "/api/v1/spaces",
            json={"workspace_id": wid, "key": "SEC", "name": "Secret", "is_private": True},
            headers=owner_h,
        )
    ).json()
    assert (
        await client.get(f"/api/v1/spaces/{priv_space['id']}", headers=viewer_h)
    ).status_code == 403

    # Public space with restricted page denies viewer until read restriction added
    pub_space = (
        await client.post(
            "/api/v1/spaces",
            json={"workspace_id": wid, "key": "PUB", "name": "Public", "is_private": False},
            headers=owner_h,
        )
    ).json()
    page = (
        await client.post(
            "/api/v1/pages",
            json={
                "space_id": pub_space["id"],
                "title": "Restricted Spec",
                "content_md": "Confidential",
                "status": "published",
            },
            headers=owner_h,
        )
    ).json()
    pid = page["id"]

    res_upd = await client.put(
        f"/api/v1/pages/{pid}/restrictions",
        json={"is_restricted": True, "restrictions": []},
        headers=owner_h,
    )
    assert res_upd.status_code == 200

    # Restrictions list was empty, so lock page explicitly to owner only and verify viewer denied
    res_lock = await client.put(
        f"/api/v1/pages/{pid}/restrictions",
        json={
            "is_restricted": True,
            "restrictions": [
                {
                    "principal_type": "user",
                    "principal_id": page["owner_id"],
                    "access_level": "read",
                }
            ],
        },
        headers=owner_h,
    )
    assert res_lock.status_code == 200
    assert (await client.get(f"/api/v1/pages/{pid}", headers=viewer_h)).status_code == 403

    # Grant read to viewer -> now allowed, and comment mention notifies owner
    grant = await client.put(
        f"/api/v1/pages/{pid}/restrictions",
        json={
            "is_restricted": True,
            "restrictions": [
                {"principal_type": "user", "principal_id": viewer_id, "access_level": "read"}
            ],
        },
        headers=owner_h,
    )
    assert grant.status_code == 200
    assert (await client.get(f"/api/v1/pages/{pid}", headers=viewer_h)).status_code == 200

    comment = await client.post(
        f"/api/v1/pages/{pid}/comments",
        json={"body": "Looks great @admin1!"},
        headers=viewer_h,
    )
    assert comment.status_code == 201

    notifs = await client.get("/api/v1/notifications", headers=owner_h)
    assert notifs.status_code == 200
    assert len(notifs.json()) >= 1
