"""Pages, versions, restrictions, attachments, export, comments, and stars endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.page import (
    AttachmentResponse,
    CommentCreateRequest,
    CommentResponse,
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
)
from app.schemas.search import SearchHit
from app.services import discovery_service, page_service

router = APIRouter(prefix="/pages", tags=["Pages"])


@router.get("/recent", response_model=list[PageSummaryResponse])
async def list_recent(
    workspace_id: UUID = Query(...),
    limit: int = Query(default=12, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PageSummaryResponse]:
    """List recently updated readable pages in a workspace."""
    return await page_service.list_recent_pages(
        db, user=current_user, workspace_id=workspace_id, limit=limit
    )


@router.get("/starred", response_model=list[PageSummaryResponse])
async def list_starred(
    workspace_id: UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PageSummaryResponse]:
    """List pages starred by the current user."""
    return await page_service.list_starred_pages(
        db, user=current_user, workspace_id=workspace_id
    )


@router.post("/import", response_model=PageResponse, status_code=status.HTTP_201_CREATED)
async def import_document_page(
    request: Request,
    space_id: UUID = Form(...),
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    parent_id: UUID | None = Form(default=None),
    page_status: str = Form(default="draft"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Parse PDF/DOCX/PPTX/XLSX/HTML/MD via Docling Server and create a Confluence page."""
    data = await file.read()
    return await page_service.import_document_as_page(
        db,
        user=current_user,
        space_id=space_id,
        filename=file.filename or "document.pdf",
        mime_type=file.content_type or "application/octet-stream",
        data=data,
        title=title,
        parent_id=parent_id,
        status=page_status,
        ip_address=get_client_ip(request),
    )


@router.post("", response_model=PageResponse, status_code=status.HTTP_201_CREATED)
async def create_page(
    payload: PageCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Create a page and persist canonical Markdown + initial v1.md."""
    return await page_service.create_page(
        db, user=current_user, payload=payload, ip_address=get_client_ip(request)
    )


@router.get("/{page_id}", response_model=PageResponse)
async def get_page(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Read a page with its canonical Markdown body and permissions."""
    return await page_service.get_page(db, user=current_user, page_id=page_id)


@router.put("/{page_id}", response_model=PageResponse)
async def update_page(
    page_id: UUID,
    payload: PageUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Update a page with optimistic concurrency and create a new immutable version."""
    return await page_service.update_page(
        db,
        user=current_user,
        page_id=page_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.patch("/{page_id}/draft", response_model=PageResponse)
async def save_draft(
    page_id: UUID,
    payload: PageDraftSaveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Autosave draft content without creating a new published version."""
    return await page_service.save_page_draft(
        db, user=current_user, page_id=page_id, payload=payload
    )


@router.post("/{page_id}/publish", response_model=PageResponse)
async def publish_page(
    page_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Publish page draft."""
    return await page_service.publish_page(
        db, user=current_user, page_id=page_id, ip_address=get_client_ip(request)
    )


@router.delete("/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_page(
    page_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Soft-delete page and emit vector cleanup outbox event."""
    await page_service.delete_page(
        db, user=current_user, page_id=page_id, ip_address=get_client_ip(request)
    )


@router.post("/{page_id}/move", response_model=PageResponse)
async def move_page(
    page_id: UUID,
    payload: PageMoveRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Move a page under a new parent or space."""
    return await page_service.move_page(
        db,
        user=current_user,
        page_id=page_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.post("/{page_id}/copy", response_model=PageResponse, status_code=status.HTTP_201_CREATED)
async def copy_page(
    page_id: UUID,
    payload: PageCopyRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Duplicate a page (and optionally its children)."""
    return await page_service.copy_page(
        db,
        user=current_user,
        page_id=page_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.get("/{page_id}/history", response_model=list[PageVersionSummary])
async def list_history(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PageVersionSummary]:
    """List immutable version history for a page."""
    return await page_service.list_page_history(db, user=current_user, page_id=page_id)


@router.get("/{page_id}/history/{version_number}", response_model=PageVersionDetailResponse)
async def get_history_version(
    page_id: UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageVersionDetailResponse:
    """Retrieve historical Markdown snapshot and unified diff."""
    return await page_service.get_page_version_detail(
        db, user=current_user, page_id=page_id, version_number=version_number
    )


@router.post("/{page_id}/restore/{version_number}", response_model=PageResponse)
async def restore_version(
    page_id: UUID,
    version_number: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageResponse:
    """Restore a historical version as a new version."""
    return await page_service.restore_page_version(
        db,
        user=current_user,
        page_id=page_id,
        version_number=version_number,
        ip_address=get_client_ip(request),
    )


@router.get("/{page_id}/restrictions", response_model=list[PageRestrictionResponse])
async def list_restrictions(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PageRestrictionResponse]:
    """List page-level ACL restrictions."""
    return await page_service.list_page_restrictions(db, user=current_user, page_id=page_id)


@router.put("/{page_id}/restrictions", response_model=list[PageRestrictionResponse])
async def update_restrictions(
    page_id: UUID,
    payload: PageRestrictionsUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[PageRestrictionResponse]:
    """Replace page-level read/edit restrictions."""
    return await page_service.update_page_restrictions(
        db,
        user=current_user,
        page_id=page_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.get("/{page_id}/attachments", response_model=list[AttachmentResponse])
async def list_attachments(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AttachmentResponse]:
    """List page attachments."""
    return await page_service.list_attachments(db, user=current_user, page_id=page_id)


@router.post(
    "/{page_id}/attachments",
    response_model=AttachmentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    page_id: UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AttachmentResponse:
    """Upload a validated file attachment."""
    data = await file.read()
    return await page_service.upload_attachment(
        db,
        user=current_user,
        page_id=page_id,
        filename=file.filename or "attachment.bin",
        mime_type=file.content_type or "application/octet-stream",
        data=data,
    )


@router.get("/{page_id}/attachments/{attachment_id}")
async def download_attachment(
    page_id: UUID,
    attachment_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download a page attachment after verifying read ACL."""
    meta, content = await page_service.get_attachment_data(
        db, user=current_user, page_id=page_id, attachment_id=attachment_id
    )
    return Response(
        content=content,
        media_type=meta.mime_type,
        headers={"Content-Disposition": f'inline; filename="{meta.filename}"'},
    )


@router.get("/{page_id}/export")
async def export_page(
    page_id: UUID,
    format: str = Query(default="md", pattern=r"^(md|zip)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export page as Markdown or zip bundle."""
    filename, data, media_type = await page_service.export_page(
        db, user=current_user, page_id=page_id, format_type=format
    )
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{page_id}/comments", response_model=list[CommentResponse])
async def list_comments(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CommentResponse]:
    """List page comments."""
    return await page_service.list_comments(db, user=current_user, page_id=page_id)


@router.post(
    "/{page_id}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_comment(
    page_id: UUID,
    payload: CommentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CommentResponse:
    """Create a comment on a page."""
    return await page_service.create_comment(
        db, user=current_user, page_id=page_id, payload=payload
    )


@router.post("/{page_id}/star")
async def toggle_star(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    """Toggle star status for a page."""
    starred = await page_service.toggle_star(db, user=current_user, page_id=page_id)
    return {"is_starred": starred}


@router.get("/{page_id}/related", response_model=list[SearchHit])
async def list_related_pages(
    page_id: UUID,
    limit: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SearchHit]:
    """Discover related accessible pages via hybrid similarity."""
    return await discovery_service.find_related_pages(
        db, user=current_user, page_id=page_id, limit=limit
    )
