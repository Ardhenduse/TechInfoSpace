"""Space management, permissions, hierarchical page tree, and Markdown import endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.page import PageCreateRequest
from app.schemas.space import (
    MarkdownImportResponse,
    SpaceCreateRequest,
    SpacePermissionResponse,
    SpacePermissionsUpdateRequest,
    SpaceResponse,
    SpaceTreeNode,
    SpaceUpdateRequest,
)
from app.services import page_service, space_service

router = APIRouter(prefix="/spaces", tags=["Spaces"])


@router.get("", response_model=list[SpaceResponse])
async def list_spaces(
    workspace_id: UUID = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SpaceResponse]:
    """List accessible spaces inside a workspace."""
    return await space_service.list_spaces(db, user=current_user, workspace_id=workspace_id)


@router.post("", response_model=SpaceResponse, status_code=status.HTTP_201_CREATED)
async def create_space(
    payload: SpaceCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SpaceResponse:
    """Create a space."""
    return await space_service.create_space(
        db, user=current_user, payload=payload, ip_address=get_client_ip(request)
    )


@router.get("/{space_id}", response_model=SpaceResponse)
async def get_space(
    space_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SpaceResponse:
    """Get space details."""
    return await space_service.get_space(db, user=current_user, space_id=space_id)


@router.patch("/{space_id}", response_model=SpaceResponse)
async def update_space(
    space_id: UUID,
    payload: SpaceUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SpaceResponse:
    """Update space metadata or archive state."""
    return await space_service.update_space(
        db,
        user=current_user,
        space_id=space_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.get("/{space_id}/permissions", response_model=list[SpacePermissionResponse])
async def list_space_permissions(
    space_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SpacePermissionResponse]:
    """List explicit permissions on a space."""
    return await space_service.list_space_permissions(db, user=current_user, space_id=space_id)


@router.put("/{space_id}/permissions", response_model=list[SpacePermissionResponse])
async def update_space_permissions(
    space_id: UUID,
    payload: SpacePermissionsUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SpacePermissionResponse]:
    """Replace explicit permissions on a space."""
    return await space_service.update_space_permissions(
        db,
        user=current_user,
        space_id=space_id,
        payload=payload,
        ip_address=get_client_ip(request),
    )


@router.get("/{space_id}/tree", response_model=list[SpaceTreeNode])
async def get_space_tree(
    space_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SpaceTreeNode]:
    """Return nested page hierarchy tree filtered by user read ACLs."""
    return await space_service.get_space_page_tree(db, user=current_user, space_id=space_id)


@router.post(
    "/{space_id}/import",
    response_model=MarkdownImportResponse,
    status_code=status.HTTP_201_CREATED,
)
async def import_markdown(
    space_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    parent_id: UUID | None = Form(default=None),
    title: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MarkdownImportResponse:
    """Import a Markdown (.md) file as a new published page in the space."""
    raw = await file.read()
    content_md = raw.decode("utf-8", errors="replace")
    resolved_title = title or (file.filename or "Imported Page").rsplit(".", 1)[0]
    page = await page_service.create_page(
        db,
        user=current_user,
        payload=PageCreateRequest(
            space_id=space_id,
            parent_id=parent_id,
            title=resolved_title,
            content_md=content_md,
            status="published",
            change_summary=f"Imported from {file.filename}",
        ),
        ip_address=get_client_ip(request),
    )
    return MarkdownImportResponse(page_id=page.id, title=page.title, version=page.version)
