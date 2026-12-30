"""Seed 4 development users and a shared Dev Sandbox workspace in TechInfoSpaceDB."""

import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.database.connection import get_engine, get_session_factory  # noqa: E402
from app.services.dev_seed_service import DEFAULT_DEV_PASSWORD, seed_dev_users  # noqa: E402


async def main() -> None:
    """Create the 4 development users if absent and attach workspace roles."""
    get_settings()
    password = os.getenv("DEV_USER_PASSWORD", DEFAULT_DEV_PASSWORD)
    factory = get_session_factory()
    async with factory() as session:
        users = await seed_dev_users(session, password=password)
        for user in users:
            print(f"Seeded dev user: {user.email} ({user.system_role})")
    await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
