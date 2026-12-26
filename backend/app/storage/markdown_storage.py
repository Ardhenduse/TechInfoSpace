"""Atomic local filesystem Markdown storage with SHA-256 hashing and path-traversal guards."""

import asyncio
import hashlib
import io
import json
import os
import re
import time
import zipfile
from collections import defaultdict
from pathlib import Path
from uuid import UUID, uuid4

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.storage.base import StoredAttachmentResult, StoredPageWriteResult

_SAFE_FILENAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")
_page_locks: dict[UUID, asyncio.Lock] = defaultdict(asyncio.Lock)


def compute_sha256(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def normalize_markdown(content_md: str) -> str:
    """Normalize line endings to LF for deterministic hashing across OSes."""
    return content_md.replace("\r\n", "\n").replace("\r", "\n")


def sanitize_filename(filename: str) -> str:
    """Sanitize a user-provided filename and block path traversal characters."""
    if "\x00" in filename or "/" in filename or "\\" in filename or ".." in filename:
        base = Path(filename.replace("\x00", "")).name
    else:
        base = filename
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        return "attachment.bin"
    return cleaned[:160]


class LocalFilesystemStorage:
    """Canonical Markdown filesystem store rooted at STORAGE_ROOT."""

    def __init__(self, root_dir: str | Path | None = None) -> None:
        raw_root = root_dir if root_dir is not None else get_settings().storage_root
        self.root = Path(raw_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_safe_path(self, rel_path: str) -> Path:
        """Resolve a storage-relative path and enforce containment inside root."""
        if not rel_path or "\x00" in rel_path:
            raise AppError(
                status_code=400,
                code="INVALID_STORAGE_PATH",
                message="Invalid storage path.",
            )
        candidate = (self.root / rel_path).resolve()
        if not candidate.is_relative_to(self.root):
            raise AppError(
                status_code=400,
                code="PATH_TRAVERSAL_BLOCKED",
                message="Access outside canonical storage root is forbidden.",
            )
        return candidate

    def page_dir_rel(self, workspace_id: UUID, space_id: UUID, page_id: UUID) -> Path:
        """Return relative path to a page directory."""
        return (
            Path("workspaces")
            / str(workspace_id)
            / "spaces"
            / str(space_id)
            / "pages"
            / str(page_id)
        )

    @staticmethod
    def _atomic_write_bytes(target_path: Path, data: bytes) -> None:
        """Write bytes to a sibling temp file, fsync, and atomically replace target."""
        target_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = target_path.parent / f".{target_path.name}.tmp.{uuid4().hex}"
        try:
            with open(temp_path, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target_path)
        except Exception:
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            raise

    async def write_page_version(
        self,
        *,
        workspace_id: UUID,
        space_id: UUID,
        page_id: UUID,
        version_number: int,
        content_md: str,
        metadata: dict[str, object],
    ) -> StoredPageWriteResult:
        """Persist immutable version file v{n}.md, metadata.json, and active content.md."""
        normalized = normalize_markdown(content_md)
        encoded = normalized.encode("utf-8")
        content_hash = compute_sha256(encoded)

        rel_dir = self.page_dir_rel(workspace_id, space_id, page_id)
        content_rel = (rel_dir / "content.md").as_posix()
        version_rel = (rel_dir / "versions" / f"v{version_number}.md").as_posix()
        meta_rel = (rel_dir / "metadata.json").as_posix()

        content_path = self.resolve_safe_path(content_rel)
        version_path = self.resolve_safe_path(version_rel)
        meta_path = self.resolve_safe_path(meta_rel)

        meta_payload = json.dumps(
            {
                **metadata,
                "page_id": str(page_id),
                "workspace_id": str(workspace_id),
                "space_id": str(space_id),
                "version": version_number,
                "content_hash": content_hash,
            },
            indent=2,
            default=str,
        ).encode("utf-8")

        async with _page_locks[page_id]:
            if version_path.exists():
                existing_hash = compute_sha256(version_path.read_bytes())
                if existing_hash != content_hash:
                    raise AppError(
                        status_code=409,
                        code="IMMUTABLE_VERSION_EXISTS",
                        message=f"Version v{version_number} already exists with different content.",
                    )
            else:
                await asyncio.to_thread(self._atomic_write_bytes, version_path, encoded)

            await asyncio.to_thread(self._atomic_write_bytes, meta_path, meta_payload)
            await asyncio.to_thread(self._atomic_write_bytes, content_path, encoded)

        return StoredPageWriteResult(
            storage_rel_path=content_rel,
            version_rel_path=version_rel,
            content_hash=content_hash,
            byte_size=len(encoded),
        )

    async def read_page_content(self, storage_rel_path: str) -> str:
        """Read canonical content.md for a page."""
        path = self.resolve_safe_path(storage_rel_path)
        if not path.exists():
            raise AppError(
                status_code=404,
                code="PAGE_FILE_MISSING",
                message="Canonical Markdown file could not be found.",
            )
        return await asyncio.to_thread(path.read_text, encoding="utf-8")

    async def read_version_content(self, version_rel_path: str) -> str:
        """Read an immutable historical Markdown snapshot."""
        path = self.resolve_safe_path(version_rel_path)
        if not path.exists():
            raise AppError(
                status_code=404,
                code="VERSION_FILE_MISSING",
                message="Requested page version snapshot was not found.",
            )
        return await asyncio.to_thread(path.read_text, encoding="utf-8")

    async def save_attachment(
        self,
        *,
        workspace_id: UUID,
        space_id: UUID,
        page_id: UUID,
        attachment_id: UUID,
        filename: str,
        data: bytes,
    ) -> StoredAttachmentResult:
        """Persist a page attachment safely under attachments/."""
        safe_name = sanitize_filename(filename)
        rel_path = (
            self.page_dir_rel(workspace_id, space_id, page_id)
            / "attachments"
            / f"{attachment_id}_{safe_name}"
        ).as_posix()
        target = self.resolve_safe_path(rel_path)
        await asyncio.to_thread(self._atomic_write_bytes, target, data)
        return StoredAttachmentResult(
            storage_rel_path=rel_path,
            sha256=compute_sha256(data),
            byte_size=len(data),
            sanitized_filename=safe_name,
        )

    async def read_attachment(self, storage_rel_path: str) -> bytes:
        """Read attachment bytes safely."""
        path = self.resolve_safe_path(storage_rel_path)
        if not path.exists():
            raise AppError(
                status_code=404,
                code="ATTACHMENT_NOT_FOUND",
                message="Attachment file was not found.",
            )
        return await asyncio.to_thread(path.read_bytes)

    async def save_user_document(
        self,
        *,
        user_id: UUID,
        document_id: UUID,
        filename: str,
        data: bytes,
    ) -> StoredAttachmentResult:
        """Persist a private user-uploaded document under user_documents/<user_id>/."""
        safe_name = sanitize_filename(filename)
        rel_path = f"user_documents/{user_id}/{document_id}_{safe_name}"
        target = self.resolve_safe_path(rel_path)
        await asyncio.to_thread(self._atomic_write_bytes, target, data)
        return StoredAttachmentResult(
            storage_rel_path=rel_path,
            sha256=compute_sha256(data),
            byte_size=len(data),
            sanitized_filename=safe_name,
        )

    async def delete_stored_file(self, storage_rel_path: str) -> bool:
        """Safely delete a stored file from STORAGE_ROOT if it exists."""
        path = self.resolve_safe_path(storage_rel_path)
        if not path.exists():
            return False
        await asyncio.to_thread(path.unlink, True)
        return True

    async def build_export_zip(
        self,
        *,
        title: str,
        content_md: str,
        attachments: list[tuple[str, str]],
    ) -> bytes:
        """Create an in-memory zip archive containing page Markdown and attachments."""
        buf = io.BytesIO()
        safe_title = sanitize_filename(title) or "page"
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{safe_title}.md", content_md)
            for fname, rel_path in attachments:
                path = self.resolve_safe_path(rel_path)
                if path.exists():
                    zf.writestr(f"attachments/{sanitize_filename(fname)}", path.read_bytes())
        return buf.getvalue()

    async def cleanup_orphan_temp_files(self, max_age_seconds: int = 3600) -> int:
        """Remove orphaned *.tmp.* files left by interrupted atomic writes."""
        cutoff = time.time() - max_age_seconds

        def _cleanup() -> int:
            removed = 0
            for candidate in self.root.rglob("*.tmp.*"):
                if candidate.is_file() and candidate.stat().st_mtime < cutoff:
                    candidate.unlink(missing_ok=True)
                    removed += 1
            return removed

        return await asyncio.to_thread(_cleanup)
