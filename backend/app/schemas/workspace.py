"""Pydantic schemas for workspaces, workspace members, and groups."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.permissions import WorkspaceRole


class WorkspaceCreateRequest(BaseModel):
    """Create workspace payload."""

    name: str = Field(min_length=2, max_length=200)
    slug: str | None = Field(default=None, min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str | None = Field(default=None, max_length=2000)


class WorkspaceUpdateRequest(BaseModel):
    """Update workspace payload."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    is_archived: bool | None = None


class WorkspaceResponse(BaseModel):
    """Workspace representation."""

    model_config = {"from_attributes": True}

    id: UUID
    slug: str
    name: str
    description: str | None
    owner_id: UUID
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    my_role: str | None = None


class WorkspaceMemberAddRequest(BaseModel):
    """Add or invite member by user_id or email."""

    user_id: UUID | None = None
    email: str | None = None
    role: WorkspaceRole = WorkspaceRole.EDITOR


class WorkspaceMemberUpdateRequest(BaseModel):
    """Change workspace member role."""

    role: WorkspaceRole


class WorkspaceMemberResponse(BaseModel):
    """Workspace member with user details."""

    workspace_id: UUID
    user_id: UUID
    email: str
    username: str
    full_name: str
    role: str
    joined_at: datetime


class GroupCreateRequest(BaseModel):
    """Create group inside a workspace."""

    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)


class GroupResponse(BaseModel):
    """Workspace group details."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    name: str
    description: str | None
    created_at: datetime


class GroupMemberAddRequest(BaseModel):
    """Add user to a group."""

    user_id: UUID
