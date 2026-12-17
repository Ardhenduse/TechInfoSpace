"""Authentication service implementing registration, login, and refresh token rotation."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.permissions import SystemRole
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.database.models.user import RefreshToken, User
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
    UserPublic,
)
from app.services.audit_service import record_audit


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g., from SQLite test DB) to UTC-aware."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def _issue_token_pair(
    db: AsyncSession,
    *,
    user: User,
    family_id: UUID | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> TokenPairResponse:
    """Create a JWT access token and persist a hashed refresh token record."""
    settings = get_settings()
    raw_refresh, token_hash = generate_refresh_token()
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=token_hash,
            family_id=family_id or uuid4(),
            user_agent=user_agent,
            ip_address=ip_address,
            expires_at=expires_at,
        )
    )
    access_token = create_access_token(
        subject=user.id,
        email=user.email,
        system_role=user.system_role,
    )
    return TokenPairResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


async def register_user(
    db: AsyncSession,
    *,
    payload: RegisterRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> AuthSessionResponse:
    """Register a new member account and issue an initial session."""
    settings = get_settings()
    if not settings.allow_self_registration:
        raise AppError(
            status_code=403,
            code="REGISTRATION_DISABLED",
            message="Self-registration is disabled by administrator policy.",
        )

    normalized_email = payload.email.lower().strip()
    normalized_username = payload.username.lower().strip()

    existing = await db.scalar(
        select(User).where(
            or_(User.email == normalized_email, User.username == normalized_username)
        )
    )
    if existing is not None:
        raise AppError(
            status_code=409,
            code="USER_ALREADY_EXISTS",
            message="An account with that email or username already exists.",
        )

    user = User(
        email=normalized_email,
        username=normalized_username,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        system_role=SystemRole.MEMBER.value,
        is_active=True,
        last_login_at=datetime.now(UTC),
    )
    db.add(user)
    await db.flush()

    tokens = await _issue_token_pair(
        db, user=user, user_agent=user_agent, ip_address=ip_address
    )
    await record_audit(
        db,
        action="auth.register",
        resource_type="user",
        actor_id=user.id,
        resource_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(user)
    return AuthSessionResponse(tokens=tokens, user=UserPublic.model_validate(user))


async def login_user(
    db: AsyncSession,
    *,
    payload: LoginRequest,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> AuthSessionResponse:
    """Authenticate credentials and issue access + refresh tokens."""
    normalized_email = payload.email.lower().strip()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
        )
    if not user.is_active:
        raise AppError(
            status_code=403,
            code="ACCOUNT_DISABLED",
            message="This user account is deactivated.",
        )

    user.last_login_at = datetime.now(UTC)
    tokens = await _issue_token_pair(
        db, user=user, user_agent=user_agent, ip_address=ip_address
    )
    await record_audit(
        db,
        action="auth.login",
        resource_type="user",
        actor_id=user.id,
        resource_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(user)
    return AuthSessionResponse(tokens=tokens, user=UserPublic.model_validate(user))


async def rotate_refresh_token(
    db: AsyncSession,
    *,
    raw_refresh_token: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> AuthSessionResponse:
    """Rotate a valid refresh token and revoke its family on token-reuse detection."""
    token_hash = hash_refresh_token(raw_refresh_token)
    stored = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if stored is None:
        raise AppError(
            status_code=401,
            code="INVALID_REFRESH_TOKEN",
            message="Refresh token is invalid.",
        )

    now = datetime.now(UTC)
    if stored.revoked_at is not None:
        # Token reuse indicates possible theft; revoke every active token in the family.
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == stored.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await record_audit(
            db,
            action="auth.token_reuse_detected",
            resource_type="refresh_token",
            actor_id=stored.user_id,
            resource_id=stored.id,
            metadata={"family_id": str(stored.family_id)},
            ip_address=ip_address,
        )
        await db.commit()
        raise AppError(
            status_code=401,
            code="REFRESH_TOKEN_REUSED",
            message="Refresh token was already used; session family revoked.",
        )

    if _as_utc(stored.expires_at) <= now:
        stored.revoked_at = now
        await db.commit()
        raise AppError(
            status_code=401,
            code="REFRESH_TOKEN_EXPIRED",
            message="Refresh token has expired.",
        )

    user = await db.get(User, stored.user_id)
    if user is None or not user.is_active:
        raise AppError(
            status_code=401,
            code="ACCOUNT_UNAVAILABLE",
            message="User account is unavailable.",
        )

    stored.revoked_at = now
    tokens = await _issue_token_pair(
        db,
        user=user,
        family_id=stored.family_id,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    await record_audit(
        db,
        action="auth.refresh",
        resource_type="user",
        actor_id=user.id,
        resource_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
    return AuthSessionResponse(tokens=tokens, user=UserPublic.model_validate(user))


async def logout_session(
    db: AsyncSession,
    *,
    user: User,
    raw_refresh_token: str | None,
    ip_address: str | None = None,
) -> None:
    """Revoke the provided refresh token (or all active tokens for the user if omitted)."""
    now = datetime.now(UTC)
    if raw_refresh_token:
        token_hash = hash_refresh_token(raw_refresh_token)
        await db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.id,
                RefreshToken.token_hash == token_hash,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
    else:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    await record_audit(
        db,
        action="auth.logout",
        resource_type="user",
        actor_id=user.id,
        resource_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
