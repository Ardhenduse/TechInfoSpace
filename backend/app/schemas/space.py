"""Pydantic schemas for Confluence spaces, permissions, and hierarchical trees."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.permissions import SpaceRole


class SpaceCreateRequest(BaseModel):
    """Create space payload."""

    workspace_id: UUID
    key: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    icon: str | None = Field(default="📘", max_length=64)
    is_private: bool = False


class SpaceUpdateRequest(BaseModel):
    """Update space payload."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    icon: str | None = Field(default=None, max_length=64)
    is_private: bool | None = None
    is_archived: bool | None = None


class SpaceResponse(BaseModel):
    """Space representation."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    key: str
    name: str
    description: str | None
    icon: str | None
    is_private: bool
    created_by: UUID
    is_archived: bool
    created_at: datetime
    updated_at: datetime
    my_role: str | None = None


class SpacePermissionEntry(BaseModel):
    """Principal permission entry for a space."""

    principal_type: Literal["user", "group"]
    principal_id: UUID
    role: SpaceRole


class SpacePermissionsUpdateRequest(BaseModel):
    """Replace explicit permissions on a space."""

    permissions: list[SpacePermissionEntry]


class SpacePermissionResponse(BaseModel):
    """Stored space permission entry."""

    model_config = {"from_attributes": True}

    id: UUID
    space_id: UUID
    principal_type: str
    principal_id: UUID
    role: str
    created_at: datetime


class SpaceTreeNode(BaseModel):
    """Hierarchical page tree node for the collapsible sidebar."""

    id: UUID
    parent_id: UUID | None
    title: str
    slug: str
    status: str
    depth: int
    sort_order: int
    is_restricted: bool
    children: list["SpaceTreeNode"] = Field(default_factory=list)


class MarkdownImportResponse(BaseModel):
    """Result of importing a Markdown file into a space."""

    page_id: UUID
    title: str
    version: int
