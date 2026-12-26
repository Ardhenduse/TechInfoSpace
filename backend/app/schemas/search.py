"""Pydantic schemas for search, indexing status, and outbox queue monitoring."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """Single permission-validated search result."""

    page_id: UUID
    space_id: UUID
    page_title: str
    section_title: str
    heading_path: str
    page_version: int
    snippet: str
    score: float
    chunk_id: str | None = None
    document_type: str = "page"


class SearchResponse(BaseModel):
    """Search API response."""

    query: str
    mode: str
    total: int
    hits: list[SearchHit] = Field(default_factory=list)


class PageIndexStatusResponse(BaseModel):
    """Indexing status for a single page."""

    page_id: UUID
    status: str
    index_version: str | None = None
    indexed_version: int | None = None
    chunk_count: int = 0
    last_error: str | None = None
    indexed_at: datetime | None = None


class QueueStatusResponse(BaseModel):
    """Outbox event queue counts by status."""

    pending: int
    processing: int
    retry: int
    completed: int
    dead_letter: int
