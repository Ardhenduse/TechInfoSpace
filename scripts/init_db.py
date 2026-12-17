"""Bootstrap initial System Administrator account in TechInfoSpaceDB."""

import asyncio
import os
import sys
from pathlib import Path

from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.permissions import SystemRole  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.connection import get_engine, get_session_factory  # noqa: E402
from app.database.models.user import User  # noqa: E402


async def bootstrap_admin() -> None:
    """Create initial system administrator if no matching account exists."""
    get_settings()
    email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "admin@techinfospace.local").lower().strip()
    username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "admin").lower().strip()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "ChangeMeAdmin123!")
    full_name = os.getenv("BOOTSTRAP_ADMIN_FULL_NAME", "System Administrator")

    factory = get_session_factory()
    async with factory() as session:
        existing = await session.scalar(select(User).where(User.email == email))
        if existing:
            print(f"System admin already exists: {existing.email}")
        else:
            admin = User(
                email=email,
                username=username,
                full_name=full_name,
                password_hash=hash_password(password),
                system_role=SystemRole.SYSTEM_ADMIN.value,
                is_active=True,
            )
            session.add(admin)
            await session.commit()
            print(f"Created initial system administrator: {email}")

    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(bootstrap_admin())
