"""Transactional outbox writer for brokerless PostgreSQL indexing queue."""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.outbox import OutboxEvent


async def enqueue_outbox_event(
    db: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: UUID,
    workspace_id: UUID,
    event_type: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
) -> OutboxEvent:
    """Insert an idempotent outbox event inside the caller's transaction."""
    key = idempotency_key or f"{event_type}:{aggregate_id}:{uuid4().hex}"
    existing = await db.scalar(select(OutboxEvent).where(OutboxEvent.idempotency_key == key))
    if existing is not None:
        return existing

    event = OutboxEvent(
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        workspace_id=workspace_id,
        event_type=event_type,
        payload=payload,
        idempotency_key=key,
        status="pending",
    )
    db.add(event)
    return event
