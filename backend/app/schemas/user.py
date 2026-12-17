"""Pydantic schemas for user management and sessions."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.permissions import SystemRole


class UserUpdateRequest(BaseModel):
    """Profile or admin user update payload."""

    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    avatar_url: str | None = Field(default=None, max_length=500)
    system_role: SystemRole | None = None
    is_active: bool | None = None


class SessionSummary(BaseModel):
    """Active refresh-token session metadata."""

    model_config = {"from_attributes": True}

    id: UUID
    user_agent: str | None = None
    ip_address: str | None = None
    expires_at: datetime
    created_at: datetime
