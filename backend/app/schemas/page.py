"""Pydantic schemas for pages, versions, restrictions, attachments, comments, and templates."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class PageCreateRequest(BaseModel):
    """Create a new Markdown page."""

    space_id: UUID
    parent_id: UUID | None = None
    title: str = Field(min_length=1, max_length=500)
    content_md: str = ""
    status: Literal["draft", "published"] = "published"
    labels: list[str] = Field(default_factory=list)
    change_summary: str | None = Field(default=None, max_length=500)


class PageUpdateRequest(BaseModel):
    """Update page title/content with mandatory optimistic concurrency version."""

    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content_md: str | None = None
    status: Literal["draft", "published", "archived"] | None = None
    labels: list[str] | None = None
    change_summary: str | None = Field(default=None, max_length=500)


class PageDraftSaveRequest(BaseModel):
    """Autosave draft content without incrementing published version."""

    content_md: str
    title: str | None = Field(default=None, min_length=1, max_length=500)


class PageMoveRequest(BaseModel):
    """Move a page under a new parent or into another space."""

    target_space_id: UUID | None = None
    target_parent_id: UUID | None = None
    sort_order: int = 0


class PageCopyRequest(BaseModel):
    """Duplicate a page (and optionally descendants) into a target space/parent."""

    target_space_id: UUID | None = None
    target_parent_id: UUID | None = None
    new_title: str | None = Field(default=None, min_length=1, max_length=500)
    include_children: bool = False


class PageRestrictionEntry(BaseModel):
    """Page-level read or edit ACL entry."""

    principal_type: Literal["user", "group"]
    principal_id: UUID
    access_level: Literal["read", "edit"]


class PageRestrictionsUpdateRequest(BaseModel):
    """Set explicit page restrictions (empty list removes restrictions)."""

    is_restricted: bool = True
    restrictions: list[PageRestrictionEntry] = Field(default_factory=list)


class PageRestrictionResponse(BaseModel):
    """Stored page restriction record."""

    model_config = {"from_attributes": True}

    id: UUID
    page_id: UUID
    principal_type: str
    principal_id: UUID
    access_level: str
    created_at: datetime


class PageSummaryResponse(BaseModel):
    """Lightweight page metadata for lists, breadcrumbs, recent, and starred."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    space_id: UUID
    parent_id: UUID | None
    path: str
    depth: int
    sort_order: int
    slug: str
    title: str
    status: str
    version: int
    is_restricted: bool
    owner_id: UUID
    last_edited_by: UUID
    updated_at: datetime
    published_at: datetime | None


class PageResponse(PageSummaryResponse):
    """Full page response including Markdown content and effective permissions."""

    content_md: str
    draft_content_md: str | None = None
    draft_updated_at: datetime | None = None
    current_content_hash: str
    labels: list[str] = Field(default_factory=list)
    is_starred: bool = False
    can_edit: bool = False
    can_admin: bool = False
    breadcrumbs: list[dict[str, str]] = Field(default_factory=list)


class PageVersionSummary(BaseModel):
    """Version history record metadata."""

    model_config = {"from_attributes": True}

    id: UUID
    page_id: UUID
    version_number: int
    title: str
    content_hash: str
    byte_size: int
    change_summary: str | None
    is_draft: bool
    created_by: UUID
    created_at: datetime


class PageVersionDetailResponse(PageVersionSummary):
    """Historical Markdown content and unified diff vs previous version."""

    content_md: str
    diff_from_previous: str = ""


class AttachmentResponse(BaseModel):
    """Uploaded page attachment metadata."""

    model_config = {"from_attributes": True}

    id: UUID
    page_id: UUID
    filename: str
    mime_type: str
    byte_size: int
    sha256: str
    uploaded_by: UUID
    created_at: datetime


class CommentCreateRequest(BaseModel):
    """Create comment or reply on a page."""

    body: str = Field(min_length=1, max_length=10000)
    parent_id: UUID | None = None
    anchor_ref: dict[str, Any] | None = None


class CommentUpdateRequest(BaseModel):
    """Edit or resolve a comment."""

    body: str | None = Field(default=None, min_length=1, max_length=10000)
    is_resolved: bool | None = None


class CommentResponse(BaseModel):
    """Comment representation with author metadata."""

    id: UUID
    page_id: UUID
    parent_id: UUID | None
    author_id: UUID
    author_name: str
    author_username: str
    body: str
    anchor_ref: dict[str, Any] | None
    is_resolved: bool
    created_at: datetime
    updated_at: datetime


class TemplateCreateRequest(BaseModel):
    """Create a reusable Markdown page template."""

    workspace_id: UUID
    space_id: UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    content_markdown: str
    category: str = Field(default="general", max_length=64)


class TemplateResponse(BaseModel):
    """Page template response."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    space_id: UUID | None
    name: str
    description: str | None
    content_markdown: str
    category: str
    created_by: UUID
    created_at: datetime


class NotificationResponse(BaseModel):
    """User notification item."""

    model_config = {"from_attributes": True}

    id: UUID
    user_id: UUID
    type: str
    payload: dict[str, Any]
    is_read: bool
    created_at: datetime
