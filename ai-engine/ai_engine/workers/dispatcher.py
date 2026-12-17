"""TaskDispatcher abstraction allowing brokerless PostgreSQL outbox or future brokers."""

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID


@dataclass(frozen=True)
class DispatchedJob:
    """Normalized background job claimed from PostgreSQL outbox or external broker."""

    job_id: UUID
    aggregate_type: str
    aggregate_id: UUID
    workspace_id: UUID
    event_type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


class TaskDispatcher(Protocol):
    """Abstraction decouples worker loop from PostgreSQL polling vs RabbitMQ/Redis Streams."""

    async def claim_batch(self, limit: int) -> list[DispatchedJob]: ...

    async def ack(self, job_id: UUID) -> None: ...

    async def nack(self, job_id: UUID, error: str, *, attempts: int, max_attempts: int) -> None: ...
