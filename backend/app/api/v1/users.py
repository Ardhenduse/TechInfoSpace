"""User management and session endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.auth import UserPublic
from app.schemas.user import SessionSummary, UserUpdateRequest
from app.services import user_service

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("", response_model=list[UserPublic])
async def list_users(
    q: str | None = Query(default=None, description="Search by name, username, or email"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserPublic]:
    """List or search registered users."""
    users = await user_service.list_users(db, query=q, limit=limit, offset=offset)
    return [UserPublic.model_validate(u) for u in users]


@router.get("/me/sessions", response_model=list[SessionSummary])
async def list_my_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SessionSummary]:
    """List active refresh-token sessions for the current user."""
    sessions = await user_service.list_active_sessions(db, user_id=current_user.id)
    return [SessionSummary.model_validate(s) for s in sessions]


@router.delete("/me/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_my_session(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Revoke one active session belonging to the current user."""
    await user_service.revoke_session(db, user_id=current_user.id, session_id=session_id)


@router.patch("/{user_id}", response_model=UserPublic)
async def update_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserPublic:
    """Update profile (self) or role/status (system admin)."""
    updated = await user_service.update_user(
        db,
        actor=current_user,
        target_user_id=user_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )
    return UserPublic.model_validate(updated)
