"""FastAPI dependencies for authentication, authorization, and client metadata."""

from uuid import UUID

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.permissions import is_system_admin
from app.core.security import decode_access_token
from app.database.connection import get_db
from app.database.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str | None:
    """Extract client IP address from X-Forwarded-For or connection info."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate Bearer JWT, attach verified token/claims on request.state, and return User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AppError(
            status_code=401,
            code="NOT_AUTHENTICATED",
            message="Authentication credentials were not provided.",
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(str(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise AppError(
            status_code=401,
            code="INVALID_TOKEN",
            message="Access token is invalid or expired.",
        ) from exc

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=401,
            code="ACCOUNT_UNAVAILABLE",
            message="Authenticated user is inactive or missing.",
        )
    request.state.access_token = credentials.credentials
    request.state.token_claims = payload
    return user


async def require_system_admin(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the authenticated user has System Administrator privileges."""
    if not is_system_admin(current_user.system_role):
        raise AppError(
            status_code=403,
            code="ADMIN_REQUIRED",
            message="System Administrator privileges are required.",
        )
    return current_user
