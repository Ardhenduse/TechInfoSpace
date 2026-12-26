"""Rovo AI SSE streaming chat, conversation management, and action confirmation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.rovo import (
    RovoActionConfirmRequest,
    RovoAuthoringResponse,
    RovoChatRequest,
    RovoConversationDetailResponse,
    RovoConversationResponse,
    RovoConversationUpdateRequest,
    RovoEditAssistRequest,
    RovoGenerateDraftRequest,
    RovoSummarizeRequest,
    RovoWorkflowRequest,
)
from app.services import rovo_assist_service, rovo_service

router = APIRouter(prefix="/rovo", tags=["Rovo AI"])


@router.post("/chat")
async def chat_stream(
    payload: RovoChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Stream Rovo multi-agent responses via Server-Sent Events (SSE)."""
    conv = await rovo_service.prepare_rovo_chat_session(db, user=current_user, payload=payload)
    generator = rovo_service.stream_rovo_chat(
        db, user=current_user, payload=payload, request=request, conv=conv
    )
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/actions/{confirmation_id}/confirm")
async def confirm_action(
    confirmation_id: UUID,
    payload: RovoActionConfirmRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Approve or reject a staged Rovo write/delete action."""
    return await rovo_service.confirm_pending_action(
        db,
        user=current_user,
        confirmation_id=confirmation_id,
        approved=payload.approved,
        ip_address=get_client_ip(request),
    )


@router.get("/conversations", response_model=list[RovoConversationResponse])
async def list_conversations(
    workspace_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RovoConversationResponse]:
    """List current user's Rovo conversations."""
    return await rovo_service.list_conversations(
        db, user=current_user, workspace_id=workspace_id
    )


@router.get("/conversations/{conversation_id}", response_model=RovoConversationDetailResponse)
async def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoConversationDetailResponse:
    """Get conversation details and persisted messages."""
    return await rovo_service.get_conversation_detail(
        db, user=current_user, conversation_id=conversation_id
    )


@router.patch("/conversations/{conversation_id}", response_model=RovoConversationResponse)
async def rename_conversation(
    conversation_id: UUID,
    payload: RovoConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoConversationResponse:
    """Rename a Rovo conversation."""
    return await rovo_service.rename_conversation(
        db, user=current_user, conversation_id=conversation_id, title=payload.title
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete a Rovo conversation."""
    await rovo_service.delete_conversation(
        db, user=current_user, conversation_id=conversation_id
    )


@router.post("/summarize", response_model=RovoAuthoringResponse)
async def summarize(
    payload: RovoSummarizeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoAuthoringResponse:
    """Summarize individual pages, multiple pages, or an entire space."""
    return await rovo_assist_service.summarize_knowledge(
        db, user=current_user, payload=payload
    )


@router.post("/generate-draft", response_model=RovoAuthoringResponse)
async def generate_draft(
    payload: RovoGenerateDraftRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoAuthoringResponse:
    """Generate a structured Markdown draft and optionally save as a draft page."""
    return await rovo_assist_service.generate_draft(
        db, user=current_user, payload=payload
    )


@router.post("/edit-assist", response_model=RovoAuthoringResponse)
async def edit_assist(
    payload: RovoEditAssistRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoAuthoringResponse:
    """Generate an inline AI edit proposal and unified diff without auto-saving."""
    return await rovo_assist_service.edit_assist(
        db, user=current_user, payload=payload
    )


@router.post("/workflows/run", response_model=RovoAuthoringResponse)
async def run_workflow(
    payload: RovoWorkflowRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RovoAuthoringResponse:
    """Execute a multi-step Rovo research and synthesis workflow."""
    return await rovo_assist_service.run_multistep_workflow(
        db, user=current_user, payload=payload
    )
