"""Idempotent development user and sandbox workspace seeder."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import SystemRole, WorkspaceRole
from app.core.security import hash_password
from app.database.models.space import Space
from app.database.models.user import User
from app.database.models.workspace import Workspace, WorkspaceMember

DEFAULT_DEV_PASSWORD = "DevUser123!"


@dataclass(frozen=True)
class DevUserSeedSpec:
    """Specification for a seeded development quick-login account."""

    email: str
    username: str
    full_name: str
    system_role: SystemRole
    workspace_role: WorkspaceRole
    role_label: str


DEV_USER_SPECS: tuple[DevUserSeedSpec, ...] = (
    DevUserSeedSpec(
        email="dev.admin@techinfospace.dev",
        username="dev_admin",
        full_name="Dev Admin",
        system_role=SystemRole.SYSTEM_ADMIN,
        workspace_role=WorkspaceRole.WORKSPACE_ADMIN,
        role_label="System Admin",
    ),
    DevUserSeedSpec(
        email="dev.editor@techinfospace.dev",
        username="dev_editor",
        full_name="Dev Editor",
        system_role=SystemRole.MEMBER,
        workspace_role=WorkspaceRole.EDITOR,
        role_label="Editor",
    ),
    DevUserSeedSpec(
        email="dev.contributor@techinfospace.dev",
        username="dev_contributor",
        full_name="Dev Contributor",
        system_role=SystemRole.MEMBER,
        workspace_role=WorkspaceRole.CONTRIBUTOR,
        role_label="Contributor",
    ),
    DevUserSeedSpec(
        email="dev.viewer@techinfospace.dev",
        username="dev_viewer",
        full_name="Dev Viewer",
        system_role=SystemRole.MEMBER,
        workspace_role=WorkspaceRole.VIEWER,
        role_label="Viewer",
    ),
)

DEV_USER_SPEC_BY_EMAIL: dict[str, DevUserSeedSpec] = {
    spec.email: spec for spec in DEV_USER_SPECS
}


async def seed_dev_users(
    db: AsyncSession, *, password: str = DEFAULT_DEV_PASSWORD
) -> list[User]:
    """Create or ensure 4 development users and a shared Dev Sandbox workspace."""
    users_by_email: dict[str, User] = {}
    for spec in DEV_USER_SPECS:
        user = await db.scalar(select(User).where(User.email == spec.email))
        if user is None:
            user = User(
                email=spec.email,
                username=spec.username,
                full_name=spec.full_name,
                password_hash=hash_password(password),
                system_role=spec.system_role.value,
                is_active=True,
            )
            db.add(user)
            await db.flush()
        users_by_email[spec.email] = user

    dev_admin = users_by_email[DEV_USER_SPECS[0].email]
    workspace = await db.scalar(select(Workspace).where(Workspace.slug == "dev-sandbox"))
    if workspace is None:
        workspace = Workspace(
            slug="dev-sandbox",
            name="Dev Engineering Sandbox",
            description="Shared development workspace for testing RBAC roles and RAG isolation.",
            owner_id=dev_admin.id,
        )
        db.add(workspace)
        await db.flush()

    for spec in DEV_USER_SPECS:
        user = users_by_email[spec.email]
        member = await db.scalar(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == user.id,
            )
        )
        if member is None:
            db.add(
                WorkspaceMember(
                    workspace_id=workspace.id,
                    user_id=user.id,
                    role=spec.workspace_role.value,
                    invited_by=dev_admin.id,
                )
            )

    space = await db.scalar(
        select(Space).where(Space.workspace_id == workspace.id, Space.key == "DEV")
    )
    if space is None:
        db.add(
            Space(
                workspace_id=workspace.id,
                key="DEV",
                name="Dev Sandbox Docs",
                description="Default knowledge space for seeded development users.",
                is_private=False,
                created_by=dev_admin.id,
            )
        )

    await db.commit()
    return [users_by_email[spec.email] for spec in DEV_USER_SPECS]
