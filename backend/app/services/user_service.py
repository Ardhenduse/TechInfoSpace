"""User lookup, administration, and session management service."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.core.permissions import is_system_admin
from app.database.models.user import RefreshToken, User
from app.schemas.user import UserUpdateRequest
from app.services.audit_service import record_audit


async def list_users(
    db: AsyncSession,
    *,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[User]:
    """List active or matching users."""
    stmt = select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
    if query:
        pattern = f"%{query.strip().lower()}%"
        stmt = (
            select(User)
            .where(
                or_(
                    User.email.ilike(pattern),
                    User.username.ilike(pattern),
                    User.full_name.ilike(pattern),
                )
            )
            .order_by(User.full_name.asc())
            .limit(limit)
            .offset(offset)
        )
    result = await db.scalars(stmt)
    return list(result.all())


async def update_user(
    db: AsyncSession,
    *,
    actor: User,
    target_user_id: UUID,
    payload: UserUpdateRequest,
    ip_address: str | None = None,
) -> User:
    """Update profile fields (self/admin) or role/active flags (system admin only)."""
    actor_is_admin = is_system_admin(actor.system_role)
    if actor.id != target_user_id and not actor_is_admin:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="You do not have permission to update this user.",
        )

    if (payload.system_role is not None or payload.is_active is not None) and not actor_is_admin:
        raise AppError(
            status_code=403,
            code="ADMIN_REQUIRED",
            message="Only system administrators may change roles or account activation.",
        )

    target = await db.get(User, target_user_id)
    if target is None:
        raise AppError(status_code=404, code="USER_NOT_FOUND", message="User not found.")

    if payload.full_name is not None:
        target.full_name = payload.full_name.strip()
    if payload.avatar_url is not None:
        target.avatar_url = payload.avatar_url
    if payload.system_role is not None:
        target.system_role = payload.system_role.value
    if payload.is_active is not None:
        target.is_active = payload.is_active

    await record_audit(
        db,
        action="user.updated",
        resource_type="user",
        actor_id=actor.id,
        resource_id=target.id,
        metadata={
            "changed_fields": [
                k for k, v in payload.model_dump(exclude_none=True).items()
            ]
        },
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(target)
    return target


async def list_active_sessions(db: AsyncSession, *, user_id: UUID) -> list[RefreshToken]:
    """Return non-revoked, non-expired refresh token sessions for the user."""
    now = datetime.now(UTC)
    stmt = (
        select(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .order_by(RefreshToken.created_at.desc())
    )
    result = await db.scalars(stmt)
    return list(result.all())


async def revoke_session(
    db: AsyncSession, *, user_id: UUID, session_id: UUID
) -> None:
    """Revoke a specific refresh token session owned by the user."""
    session_row = await db.get(RefreshToken, session_id)
    if session_row is None or session_row.user_id != user_id:
        raise AppError(
            status_code=404,
            code="SESSION_NOT_FOUND",
            message="Session not found.",
        )
    if session_row.revoked_at is None:
        session_row.revoked_at = datetime.now(UTC)
        await db.commit()
