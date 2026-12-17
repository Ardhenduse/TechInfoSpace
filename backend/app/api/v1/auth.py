"""Authentication endpoints: register, login, refresh, logout, and current user."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    UserPublic,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    """Register a new user account and return access + refresh tokens."""
    return await auth_service.register_user(
        db,
        payload=payload,
        user_agent=request.headers.get("User-Agent"),
        ip_address=get_client_ip(request),
    )


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    """Authenticate email + password and issue JWT + refresh token."""
    return await auth_service.login_user(
        db,
        payload=payload,
        user_agent=request.headers.get("User-Agent"),
        ip_address=get_client_ip(request),
    )


@router.post("/refresh", response_model=AuthSessionResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AuthSessionResponse:
    """Rotate refresh token and issue a fresh token pair."""
    return await auth_service.rotate_refresh_token(
        db,
        raw_refresh_token=payload.refresh_token,
        user_agent=request.headers.get("User-Agent"),
        ip_address=get_client_ip(request),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Revoke current refresh token or all active sessions for the user."""
    await auth_service.logout_session(
        db,
        user=current_user,
        raw_refresh_token=payload.refresh_token if payload else None,
        ip_address=get_client_ip(request),
    )


@router.get("/me", response_model=UserPublic)
async def get_me(current_user: User = Depends(get_current_user)) -> UserPublic:
    """Return authenticated user profile."""
    return UserPublic.model_validate(current_user)
