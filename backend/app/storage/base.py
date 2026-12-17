"""Storage backend protocol and data classes for canonical Markdown persistence."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class StoredPageWriteResult:
    """Result of an atomic page Markdown write."""

    storage_rel_path: str
    version_rel_path: str
    content_hash: str
    byte_size: int


@dataclass(frozen=True)
class StoredAttachmentResult:
    """Result of an attachment write."""

    storage_rel_path: str
    sha256: str
    byte_size: int
    sanitized_filename: str


class StorageBackend(Protocol):
    """Abstraction over local filesystem or future object storage."""

    async def write_page_version(
        self,
        *,
        workspace_id: UUID,
        space_id: UUID,
        page_id: UUID,
        version_number: int,
        content_md: str,
        metadata: dict[str, object],
    ) -> StoredPageWriteResult: ...

    async def read_page_content(self, storage_rel_path: str) -> str: ...

    async def read_version_content(self, version_rel_path: str) -> str: ...

    async def save_attachment(
        self,
        *,
        workspace_id: UUID,
        space_id: UUID,
        page_id: UUID,
        attachment_id: UUID,
        filename: str,
        data: bytes,
    ) -> StoredAttachmentResult: ...

    async def read_attachment(self, storage_rel_path: str) -> bytes: ...

    async def cleanup_orphan_temp_files(self, max_age_seconds: int = 3600) -> int: ...
