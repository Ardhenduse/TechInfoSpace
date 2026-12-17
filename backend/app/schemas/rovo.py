"""Pydantic schemas for Rovo AI chat, conversations, and action confirmations."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class RovoChatRequest(BaseModel):
    """SSE chat request payload."""

    workspace_id: UUID
    message: str = Field(min_length=1, max_length=8000)
    conversation_id: UUID | None = None
    context_page_id: UUID | None = None


class RovoConversationUpdateRequest(BaseModel):
    """Rename a Rovo conversation."""

    title: str = Field(min_length=1, max_length=255)


class RovoActionConfirmRequest(BaseModel):
    """Approve or reject a staged AI write/delete action."""

    approved: bool


class RovoMessageResponse(BaseModel):
    """Persisted Rovo message with citations and tool trace."""

    model_config = {"from_attributes": True}

    id: UUID
    conversation_id: UUID
    role: str
    content: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    agent_trace: list[dict[str, Any]] = Field(default_factory=list)
    model_name: str | None = None
    status: str
    created_at: datetime


class RovoConversationResponse(BaseModel):
    """Rovo conversation summary."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    user_id: UUID
    title: str
    context_page_id: UUID | None
    created_at: datetime
    updated_at: datetime


class RovoConversationDetailResponse(RovoConversationResponse):
    """Rovo conversation including message history."""

    messages: list[RovoMessageResponse] = Field(default_factory=list)


class RovoSummarizeRequest(BaseModel):
    """Summarize one or more pages or an entire space."""

    workspace_id: UUID
    page_ids: list[UUID] = Field(default_factory=list)
    space_id: UUID | None = None
    focus: str | None = Field(default=None, max_length=500)


class RovoGenerateDraftRequest(BaseModel):
    """Generate a Markdown draft optionally saved directly as a draft page."""

    workspace_id: UUID
    space_id: UUID | None = None
    parent_id: UUID | None = None
    doc_type: Literal[
        "technical_doc",
        "project_plan",
        "meeting_minutes",
        "architecture_doc",
        "api_doc",
        "requirements_doc",
    ] = "technical_doc"
    title: str = Field(min_length=2, max_length=500)
    instructions: str = Field(min_length=3, max_length=4000)
    save_as_draft: bool = True


class RovoEditAssistRequest(BaseModel):
    """Request an inline AI edit proposal + diff preview (never auto-saved)."""

    page_id: UUID
    operation: Literal[
        "rewrite",
        "improve_formatting",
        "add_details",
        "explain_code",
        "convert_notes",
        "simplify",
    ] = "rewrite"
    content_md: str | None = None
    custom_instruction: str | None = Field(default=None, max_length=1000)


class RovoWorkflowRequest(BaseModel):
    """Execute a multi-step Rovo synthesis workflow."""

    workspace_id: UUID
    goal: str = Field(min_length=5, max_length=2000)
    space_id: UUID | None = None
    save_as_draft: bool = False


class RovoAuthoringResponse(BaseModel):
    """Result from summarize, generate-draft, edit-assist, or workflow execution."""

    content_md: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    diff_preview: str = ""
    steps_executed: list[str] = Field(default_factory=list)
    created_page_id: UUID | None = None

