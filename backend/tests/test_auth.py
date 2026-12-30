"""Authentication, JWT, and refresh token rotation tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_login_and_me(client: AsyncClient) -> None:
    register_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "username": "alice",
            "full_name": "Alice Engineer",
            "password": "StrongPassword123!",
        },
    )
    assert register_resp.status_code == 201
    data = register_resp.json()
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["system_role"] == "member"
    access_token = data["tokens"]["access_token"]

    me_resp = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "alice"

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["tokens"]["access_token"]


@pytest.mark.asyncio
async def test_refresh_rotation_and_reuse_detection(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "bob@example.com",
            "username": "bob",
            "full_name": "Bob Architect",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    first_refresh = reg.json()["tokens"]["refresh_token"]

    # Rotate once -> succeeds
    rot1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert rot1.status_code == 200
    second_refresh = rot1.json()["tokens"]["refresh_token"]
    assert second_refresh != first_refresh

    # Replay the already-rotated first_refresh -> reuse detected, revokes family
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # Second refresh token from same family must now also be revoked
    rot2 = await client.post("/api/v1/auth/refresh", json={"refresh_token": second_refresh})
    assert rot2.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_session(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "carol@example.com",
            "username": "carol",
            "full_name": "Carol Reviewer",
            "password": "StrongPassword123!",
        },
    )
    tokens = reg.json()["tokens"]

    logout_resp = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert logout_resp.status_code == 204

    refresh_after_logout = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_after_logout.status_code == 401


@pytest.mark.asyncio
async def test_dev_seed_users_login_with_standard_auth(
    client: AsyncClient,
    db_session,
) -> None:
    from app.services.dev_seed_service import DEFAULT_DEV_PASSWORD, seed_dev_users

    seeded = await seed_dev_users(db_session)
    assert len(seeded) == 4
    assert [u.email for u in seeded] == [
        "dev.admin@techinfospace.dev",
        "dev.editor@techinfospace.dev",
        "dev.contributor@techinfospace.dev",
        "dev.viewer@techinfospace.dev",
    ]

    for dev_user in seeded:
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": dev_user.email, "password": DEFAULT_DEV_PASSWORD},
        )
        assert login_resp.status_code == 200
        assert login_resp.json()["user"]["email"] == dev_user.email
        assert login_resp.json()["tokens"]["access_token"]
