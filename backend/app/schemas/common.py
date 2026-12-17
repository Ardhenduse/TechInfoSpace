"""Common API response schemas."""

from pydantic import BaseModel


class DependencyHealth(BaseModel):
    """Health status for an individual dependency."""

    status: str
    detail: str | None = None


class HealthResponse(BaseModel):
    """Aggregate service health payload."""

    status: str
    service: str
    database: DependencyHealth
    redis: DependencyHealth
    ollama: DependencyHealth
    chromadb: DependencyHealth
