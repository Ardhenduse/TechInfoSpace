"""Workspace, member invitation, and group management services."""

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.permissions import WorkspaceRole, is_system_admin
from app.database.models.user import User
from app.database.models.workspace import Group, GroupMember, Workspace, WorkspaceMember
from app.schemas.workspace import (
    GroupCreateRequest,
    WorkspaceCreateRequest,
    WorkspaceMemberAddRequest,
    WorkspaceMemberResponse,
    WorkspaceMemberUpdateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from app.services.acl_service import require_workspace_role, resolve_workspace_role
from app.services.audit_service import record_audit

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.lower().strip()).strip("-")
    return slug[:90] or "workspace"


async def list_user_workspaces(db: AsyncSession, *, user: User) -> list[WorkspaceResponse]:
    """List non-archived workspaces accessible to the user."""
    if is_system_admin(user.system_role):
        rows = list(
            (
                await db.scalars(
                    select(Workspace)
                    .where(Workspace.is_archived.is_(False))
                    .order_by(Workspace.created_at.asc())
                )
            ).all()
        )
        return [
            WorkspaceResponse.model_validate(ws).model_copy(
                update={"my_role": WorkspaceRole.WORKSPACE_ADMIN.value}
            )
            for ws in rows
        ]

    stmt = (
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id, Workspace.is_archived.is_(False))
        .order_by(Workspace.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        WorkspaceResponse.model_validate(ws).model_copy(update={"my_role": role})
        for ws, role in rows
    ]


async def create_workspace(
    db: AsyncSession,
    *,
    user: User,
    payload: WorkspaceCreateRequest,
    ip_address: str | None = None,
) -> WorkspaceResponse:
    """Create a workspace and assign the creator as workspace_admin."""
    slug = payload.slug or _slugify(payload.name)
    existing = await db.scalar(select(Workspace).where(Workspace.slug == slug))
    if existing is not None:
        raise AppError(
            status_code=409,
            code="WORKSPACE_SLUG_EXISTS",
            message=f"Workspace slug '{slug}' is already in use.",
        )

    ws = Workspace(
        slug=slug,
        name=payload.name.strip(),
        description=payload.description,
        owner_id=user.id,
    )
    db.add(ws)
    await db.flush()

    db.add(
        WorkspaceMember(
            workspace_id=ws.id,
            user_id=user.id,
            role=WorkspaceRole.WORKSPACE_ADMIN.value,
            invited_by=user.id,
        )
    )
    await record_audit(
        db,
        workspace_id=ws.id,
        actor_id=user.id,
        action="workspace.create",
        resource_type="workspace",
        resource_id=ws.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(ws)
    return WorkspaceResponse.model_validate(ws).model_copy(
        update={"my_role": WorkspaceRole.WORKSPACE_ADMIN.value}
    )


async def get_workspace(
    db: AsyncSession, *, user: User, workspace_id: UUID
) -> WorkspaceResponse:
    """Fetch workspace details after verifying membership."""
    role = await require_workspace_role(db, user=user, workspace_id=workspace_id)
    ws = await db.get(Workspace, workspace_id)
    if ws is None:
        raise AppError(status_code=404, code="WORKSPACE_NOT_FOUND", message="Workspace not found.")
    return WorkspaceResponse.model_validate(ws).model_copy(update={"my_role": role})


async def update_workspace(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    payload: WorkspaceUpdateRequest,
    ip_address: str | None = None,
) -> WorkspaceResponse:
    """Update workspace metadata (Workspace Admin required)."""
    role = await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    ws = await db.get(Workspace, workspace_id)
    if ws is None:
        raise AppError(status_code=404, code="WORKSPACE_NOT_FOUND", message="Workspace not found.")

    if payload.name is not None:
        ws.name = payload.name.strip()
    if payload.description is not None:
        ws.description = payload.description
    if payload.is_archived is not None:
        ws.is_archived = payload.is_archived

    await record_audit(
        db,
        workspace_id=ws.id,
        actor_id=user.id,
        action="workspace.update",
        resource_type="workspace",
        resource_id=ws.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(ws)
    return WorkspaceResponse.model_validate(ws).model_copy(update={"my_role": role})


async def list_workspace_members(
    db: AsyncSession, *, user: User, workspace_id: UUID
) -> list[WorkspaceMemberResponse]:
    """List workspace members."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    stmt = (
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.joined_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        WorkspaceMemberResponse(
            workspace_id=member.workspace_id,
            user_id=member.user_id,
            email=u.email,
            username=u.username,
            full_name=u.full_name,
            role=member.role,
            joined_at=member.joined_at,
        )
        for member, u in rows
    ]


async def add_workspace_member(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    payload: WorkspaceMemberAddRequest,
    ip_address: str | None = None,
) -> WorkspaceMemberResponse:
    """Invite or add an existing platform user to a workspace."""
    await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    target: User | None = None
    if payload.user_id is not None:
        target = await db.get(User, payload.user_id)
    elif payload.email:
        target = await db.scalar(select(User).where(User.email == payload.email.lower().strip()))

    if target is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="Target user not found.")

    existing = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target.id,
        )
    )
    if existing is not None:
        existing.role = payload.role.value
        member = existing
    else:
        member = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=target.id,
            role=payload.role.value,
            invited_by=user.id,
        )
        db.add(member)

    await record_audit(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="workspace.member_upsert",
        resource_type="workspace_member",
        resource_id=target.id,
        metadata={"role": payload.role.value},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(member)
    return WorkspaceMemberResponse(
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=target.email,
        username=target.username,
        full_name=target.full_name,
        role=member.role,
        joined_at=member.joined_at,
    )


async def update_workspace_member_role(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    target_user_id: UUID,
    payload: WorkspaceMemberUpdateRequest,
    ip_address: str | None = None,
) -> WorkspaceMemberResponse:
    """Update a workspace member's role."""
    await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if member is None:
        raise AppError(
            status_code=404, code="MEMBER_NOT_FOUND", message="Workspace member not found."
        )
    target = await db.get(User, target_user_id)
    assert target is not None
    member.role = payload.role.value
    await record_audit(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="workspace.member_role_update",
        resource_type="workspace_member",
        resource_id=target_user_id,
        metadata={"role": payload.role.value},
        ip_address=ip_address,
    )
    await db.commit()
    return WorkspaceMemberResponse(
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=target.email,
        username=target.username,
        full_name=target.full_name,
        role=member.role,
        joined_at=member.joined_at,
    )


async def remove_workspace_member(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    target_user_id: UUID,
    ip_address: str | None = None,
) -> None:
    """Remove a user from a workspace."""
    await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    ws = await db.get(Workspace, workspace_id)
    if ws and ws.owner_id == target_user_id:
        raise AppError(
            status_code=400,
            code="CANNOT_REMOVE_OWNER",
            message="Workspace owner cannot be removed.",
        )
    member = await db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user_id,
        )
    )
    if member is None:
        raise AppError(
            status_code=404, code="MEMBER_NOT_FOUND", message="Workspace member not found."
        )
    await db.delete(member)
    await record_audit(
        db,
        workspace_id=workspace_id,
        actor_id=user.id,
        action="workspace.member_remove",
        resource_type="workspace_member",
        resource_id=target_user_id,
        ip_address=ip_address,
    )
    await db.commit()


async def list_groups(db: AsyncSession, *, user: User, workspace_id: UUID) -> list[Group]:
    """List groups in a workspace."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    rows = await db.scalars(
        select(Group).where(Group.workspace_id == workspace_id).order_by(Group.name.asc())
    )
    return list(rows.all())


async def create_group(
    db: AsyncSession, *, user: User, workspace_id: UUID, payload: GroupCreateRequest
) -> Group:
    """Create a permission group inside a workspace."""
    await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    group = Group(
        workspace_id=workspace_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(group)
    await db.commit()
    await db.refresh(group)
    return group


async def add_group_member(
    db: AsyncSession, *, user: User, workspace_id: UUID, group_id: UUID, target_user_id: UUID
) -> None:
    """Add a workspace user to a group."""
    await require_workspace_role(
        db, user=user, workspace_id=workspace_id, minimum_role=WorkspaceRole.WORKSPACE_ADMIN.value
    )
    group = await db.get(Group, group_id)
    if group is None or group.workspace_id != workspace_id:
        raise AppError(status_code=404, code="GROUP_NOT_FOUND", message="Group not found.")

    target_user = await db.get(User, target_user_id)
    if target_user is None or await resolve_workspace_role(
        db, user=target_user, workspace_id=workspace_id
    ) is None:
        raise AppError(
            status_code=400,
            code="NOT_WORKSPACE_MEMBER",
            message="User must belong to the workspace before joining a group.",
        )

    existing = await db.scalar(
        select(GroupMember).where(
            GroupMember.group_id == group_id,
            GroupMember.user_id == target_user_id,
        )
    )
    if existing is None:
        db.add(GroupMember(group_id=group_id, user_id=target_user_id))
        await db.commit()
