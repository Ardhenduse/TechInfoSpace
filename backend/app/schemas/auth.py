"""Pydantic schemas for authentication and token rotation."""

from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """User registration payload."""

    email: EmailStr
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    """Email + password login payload."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    """Opaque refresh token payload."""

    refresh_token: str = Field(min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    """Optional refresh token revocation payload."""

    refresh_token: str | None = None


class TokenPairResponse(BaseModel):
    """Access + refresh token response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserPublic(BaseModel):
    """Public/authenticated user profile representation."""

    model_config = {"from_attributes": True}

    id: UUID
    email: str
    username: str
    full_name: str
    system_role: str
    avatar_url: str | None = None
    is_active: bool


class AuthSessionResponse(BaseModel):
    """Combined tokens and user profile returned on login/register."""

    tokens: TokenPairResponse
    user: UserPublic
