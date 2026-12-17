"""SQLAlchemy declarative base and shared column types."""

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Shared declarative base for all TechInfoSpaceDB models."""


class TimestampMixin:
    """Standard created_at / updated_at columns."""

    created_at: DateTime = DateTime(timezone=True)
