"""Tests for atomic Markdown storage, immutability, hashing, path traversal, and recovery."""

import os
import time
from pathlib import Path
from uuid import uuid4

import pytest
from app.core.exceptions import AppError
from app.storage.markdown_storage import LocalFilesystemStorage, sanitize_filename


@pytest.mark.asyncio
async def test_atomic_write_and_immutable_versions(tmp_path: Path) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")
    wid, sid, pid = uuid4(), uuid4(), uuid4()

    v1 = await storage.write_page_version(
        workspace_id=wid,
        space_id=sid,
        page_id=pid,
        version_number=1,
        content_md="# Hello\r\nWorld",
        metadata={"title": "Doc 1"},
    )
    assert await storage.read_page_content(v1.storage_rel_path) == "# Hello\nWorld"
    assert await storage.read_version_content(v1.version_rel_path) == "# Hello\nWorld"

    v2 = await storage.write_page_version(
        workspace_id=wid,
        space_id=sid,
        page_id=pid,
        version_number=2,
        content_md="# Hello\nUpdated",
        metadata={"title": "Doc 1"},
    )
    assert v2.content_hash != v1.content_hash
    # v1 remains untouched
    assert await storage.read_version_content(v1.version_rel_path) == "# Hello\nWorld"
    assert await storage.read_page_content(v2.storage_rel_path) == "# Hello\nUpdated"

    # Attempting to overwrite v1 with different content must raise 409
    with pytest.raises(AppError) as exc_info:
        await storage.write_page_version(
            workspace_id=wid,
            space_id=sid,
            page_id=pid,
            version_number=1,
            content_md="tampered",
            metadata={"title": "Doc 1"},
        )
    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_path_traversal_and_orphan_temp_cleanup(tmp_path: Path) -> None:
    storage = LocalFilesystemStorage(tmp_path / "storage")

    with pytest.raises(AppError) as exc_info:
        storage.resolve_safe_path("../../etc/passwd")
    assert exc_info.value.code == "PATH_TRAVERSAL_BLOCKED"

    assert sanitize_filename("../../evil<script>.png") == "evil_script_.png"

    orphan = storage.root / ".content.md.tmp.abc123"
    orphan.write_bytes(b"incomplete")
    stale_time = time.time() - 7200
    os.utime(orphan, (stale_time, stale_time))

    removed = await storage.cleanup_orphan_temp_files(max_age_seconds=3600)
    assert removed == 1
    assert not orphan.exists()
