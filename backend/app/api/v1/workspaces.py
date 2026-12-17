"""Workspace, member invitation, and group endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.workspace import (
    GroupCreateRequest,
    GroupMemberAddRequest,
    GroupResponse,
    WorkspaceCreateRequest,
    WorkspaceMemberAddRequest,
    WorkspaceMemberResponse,
    WorkspaceMemberUpdateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from app.services import discovery_service, workspace_service

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.get("", response_model=list[WorkspaceResponse])
async def list_workspaces(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceResponse]:
    """List workspaces accessible to the current user."""
    return await workspace_service.list_user_workspaces(db, user=current_user)


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Create a workspace."""
    return await workspace_service.create_workspace(
        db, user=current_user, payload=payload, ip_address=get_client_ip(request)
    )


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Get workspace details."""
    return await workspace_service.get_workspace(db, user=current_user, workspace_id=workspace_id)


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceResponse:
    """Update workspace settings/metadata."""
    return await workspace_service.update_workspace(
        db,
        user=current_user,
        workspace_id=workspace_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
async def list_members(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WorkspaceMemberResponse]:
    """List workspace members."""
    return await workspace_service.list_workspace_members(
        db, user=current_user, workspace_id=workspace_id
    )


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    workspace_id: UUID,
    payload: WorkspaceMemberAddRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMemberResponse:
    """Invite or add a user to the workspace."""
    return await workspace_service.add_workspace_member(
        db,
        user=current_user,
        workspace_id=workspace_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.patch("/{workspace_id}/members/{user_id}", response_model=WorkspaceMemberResponse)
async def update_member_role(
    workspace_id: UUID,
    user_id: UUID,
    payload: WorkspaceMemberUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WorkspaceMemberResponse:
    """Update a workspace member's role."""
    return await workspace_service.update_workspace_member_role(
        db,
        user=current_user,
        workspace_id=workspace_id,
        target_user_id=user_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.delete("/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    workspace_id: UUID,
    user_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Remove a user from the workspace."""
    await workspace_service.remove_workspace_member(
        db,
        user=current_user,
        workspace_id=workspace_id,
        target_user_id=user_id,
        ip_address=get_client_ip(request),
    )


@router.get("/{workspace_id}/groups", response_model=list[GroupResponse])
async def list_groups(
    workspace_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[GroupResponse]:
    """List workspace groups."""
    groups = await workspace_service.list_groups(db, user=current_user, workspace_id=workspace_id)
    return [GroupResponse.model_validate(g) for g in groups]


@router.post(
    "/{workspace_id}/groups",
    response_model=GroupResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_group(
    workspace_id: UUID,
    payload: GroupCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> GroupResponse:
    """Create a permission group."""
    group = await workspace_service.create_group(
        db, user=current_user, workspace_id=workspace_id, payload=payload
    )
    return GroupResponse.model_validate(group)


@router.post(
    "/{workspace_id}/groups/{group_id}/members",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def add_group_member(
    workspace_id: UUID,
    group_id: UUID,
    payload: GroupMemberAddRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Add a workspace member to a group."""
    await workspace_service.add_group_member(
        db,
        user=current_user,
        workspace_id=workspace_id,
        group_id=group_id,
        target_user_id=payload.user_id,
    )


@router.get("/{workspace_id}/discovery")
async def get_workspace_discovery(
    workspace_id: UUID,
    stale_days: int = 90,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return outdated pages, duplicate candidates, knowledge gaps, and active docs."""
    return await discovery_service.analyze_workspace_knowledge(
        db, user=current_user, workspace_id=workspace_id, stale_days=stale_days
    )
