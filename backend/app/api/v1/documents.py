"""Private per-user Docling-indexed document endpoints (/api/v1/documents)."""

from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.user_document import UserDocumentDeleteResponse, UserDocumentResponse
from app.services import user_document_service

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.get("", response_model=list[UserDocumentResponse])
async def list_my_documents(
    workspace_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserDocumentResponse]:
    """List only the authenticated user's uploaded private documents."""
    return await user_document_service.list_user_documents(
        db, user=current_user, workspace_id=workspace_id
    )


@router.post("", response_model=UserDocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_my_document(
    request: Request,
    background_tasks: BackgroundTasks,
    workspace_id: UUID = Form(...),
    async_rag: bool = Form(default=False),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserDocumentResponse:
    """Upload a Docling-supported document, store it, and trigger RAG indexing."""
    data = await file.read()
    return await user_document_service.upload_user_document(
        db,
        user=current_user,
        workspace_id=workspace_id,
        filename=file.filename or "document.pdf",
        mime_type=file.content_type or "application/octet-stream",
        data=data,
        ip_address=get_client_ip(request),
        background_tasks=background_tasks if async_rag else None,
    )


@router.get("/{document_id}/download")
async def download_my_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Download a private uploaded document owned by the current user."""
    meta, content = await user_document_service.get_user_document_file(
        db, user=current_user, document_id=document_id
    )
    return Response(
        content=content,
        media_type=meta.mime_type,
        headers={"Content-Disposition": f'inline; filename="{meta.filename}"'},
    )


@router.post("/{document_id}/reindex", response_model=UserDocumentResponse)
async def reindex_my_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    async_rag: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserDocumentResponse:
    """Re-parse and refresh vector chunks for an owned document."""
    return await user_document_service.reindex_user_document(
        db,
        user=current_user,
        document_id=document_id,
        background_tasks=background_tasks if async_rag else None,
    )


@router.delete("/{document_id}", response_model=UserDocumentDeleteResponse)
async def delete_my_document(
    document_id: UUID,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserDocumentDeleteResponse:
    """Delete an owned document from disk and purge all its vector DB chunks."""
    return await user_document_service.delete_user_document(
        db,
        user=current_user,
        document_id=document_id,
        ip_address=get_client_ip(request),
    )
