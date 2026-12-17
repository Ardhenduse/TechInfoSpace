"""RBAC and authorization boundary tests."""

import pytest
from app.core.permissions import SystemRole
from app.core.security import hash_password
from app.database.models.user import User
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_member_cannot_access_admin_or_escalate_role(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "member@example.com",
            "username": "member1",
            "full_name": "Regular Member",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    member_id = reg.json()["user"]["id"]
    member_token = reg.json()["tokens"]["access_token"]

    admin_check = await client.get(
        "/api/v1/admin/rbac-check",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert admin_check.status_code == 403

    escalate = await client.patch(
        f"/api/v1/users/{member_id}",
        json={"system_role": "system_admin"},
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert escalate.status_code == 403

    # Seed a system admin and verify authorized access
    admin = User(
        email="sysadmin@example.com",
        username="sysadmin",
        full_name="Sys Admin",
        password_hash=hash_password("AdminPass123!"),
        system_role=SystemRole.SYSTEM_ADMIN.value,
        is_active=True,
    )
    db_session.add(admin)
    await db_session.commit()

    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "sysadmin@example.com", "password": "AdminPass123!"},
    )
    admin_token = admin_login.json()["tokens"]["access_token"]

    allowed = await client.get(
        "/api/v1/admin/rbac-check",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "authorized"
