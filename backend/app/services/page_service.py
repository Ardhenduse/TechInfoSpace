"""Page management, versioning, Markdown coordination, comments, templates, and notifications."""

import difflib
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from ai_engine.rag.ingestion.docling_client import DoclingHttpParser, is_parseable_document
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.permissions import SpaceRole, WorkspaceRole
from app.database.models.page import (
    Comment,
    Label,
    Notification,
    Page,
    PageAttachment,
    PageLabel,
    PageRestriction,
    PageTemplate,
    PageVersion,
    StarredPage,
)
from app.database.models.user import User
from app.schemas.page import (
    AttachmentResponse,
    CommentCreateRequest,
    CommentResponse,
    CommentUpdateRequest,
    NotificationResponse,
    PageCopyRequest,
    PageCreateRequest,
    PageDraftSaveRequest,
    PageMoveRequest,
    PageResponse,
    PageRestrictionResponse,
    PageRestrictionsUpdateRequest,
    PageSummaryResponse,
    PageUpdateRequest,
    PageVersionDetailResponse,
    PageVersionSummary,
    TemplateCreateRequest,
    TemplateResponse,
)
from app.services.acl_service import (
    PageAccess,
    require_page_admin,
    require_page_edit,
    require_page_read,
    require_space_role,
    require_workspace_role,
    resolve_page_access,
    role_at_least,
)
from app.services.audit_service import record_audit
from app.services.outbox_service import enqueue_outbox_event
from app.storage.markdown_storage import LocalFilesystemStorage

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_MENTION_RE = re.compile(r"@([a-zA-Z0-9._-]+)")
_ALLOWED_MIME_PREFIXES = (
    "image/",
    "text/",
    "application/pdf",
    "application/json",
    "application/vnd.openxmlformats-officedocument.",
    "application/msword",
    "application/vnd.ms-",
    "application/rtf",
)
_BLOCKED_EXTENSIONS = {".exe", ".bat", ".cmd", ".sh", ".ps1", ".dll", ".msi"}


def _slugify(title: str) -> str:
    return _SLUG_RE.sub("-", title.lower().strip()).strip("-")[:120] or "untitled"


def _get_storage() -> LocalFilesystemStorage:
    return LocalFilesystemStorage(get_settings().storage_root)


async def _sync_page_labels(
    db: AsyncSession, *, workspace_id: UUID, page_id: UUID, label_names: list[str]
) -> None:
    """Replace labels on a page, creating workspace labels as needed."""
    await db.execute(delete(PageLabel).where(PageLabel.page_id == page_id))
    cleaned_names = sorted({name.strip().lower()[:80] for name in label_names if name.strip()})
    for name in cleaned_names:
        label = await db.scalar(
            select(Label).where(Label.workspace_id == workspace_id, Label.name == name)
        )
        if label is None:
            label = Label(workspace_id=workspace_id, name=name)
            db.add(label)
            await db.flush()
        db.add(PageLabel(page_id=page_id, label_id=label.id))


async def _get_page_labels(db: AsyncSession, *, page_id: UUID) -> list[str]:
    rows = await db.scalars(
        select(Label.name)
        .join(PageLabel, PageLabel.label_id == Label.id)
        .where(PageLabel.page_id == page_id)
        .order_by(Label.name.asc())
    )
    return list(rows.all())


async def _build_breadcrumbs(db: AsyncSession, *, page: Page) -> list[dict[str, str]]:
    ancestor_ids = [UUID(part) for part in page.path.split("/") if part]
    if not ancestor_ids:
        return []
    rows = list((await db.scalars(select(Page).where(Page.id.in_(ancestor_ids)))).all())
    by_id = {row.id: row for row in rows}
    return [
        {"id": str(aid), "title": by_id[aid].title}
        for aid in ancestor_ids
        if aid in by_id and by_id[aid].deleted_at is None
    ]


async def _build_page_response(
    db: AsyncSession,
    *,
    user: User,
    page: Page,
    access: PageAccess,
    content_md: str,
) -> PageResponse:
    labels = await _get_page_labels(db, page_id=page.id)
    starred = await db.scalar(
        select(StarredPage).where(
            StarredPage.user_id == user.id, StarredPage.page_id == page.id
        )
    )
    breadcrumbs = await _build_breadcrumbs(db, page=page)
    return PageResponse(
        id=page.id,
        workspace_id=page.workspace_id,
        space_id=page.space_id,
        parent_id=page.parent_id,
        path=page.path,
        depth=page.depth,
        sort_order=page.sort_order,
        slug=page.slug,
        title=page.title,
        status=page.status,
        version=page.version,
        is_restricted=page.is_restricted,
        owner_id=page.owner_id,
        last_edited_by=page.last_edited_by,
        updated_at=page.updated_at,
        published_at=page.published_at,
        content_md=content_md,
        draft_content_md=page.draft_content_md,
        draft_updated_at=page.draft_updated_at,
        current_content_hash=page.current_content_hash,
        labels=labels,
        is_starred=starred is not None,
        can_edit=access.can_edit,
        can_admin=access.can_admin,
        breadcrumbs=breadcrumbs,
    )


async def _enqueue_page_index_event(db: AsyncSession, *, page: Page, event_type: str) -> None:
    """Emit idempotent page indexing or deletion outbox event."""
    await enqueue_outbox_event(
        db,
        aggregate_type="page",
        aggregate_id=page.id,
        workspace_id=page.workspace_id,
        event_type=event_type,
        payload={
            "page_id": str(page.id),
            "space_id": str(page.space_id),
            "version": page.version,
            "content_hash": page.current_content_hash,
            "storage_rel_path": page.storage_rel_path,
            "status": page.status,
        },
        idempotency_key=f"{event_type}:{page.id}:v{page.version}:{page.current_content_hash[:12]}",
    )


async def create_page(
    db: AsyncSession,
    *,
    user: User,
    payload: PageCreateRequest,
    ip_address: str | None = None,
) -> PageResponse:
    """Create a page, write v1.md + content.md atomically, and emit outbox if published."""
    space, role = await require_space_role(
        db, user=user, space_id=payload.space_id, minimum_role=SpaceRole.CONTRIBUTOR.value
    )
    if not role_at_least(role, SpaceRole.CONTRIBUTOR.value):
        raise AppError(status_code=403, code="FORBIDDEN", message="Cannot create pages here.")

    parent_path = ""
    depth = 0
    if payload.parent_id is not None:
        parent = await db.get(Page, payload.parent_id)
        if parent is None or parent.deleted_at is not None or parent.space_id != space.id:
            raise AppError(
                status_code=404, code="PARENT_PAGE_NOT_FOUND", message="Parent page not found."
            )
        parent_path = parent.path
        depth = parent.depth + 1

    page_id = uuid4()
    full_path = f"{parent_path}/{page_id}"
    now = datetime.now(UTC)

    storage = _get_storage()
    stored = await storage.write_page_version(
        workspace_id=space.workspace_id,
        space_id=space.id,
        page_id=page_id,
        version_number=1,
        content_md=payload.content_md,
        metadata={"title": payload.title.strip(), "status": payload.status, "author_id": user.id},
    )

    page = Page(
        id=page_id,
        workspace_id=space.workspace_id,
        space_id=space.id,
        parent_id=payload.parent_id,
        path=full_path,
        depth=depth,
        slug=_slugify(payload.title),
        title=payload.title.strip(),
        status=payload.status,
        version=1,
        storage_rel_path=stored.storage_rel_path,
        current_content_hash=stored.content_hash,
        owner_id=user.id,
        last_edited_by=user.id,
        published_at=now if payload.status == "published" else None,
    )
    db.add(page)
    await db.flush()

    db.add(
        PageVersion(
            page_id=page.id,
            version_number=1,
            title=page.title,
            version_rel_path=stored.version_rel_path,
            content_hash=stored.content_hash,
            byte_size=stored.byte_size,
            change_summary=payload.change_summary or "Initial version",
            is_draft=payload.status == "draft",
            created_by=user.id,
        )
    )
    await _sync_page_labels(
        db, workspace_id=space.workspace_id, page_id=page.id, label_names=payload.labels
    )

    if page.status == "published":
        await _enqueue_page_index_event(db, page=page, event_type="page.upserted")

    await record_audit(
        db,
        workspace_id=space.workspace_id,
        actor_id=user.id,
        action="page.create",
        resource_type="page",
        resource_id=page.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(page)

    access = await resolve_page_access(db, user=user, page=page)
    return await _build_page_response(
        db, user=user, page=page, access=access, content_md=payload.content_md
    )


async def get_page(db: AsyncSession, *, user: User, page_id: UUID) -> PageResponse:
    """Read a page after enforcing ACL checks."""
    page, access = await require_page_read(db, user=user, page_id=page_id)
    content_md = await _get_storage().read_page_content(page.storage_rel_path)
    return await _build_page_response(
        db, user=user, page=page, access=access, content_md=content_md
    )


async def update_page(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    payload: PageUpdateRequest,
    ip_address: str | None = None,
) -> PageResponse:
    """Update page with optimistic concurrency control and immutable version snapshot."""
    page, access = await require_page_edit(db, user=user, page_id=page_id)

    if page.version != payload.expected_version:
        raise AppError(
            status_code=409,
            code="PAGE_VERSION_CONFLICT",
            message="Page was modified by another user. Reload and merge your changes.",
            details={"current_version": page.version},
        )

    storage = _get_storage()
    current_content = await storage.read_page_content(page.storage_rel_path)
    next_content = payload.content_md if payload.content_md is not None else current_content
    next_title = payload.title.strip() if payload.title is not None else page.title
    next_status = payload.status if payload.status is not None else page.status
    next_version = page.version + 1

    stored = await storage.write_page_version(
        workspace_id=page.workspace_id,
        space_id=page.space_id,
        page_id=page.id,
        version_number=next_version,
        content_md=next_content,
        metadata={"title": next_title, "status": next_status, "author_id": user.id},
    )

    result = await db.execute(
        update(Page)
        .where(Page.id == page.id, Page.version == payload.expected_version)
        .values(
            title=next_title,
            slug=_slugify(next_title),
            status=next_status,
            version=next_version,
            storage_rel_path=stored.storage_rel_path,
            current_content_hash=stored.content_hash,
            draft_content_md=None,
            draft_updated_at=None,
            last_edited_by=user.id,
            published_at=datetime.now(UTC)
            if next_status == "published" and page.published_at is None
            else page.published_at,
            updated_at=datetime.now(UTC),
        )
    )
    if result.rowcount == 0:
        raise AppError(
            status_code=409,
            code="PAGE_VERSION_CONFLICT",
            message="Concurrent update conflict.",
        )

    db.expire(page)
    refreshed = await db.get(Page, page_id)
    assert refreshed is not None

    db.add(
        PageVersion(
            page_id=refreshed.id,
            version_number=next_version,
            title=next_title,
            version_rel_path=stored.version_rel_path,
            content_hash=stored.content_hash,
            byte_size=stored.byte_size,
            change_summary=payload.change_summary,
            is_draft=next_status == "draft",
            created_by=user.id,
        )
    )
    if payload.labels is not None:
        await _sync_page_labels(
            db,
            workspace_id=refreshed.workspace_id,
            page_id=refreshed.id,
            label_names=payload.labels,
        )

    if next_status == "published":
        await _enqueue_page_index_event(db, page=refreshed, event_type="page.upserted")
    elif page.status == "published" and next_status == "archived":
        await _enqueue_page_index_event(db, page=refreshed, event_type="page.deleted")

    await record_audit(
        db,
        workspace_id=refreshed.workspace_id,
        actor_id=user.id,
        action="page.update",
        resource_type="page",
        resource_id=refreshed.id,
        metadata={"version": next_version, "status": next_status},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(refreshed)
    return await _build_page_response(
        db, user=user, page=refreshed, access=access, content_md=next_content
    )


async def save_page_draft(
    db: AsyncSession, *, user: User, page_id: UUID, payload: PageDraftSaveRequest
) -> PageResponse:
    """Autosave draft content without creating a new published version."""
    page, access = await require_page_edit(db, user=user, page_id=page_id)
    page.draft_content_md = payload.content_md
    if payload.title is not None:
        page.title = payload.title.strip()
        page.slug = _slugify(page.title)
    page.draft_updated_at = datetime.now(UTC)
    page.last_edited_by = user.id
    await db.commit()
    await db.refresh(page)
    content_md = await _get_storage().read_page_content(page.storage_rel_path)
    return await _build_page_response(
        db, user=user, page=page, access=access, content_md=content_md
    )


async def publish_page(
    db: AsyncSession, *, user: User, page_id: UUID, ip_address: str | None = None
) -> PageResponse:
    """Publish a draft (incorporating draft_content_md if present)."""
    page, _ = await require_page_edit(db, user=user, page_id=page_id)
    content = (
        page.draft_content_md
        if page.draft_content_md is not None
        else await _get_storage().read_page_content(page.storage_rel_path)
    )
    return await update_page(
        db,
        user=user,
        page_id=page_id,
        payload=PageUpdateRequest(
            expected_version=page.version,
            content_md=content,
            status="published",
            change_summary="Published page",
        ),
        ip_address=ip_address,
    )


async def delete_page(
    db: AsyncSession, *, user: User, page_id: UUID, ip_address: str | None = None
) -> None:
    """Soft-delete a page and emit vector/FTS cleanup outbox event."""
    page, _ = await require_page_admin(db, user=user, page_id=page_id)
    page.deleted_at = datetime.now(UTC)
    await _enqueue_page_index_event(db, page=page, event_type="page.deleted")
    await record_audit(
        db,
        workspace_id=page.workspace_id,
        actor_id=user.id,
        action="page.delete",
        resource_type="page",
        resource_id=page.id,
        ip_address=ip_address,
    )
    await db.commit()


async def move_page(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    payload: PageMoveRequest,
    ip_address: str | None = None,
) -> PageResponse:
    """Move a page (and update descendant paths) within or across spaces."""
    page, access = await require_page_edit(db, user=user, page_id=page_id)
    target_space_id = payload.target_space_id or page.space_id
    await require_space_role(
        db, user=user, space_id=target_space_id, minimum_role=SpaceRole.EDITOR.value
    )

    new_parent_path = ""
    new_depth = 0
    if payload.target_parent_id is not None:
        if payload.target_parent_id == page.id:
            raise AppError(
                status_code=400, code="INVALID_MOVE", message="Cannot move a page under itself."
            )
        parent = await db.get(Page, payload.target_parent_id)
        if parent is None or parent.deleted_at is not None or parent.space_id != target_space_id:
            raise AppError(
                status_code=404, code="PARENT_PAGE_NOT_FOUND", message="Target parent not found."
            )
        if parent.path.startswith(f"{page.path}/"):
            raise AppError(
                status_code=400,
                code="CYCLE_DETECTED",
                message="Cannot move a page under its own descendant.",
            )
        new_parent_path = parent.path
        new_depth = parent.depth + 1

    old_path = page.path
    new_path = f"{new_parent_path}/{page.id}"
    depth_delta = new_depth - page.depth

    descendants = list(
        (
            await db.scalars(
                select(Page).where(Page.path.like(f"{old_path}/%"), Page.deleted_at.is_(None))
            )
        ).all()
    )
    for child in descendants:
        child.path = new_path + child.path[len(old_path) :]
        child.depth += depth_delta
        child.space_id = target_space_id

    page.space_id = target_space_id
    page.parent_id = payload.target_parent_id
    page.path = new_path
    page.depth = new_depth
    page.sort_order = payload.sort_order
    page.updated_at = datetime.now(UTC)

    await record_audit(
        db,
        workspace_id=page.workspace_id,
        actor_id=user.id,
        action="page.move",
        resource_type="page",
        resource_id=page.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(page)
    content_md = await _get_storage().read_page_content(page.storage_rel_path)
    return await _build_page_response(
        db, user=user, page=page, access=access, content_md=content_md
    )


async def copy_page(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    payload: PageCopyRequest,
    ip_address: str | None = None,
) -> PageResponse:
    """Duplicate a page (and optionally children) into target space/parent."""
    source, _ = await require_page_read(db, user=user, page_id=page_id)
    target_space_id = payload.target_space_id or source.space_id
    source_content = await _get_storage().read_page_content(source.storage_rel_path)
    labels = await _get_page_labels(db, page_id=source.id)

    copied_root = await create_page(
        db,
        user=user,
        payload=PageCreateRequest(
            space_id=target_space_id,
            parent_id=payload.target_parent_id,
            title=payload.new_title or f"Copy of {source.title}",
            content_md=source_content,
            status="published" if source.status == "published" else "draft",
            labels=labels,
            change_summary=f"Copied from {source.title}",
        ),
        ip_address=ip_address,
    )

    if payload.include_children:
        children = list(
            (
                await db.scalars(
                    select(Page).where(Page.parent_id == source.id, Page.deleted_at.is_(None))
                )
            ).all()
        )
        for child in children:
            if (await resolve_page_access(db, user=user, page=child)).can_read:
                await copy_page(
                    db,
                    user=user,
                    page_id=child.id,
                    payload=PageCopyRequest(
                        target_space_id=target_space_id,
                        target_parent_id=copied_root.id,
                        new_title=child.title,
                        include_children=True,
                    ),
                    ip_address=ip_address,
                )
    return copied_root


async def list_page_history(
    db: AsyncSession, *, user: User, page_id: UUID
) -> list[PageVersionSummary]:
    """Return immutable version history for a page."""
    await require_page_read(db, user=user, page_id=page_id)
    rows = list(
        (
            await db.scalars(
                select(PageVersion)
                .where(PageVersion.page_id == page_id)
                .order_by(PageVersion.version_number.desc())
            )
        ).all()
    )
    return [PageVersionSummary.model_validate(row) for row in rows]


async def get_page_version_detail(
    db: AsyncSession, *, user: User, page_id: UUID, version_number: int
) -> PageVersionDetailResponse:
    """Return historical Markdown snapshot and unified diff from prior version."""
    await require_page_read(db, user=user, page_id=page_id)
    target = await db.scalar(
        select(PageVersion).where(
            PageVersion.page_id == page_id, PageVersion.version_number == version_number
        )
    )
    if target is None:
        raise AppError(
            status_code=404, code="VERSION_NOT_FOUND", message="Page version not found."
        )
    storage = _get_storage()
    content = await storage.read_version_content(target.version_rel_path)

    diff_text = ""
    if version_number > 1:
        prev = await db.scalar(
            select(PageVersion).where(
                PageVersion.page_id == page_id,
                PageVersion.version_number == version_number - 1,
            )
        )
        if prev is not None:
            prev_content = await storage.read_version_content(prev.version_rel_path)
            diff_lines = difflib.unified_diff(
                prev_content.splitlines(keepends=True),
                content.splitlines(keepends=True),
                fromfile=f"v{version_number - 1}.md",
                tofile=f"v{version_number}.md",
            )
            diff_text = "".join(diff_lines)

    return PageVersionDetailResponse(
        id=target.id,
        page_id=target.page_id,
        version_number=target.version_number,
        title=target.title,
        content_hash=target.content_hash,
        byte_size=target.byte_size,
        change_summary=target.change_summary,
        is_draft=target.is_draft,
        created_by=target.created_by,
        created_at=target.created_at,
        content_md=content,
        diff_from_previous=diff_text,
    )


async def restore_page_version(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    version_number: int,
    ip_address: str | None = None,
) -> PageResponse:
    """Restore a historical version as a new immutable head version."""
    page, _ = await require_page_edit(db, user=user, page_id=page_id)
    target = await db.scalar(
        select(PageVersion).where(
            PageVersion.page_id == page_id, PageVersion.version_number == version_number
        )
    )
    if target is None:
        raise AppError(
            status_code=404, code="VERSION_NOT_FOUND", message="Page version not found."
        )
    historical_md = await _get_storage().read_version_content(target.version_rel_path)
    return await update_page(
        db,
        user=user,
        page_id=page_id,
        payload=PageUpdateRequest(
            expected_version=page.version,
            title=target.title,
            content_md=historical_md,
            change_summary=f"Restored from v{version_number}",
        ),
        ip_address=ip_address,
    )


async def list_page_restrictions(
    db: AsyncSession, *, user: User, page_id: UUID
) -> list[PageRestrictionResponse]:
    """List page-level ACL restrictions."""
    await require_page_read(db, user=user, page_id=page_id)
    rows = list(
        (
            await db.scalars(
                select(PageRestriction).where(PageRestriction.page_id == page_id)
            )
        ).all()
    )
    return [PageRestrictionResponse.model_validate(r) for r in rows]


async def update_page_restrictions(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    payload: PageRestrictionsUpdateRequest,
    ip_address: str | None = None,
) -> list[PageRestrictionResponse]:
    """Update page-level read/edit restrictions and emit ACL outbox sync."""
    page, _ = await require_page_admin(db, user=user, page_id=page_id)
    await db.execute(delete(PageRestriction).where(PageRestriction.page_id == page_id))

    page.is_restricted = payload.is_restricted and len(payload.restrictions) > 0
    created: list[PageRestriction] = []
    if page.is_restricted:
        for entry in payload.restrictions:
            row = PageRestriction(
                page_id=page_id,
                principal_type=entry.principal_type,
                principal_id=entry.principal_id,
                access_level=entry.access_level,
            )
            db.add(row)
            created.append(row)

    await enqueue_outbox_event(
        db,
        aggregate_type="page",
        aggregate_id=page.id,
        workspace_id=page.workspace_id,
        event_type="acl.updated",
        payload={"page_id": str(page.id), "is_restricted": page.is_restricted},
    )
    await record_audit(
        db,
        workspace_id=page.workspace_id,
        actor_id=user.id,
        action="page.restrictions_update",
        resource_type="page",
        resource_id=page.id,
        metadata={"is_restricted": page.is_restricted, "count": len(created)},
        ip_address=ip_address,
    )
    await db.commit()
    for row in created:
        await db.refresh(row)
    return [PageRestrictionResponse.model_validate(r) for r in created]


async def upload_attachment(
    db: AsyncSession,
    *,
    user: User,
    page_id: UUID,
    filename: str,
    mime_type: str,
    data: bytes,
) -> AttachmentResponse:
    """Validate and persist a file attachment for a page."""
    page, _ = await require_page_edit(db, user=user, page_id=page_id)
    max_bytes = get_settings().max_attachment_size_mb if hasattr(
        get_settings(), "max_attachment_size_mb"
    ) else 25
    limit_bytes = max_bytes * 1024 * 1024
    if len(data) > limit_bytes:
        raise AppError(
            status_code=413,
            code="ATTACHMENT_TOO_LARGE",
            message=f"File exceeds maximum size of {max_bytes} MB.",
        )

    lower_name = filename.lower()
    if any(lower_name.endswith(ext) for ext in _BLOCKED_EXTENSIONS):
        raise AppError(
            status_code=400,
            code="DISALLOWED_FILE_TYPE",
            message="Executable file types are not permitted.",
        )
    if mime_type and not mime_type.startswith(_ALLOWED_MIME_PREFIXES):
        if not (mime_type == "application/octet-stream" and is_parseable_document(filename)):
            raise AppError(
                status_code=400,
                code="DISALLOWED_MIME_TYPE",
                message=f"Unsupported attachment MIME type: {mime_type}",
            )

    attachment_id = uuid4()
    stored = await _get_storage().save_attachment(
        workspace_id=page.workspace_id,
        space_id=page.space_id,
        page_id=page.id,
        attachment_id=attachment_id,
        filename=filename,
        data=data,
    )
    row = PageAttachment(
        id=attachment_id,
        page_id=page.id,
        filename=stored.sanitized_filename,
        mime_type=mime_type or "application/octet-stream",
        byte_size=stored.byte_size,
        sha256=stored.sha256,
        storage_rel_path=stored.storage_rel_path,
        uploaded_by=user.id,
    )
    db.add(row)
    await enqueue_outbox_event(
        db,
        aggregate_type="attachment",
        aggregate_id=attachment_id,
        workspace_id=page.workspace_id,
        event_type="attachment.upserted",
        payload={"page_id": str(page.id), "attachment_id": str(attachment_id)},
    )
    await db.commit()
    await db.refresh(row)
    return AttachmentResponse.model_validate(row)


async def import_document_as_page(
    db: AsyncSession,
    *,
    user: User,
    space_id: UUID,
    filename: str,
    mime_type: str,
    data: bytes,
    title: str | None = None,
    parent_id: UUID | None = None,
    status: str = "draft",
    ip_address: str | None = None,
) -> PageResponse:
    """Parse an uploaded PDF/Office/HTML/Markdown file via Docling and create a Wiki page."""
    if not is_parseable_document(filename):
        raise AppError(
            status_code=400,
            code="UNSUPPORTED_DOCUMENT_TYPE",
            message=f"File '{filename}' is not a supported document format.",
        )

    settings = get_settings()
    parser = DoclingHttpParser(
        base_url=settings.docling_base_url,
        timeout_seconds=settings.docling_timeout_seconds,
        do_ocr=settings.docling_do_ocr,
        api_key=settings.docling_api_key or None,
    )
    content_md = await parser.parse_bytes(
        filename=filename,
        data=data,
        mime_type=mime_type or "application/octet-stream",
    )
    resolved_title = (title or Path(filename).stem).strip() or "Imported Document"
    return await create_page(
        db,
        user=user,
        payload=PageCreateRequest(
            space_id=space_id,
            parent_id=parent_id,
            title=resolved_title[:500],
            content_md=content_md,
            status=status,
            change_summary=f"Imported via Docling from {Path(filename).name}",
        ),
        ip_address=ip_address,
    )


async def list_attachments(
    db: AsyncSession, *, user: User, page_id: UUID
) -> list[AttachmentResponse]:
    """List attachments for a readable page."""
    await require_page_read(db, user=user, page_id=page_id)
    rows = list(
        (
            await db.scalars(
                select(PageAttachment)
                .where(PageAttachment.page_id == page_id)
                .order_by(PageAttachment.created_at.desc())
            )
        ).all()
    )
    return [AttachmentResponse.model_validate(r) for r in rows]


async def get_attachment_data(
    db: AsyncSession, *, user: User, page_id: UUID, attachment_id: UUID
) -> tuple[PageAttachment, bytes]:
    """Fetch attachment metadata and bytes after ACL check."""
    await require_page_read(db, user=user, page_id=page_id)
    row = await db.get(PageAttachment, attachment_id)
    if row is None or row.page_id != page_id:
        raise AppError(
            status_code=404, code="ATTACHMENT_NOT_FOUND", message="Attachment not found."
        )
    content = await _get_storage().read_attachment(row.storage_rel_path)
    return row, content


async def export_page(
    db: AsyncSession, *, user: User, page_id: UUID, format_type: str = "md"
) -> tuple[str, bytes, str]:
    """Export a page as raw Markdown or a zip archive with attachments."""
    page, _ = await require_page_read(db, user=user, page_id=page_id)
    storage = _get_storage()
    content_md = await storage.read_page_content(page.storage_rel_path)
    if format_type == "zip":
        atts = list(
            (
                await db.scalars(select(PageAttachment).where(PageAttachment.page_id == page_id))
            ).all()
        )
        bundle = await storage.build_export_zip(
            title=page.title,
            content_md=content_md,
            attachments=[(a.filename, a.storage_rel_path) for a in atts],
        )
        return f"{page.slug}.zip", bundle, "application/zip"
    return f"{page.slug}.md", content_md.encode("utf-8"), "text/markdown; charset=utf-8"


async def list_comments(
    db: AsyncSession, *, user: User, page_id: UUID
) -> list[CommentResponse]:
    """List non-deleted comments on a page."""
    await require_page_read(db, user=user, page_id=page_id)
    stmt = (
        select(Comment, User)
        .join(User, User.id == Comment.author_id)
        .where(Comment.page_id == page_id, Comment.deleted_at.is_(None))
        .order_by(Comment.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        CommentResponse(
            id=c.id,
            page_id=c.page_id,
            parent_id=c.parent_id,
            author_id=c.author_id,
            author_name=u.full_name,
            author_username=u.username,
            body=c.body,
            anchor_ref=c.anchor_ref,
            is_resolved=c.is_resolved,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c, u in rows
    ]


async def create_comment(
    db: AsyncSession, *, user: User, page_id: UUID, payload: CommentCreateRequest
) -> CommentResponse:
    """Add a comment and generate notifications for mentioned @usernames."""
    page, _ = await require_page_read(db, user=user, page_id=page_id)
    comment = Comment(
        page_id=page.id,
        parent_id=payload.parent_id,
        author_id=user.id,
        body=payload.body.strip(),
        anchor_ref=payload.anchor_ref,
    )
    db.add(comment)
    await db.flush()

    mentioned_usernames = {m.lower() for m in _MENTION_RE.findall(payload.body)}
    if mentioned_usernames:
        mentioned_users = list(
            (await db.scalars(select(User).where(User.username.in_(mentioned_usernames)))).all()
        )
        for target in mentioned_users:
            if target.id != user.id:
                db.add(
                    Notification(
                        user_id=target.id,
                        type="mention",
                        payload={
                            "page_id": str(page.id),
                            "page_title": page.title,
                            "comment_id": str(comment.id),
                            "mentioned_by": user.username,
                        },
                    )
                )

    if page.owner_id != user.id:
        db.add(
            Notification(
                user_id=page.owner_id,
                type="comment",
                payload={
                    "page_id": str(page.id),
                    "page_title": page.title,
                    "comment_id": str(comment.id),
                    "author": user.username,
                },
            )
        )

    await db.commit()
    await db.refresh(comment)
    return CommentResponse(
        id=comment.id,
        page_id=comment.page_id,
        parent_id=comment.parent_id,
        author_id=comment.author_id,
        author_name=user.full_name,
        author_username=user.username,
        body=comment.body,
        anchor_ref=comment.anchor_ref,
        is_resolved=comment.is_resolved,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


async def update_comment(
    db: AsyncSession, *, user: User, comment_id: UUID, payload: CommentUpdateRequest
) -> CommentResponse:
    """Update comment text (author) or resolved state (author or page editor)."""
    comment = await db.get(Comment, comment_id)
    if comment is None or comment.deleted_at is not None:
        raise AppError(status_code=404, code="COMMENT_NOT_FOUND", message="Comment not found.")
    _, access = await require_page_read(db, user=user, page_id=comment.page_id)

    if payload.body is not None and comment.author_id != user.id:
        raise AppError(
            status_code=403, code="FORBIDDEN", message="Only the author may edit this comment."
        )
    if payload.is_resolved is not None and comment.author_id != user.id and not access.can_edit:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Insufficient permissions to resolve comment.",
        )

    if payload.body is not None:
        comment.body = payload.body.strip()
    if payload.is_resolved is not None:
        comment.is_resolved = payload.is_resolved
    comment.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(comment)
    author = await db.get(User, comment.author_id)
    assert author is not None
    return CommentResponse(
        id=comment.id,
        page_id=comment.page_id,
        parent_id=comment.parent_id,
        author_id=comment.author_id,
        author_name=author.full_name,
        author_username=author.username,
        body=comment.body,
        anchor_ref=comment.anchor_ref,
        is_resolved=comment.is_resolved,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


async def toggle_star(db: AsyncSession, *, user: User, page_id: UUID) -> bool:
    """Star or unstar a readable page; returns new starred boolean."""
    await require_page_read(db, user=user, page_id=page_id)
    existing = await db.scalar(
        select(StarredPage).where(
            StarredPage.user_id == user.id, StarredPage.page_id == page_id
        )
    )
    if existing is not None:
        await db.delete(existing)
        await db.commit()
        return False
    db.add(StarredPage(user_id=user.id, page_id=page_id))
    await db.commit()
    return True


async def list_recent_pages(
    db: AsyncSession, *, user: User, workspace_id: UUID, limit: int = 12
) -> list[PageSummaryResponse]:
    """List recently updated readable pages inside a workspace."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    candidates = list(
        (
            await db.scalars(
                select(Page)
                .where(Page.workspace_id == workspace_id, Page.deleted_at.is_(None))
                .order_by(Page.updated_at.desc())
                .limit(limit * 3)
            )
        ).all()
    )
    visible: list[PageSummaryResponse] = []
    for p in candidates:
        if (await resolve_page_access(db, user=user, page=p)).can_read:
            visible.append(PageSummaryResponse.model_validate(p))
            if len(visible) >= limit:
                break
    return visible


async def list_starred_pages(
    db: AsyncSession, *, user: User, workspace_id: UUID
) -> list[PageSummaryResponse]:
    """List pages starred by the user inside a workspace."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    rows = list(
        (
            await db.scalars(
                select(Page)
                .join(StarredPage, StarredPage.page_id == Page.id)
                .where(
                    StarredPage.user_id == user.id,
                    Page.workspace_id == workspace_id,
                    Page.deleted_at.is_(None),
                )
                .order_by(StarredPage.created_at.desc())
            )
        ).all()
    )
    return [
        PageSummaryResponse.model_validate(p)
        for p in rows
        if (await resolve_page_access(db, user=user, page=p)).can_read
    ]


async def list_templates(
    db: AsyncSession, *, user: User, workspace_id: UUID, space_id: UUID | None = None
) -> list[TemplateResponse]:
    """List reusable page templates in a workspace or space."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    stmt = select(PageTemplate).where(PageTemplate.workspace_id == workspace_id)
    if space_id is not None:
        stmt = stmt.where((PageTemplate.space_id == space_id) | (PageTemplate.space_id.is_(None)))
    rows = list((await db.scalars(stmt.order_by(PageTemplate.name.asc()))).all())
    return [TemplateResponse.model_validate(t) for t in rows]


async def create_template(
    db: AsyncSession, *, user: User, payload: TemplateCreateRequest
) -> TemplateResponse:
    """Create a page template (Editor+ required)."""
    await require_workspace_role(
        db,
        user=user,
        workspace_id=payload.workspace_id,
        minimum_role=WorkspaceRole.EDITOR.value,
    )
    tpl = PageTemplate(
        workspace_id=payload.workspace_id,
        space_id=payload.space_id,
        name=payload.name.strip(),
        description=payload.description,
        content_markdown=payload.content_markdown,
        category=payload.category,
        created_by=user.id,
    )
    db.add(tpl)
    await db.commit()
    await db.refresh(tpl)
    return TemplateResponse.model_validate(tpl)


async def list_notifications(db: AsyncSession, *, user: User) -> list[NotificationResponse]:
    """Return user's latest notifications."""
    rows = list(
        (
            await db.scalars(
                select(Notification)
                .where(Notification.user_id == user.id)
                .order_by(Notification.created_at.desc())
                .limit(50)
            )
        ).all()
    )
    return [NotificationResponse.model_validate(n) for n in rows]


async def mark_notification_read(
    db: AsyncSession, *, user: User, notification_id: UUID
) -> NotificationResponse:
    """Mark a notification as read."""
    row = await db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise AppError(
            status_code=404, code="NOTIFICATION_NOT_FOUND", message="Notification not found."
        )
    row.is_read = True
    await db.commit()
    await db.refresh(row)
    return NotificationResponse.model_validate(row)
