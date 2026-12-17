"""Comments, templates, and notifications endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.page import (
    CommentResponse,
    CommentUpdateRequest,
    NotificationResponse,
    TemplateCreateRequest,
    TemplateResponse,
)
from app.services import page_service

router = APIRouter(tags=["Collaboration"])


@router.patch("/comments/{comment_id}", response_model=CommentResponse)
async def update_comment(
    comment_id: UUID,
    payload: CommentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommentResponse:
    """Edit or resolve a comment."""
    return await page_service.update_comment(
        db, user=current_user, comment_id=comment_id, payload=payload
    )


@router.get("/templates", response_model=list[TemplateResponse])
async def list_templates(
    workspace_id: UUID = Query(...),
    space_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[TemplateResponse]:
    """List reusable page templates."""
    return await page_service.list_templates(
        db, user=current_user, workspace_id=workspace_id, space_id=space_id
    )


@router.post("/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    payload: TemplateCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TemplateResponse:
    """Create a Markdown template."""
    return await page_service.create_template(db, user=current_user, payload=payload)


@router.get("/notifications", response_model=list[NotificationResponse])
async def list_notifications(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationResponse]:
    """List current user's notifications."""
    return await page_service.list_notifications(db, user=current_user)


@router.post("/notifications/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationResponse:
    """Mark a notification as read."""
    return await page_service.mark_notification_read(
        db, user=current_user, notification_id=notification_id
    )
