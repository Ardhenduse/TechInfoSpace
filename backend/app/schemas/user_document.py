"""Pydantic schemas for private per-user Docling-indexed documents."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class UserDocumentResponse(BaseModel):
    """Serialized private user document with RAG indexing status."""

    model_config = {"from_attributes": True}

    id: UUID
    workspace_id: UUID
    user_id: UUID
    filename: str
    mime_type: str
    byte_size: int
    sha256: str
    status: str
    chunk_count: int
    index_version: str | None = None
    last_error: str | None = None
    indexed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class UserDocumentDeleteResponse(BaseModel):
    """Confirmation of file and vector DB cleanup after document deletion."""

    deleted: bool
    id: UUID
    file_deleted: bool
    vectors_deleted: bool
