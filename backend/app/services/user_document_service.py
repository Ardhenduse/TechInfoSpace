"""Private per-user Docling document upload, immediate RAG indexing, and cleanup."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from ai_engine.embeddings.cache import build_embedding_cache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser, is_parseable_document
from ai_engine.rag.vector_store.factory import build_vector_store
from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.connection import get_session_factory
from app.database.models.user import User
from app.database.models.user_document import UserDocument
from app.schemas.user_document import UserDocumentDeleteResponse, UserDocumentResponse
from app.services.acl_service import require_workspace_role
from app.services.audit_service import record_audit
from app.services.outbox_service import enqueue_outbox_event
from app.storage.markdown_storage import LocalFilesystemStorage

_BLOCKED_EXTENSIONS = {".exe", ".bat", ".cmd", ".sh", ".ps1", ".dll", ".msi"}
_indexing_service_override: IndexingService | None = None


def set_user_document_indexing_override(service: IndexingService | None = None) -> None:
    """Allow tests to inject a deterministic IndexingService (mocked Docling + embeddings)."""
    global _indexing_service_override
    _indexing_service_override = service


def _get_storage() -> LocalFilesystemStorage:
    return LocalFilesystemStorage()


def _get_indexing_service() -> IndexingService:
    if _indexing_service_override is not None:
        return _indexing_service_override
    settings = get_settings()
    return IndexingService(
        storage_root=settings.storage_root,
        embedding_provider=OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_embed_model,
            cache=build_embedding_cache(settings.redis_url),
        ),
        vector_store=build_vector_store(
            provider=settings.vector_store_provider,
            session_factory=get_session_factory(),
            qdrant_host=settings.qdrant_host,
            qdrant_port=settings.qdrant_port,
            qdrant_grpc_port=settings.qdrant_grpc_port,
            qdrant_api_key=settings.qdrant_api_key or None,
            qdrant_prefer_grpc=settings.qdrant_prefer_grpc,
            qdrant_url=settings.qdrant_url or None,
            chroma_host=settings.chroma_host,
            chroma_port=settings.chroma_port,
        ),
        redis_url=settings.redis_url or None,
        docling_parser=DoclingHttpParser(
            base_url=settings.docling_base_url,
            timeout_seconds=settings.docling_timeout_seconds,
            do_ocr=settings.docling_do_ocr,
            api_key=settings.docling_api_key or None,
        ),
    )


async def _run_indexing_now(
    db: AsyncSession,
    *,
    doc: UserDocument,
    outbox_event,
    force: bool = False,
) -> None:
    """Run Docling -> chunk -> Ollama embed -> VectorStore immediately on upload/reindex."""
    indexing = _get_indexing_service()
    try:
        doc.status = "indexing"
        doc.last_error = None
        await db.flush()
        await indexing.index_user_document(db, document_id=doc.id, force=force)
        if outbox_event is not None:
            outbox_event.status = "completed"
            outbox_event.locked_by = None
            outbox_event.locked_at = None
            outbox_event.processed_at = datetime.now(UTC)
        await db.commit()
    except Exception as exc:
        doc.status = "failed"
        doc.last_error = str(exc)[:1000]
        if outbox_event is not None:
            outbox_event.status = "retry"
            outbox_event.locked_by = None
            outbox_event.locked_at = None
            outbox_event.next_retry_at = datetime.now(UTC)
            outbox_event.last_error = str(exc)[:1000]
        await db.commit()


async def _run_indexing_background(
    *,
    document_id: UUID,
    outbox_id: UUID,
    force: bool = True,
) -> None:
    """Execute Docling + embedding RAG pipeline in a fresh DB session after response returns."""
    from app.database.models.outbox import OutboxEvent

    async with get_session_factory()() as bg_db:
        doc = await bg_db.scalar(select(UserDocument).where(UserDocument.id == document_id))
        if doc is None:
            return
        outbox = await bg_db.scalar(select(OutboxEvent).where(OutboxEvent.id == outbox_id))
        await _run_indexing_now(bg_db, doc=doc, outbox_event=outbox, force=force)


async def upload_user_document(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    filename: str,
    mime_type: str,
    data: bytes,
    ip_address: str | None = None,
    background_tasks: BackgroundTasks | None = None,
) -> UserDocumentResponse:
    """Store a private user document and trigger the RAG indexing pipeline immediately."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    settings = get_settings()
    limit_bytes = settings.max_attachment_size_mb * 1024 * 1024
    if len(data) > limit_bytes:
        raise AppError(
            status_code=413,
            code="DOCUMENT_TOO_LARGE",
            message=f"File exceeds maximum size of {settings.max_attachment_size_mb} MB.",
        )

    suffix = Path(filename).suffix.lower()
    if suffix in _BLOCKED_EXTENSIONS or not is_parseable_document(filename):
        raise AppError(
            status_code=400,
            code="UNSUPPORTED_DOCUMENT_TYPE",
            message=(
                f"'{filename}' is not a supported Docling document format "
                "(e.g. .pdf, .docx, .pptx, .xlsx, .html, .md, .txt, .csv, .png, .jpg)."
            ),
        )

    doc_id = uuid4()
    stored = await _get_storage().save_user_document(
        user_id=user.id,
        document_id=doc_id,
        filename=filename,
        data=data,
    )
    doc = UserDocument(
        id=doc_id,
        workspace_id=workspace_id,
        user_id=user.id,
        filename=stored.sanitized_filename,
        mime_type=mime_type or "application/octet-stream",
        byte_size=stored.byte_size,
        sha256=stored.sha256,
        storage_rel_path=stored.storage_rel_path,
        status="pending",
    )
    db.add(doc)
    outbox = await enqueue_outbox_event(
        db,
        aggregate_type="user_document",
        aggregate_id=doc_id,
        workspace_id=workspace_id,
        event_type="user_document.upserted",
        payload={"user_id": str(user.id), "document_id": str(doc_id), "force": True},
    )
    # Claim inline/background so the OutboxWorker does not race with API execution
    outbox.status = "processing"
    outbox.locked_by = "api-bg" if background_tasks is not None else "api-inline"
    outbox.locked_at = datetime.now(UTC)
    await record_audit(
        db,
        actor_id=user.id,
        action="user_document.upload",
        resource_type="user_document",
        resource_id=doc_id,
        workspace_id=workspace_id,
        ip_address=ip_address,
        metadata={"filename": stored.sanitized_filename},
    )
    if background_tasks is not None:
        doc.status = "indexing"
    await db.commit()

    if background_tasks is not None:
        background_tasks.add_task(
            _run_indexing_background,
            document_id=doc.id,
            outbox_id=outbox.id,
            force=True,
        )
    else:
        await _run_indexing_now(db, doc=doc, outbox_event=outbox, force=True)
    await db.refresh(doc)
    return UserDocumentResponse.model_validate(doc)


async def list_user_documents(
    db: AsyncSession, *, user: User, workspace_id: UUID | None = None
) -> list[UserDocumentResponse]:
    """List strictly the authenticated user's own uploaded documents."""
    stmt = (
        select(UserDocument)
        .where(UserDocument.user_id == user.id)
        .order_by(UserDocument.created_at.desc())
    )
    if workspace_id is not None:
        await require_workspace_role(db, user=user, workspace_id=workspace_id)
        stmt = stmt.where(UserDocument.workspace_id == workspace_id)
    rows = list((await db.scalars(stmt)).all())
    return [UserDocumentResponse.model_validate(r) for r in rows]


async def _get_owned_document(
    db: AsyncSession, *, user: User, document_id: UUID
) -> UserDocument:
    doc = await db.scalar(
        select(UserDocument).where(
            UserDocument.id == document_id,
            UserDocument.user_id == user.id,
        )
    )
    if doc is None:
        raise AppError(
            status_code=404,
            code="DOCUMENT_NOT_FOUND",
            message="Document not found.",
        )
    return doc


async def get_user_document_file(
    db: AsyncSession, *, user: User, document_id: UUID
) -> tuple[UserDocumentResponse, bytes]:
    """Download an uploaded document strictly owned by the authenticated user."""
    doc = await _get_owned_document(db, user=user, document_id=document_id)
    content = await _get_storage().read_attachment(doc.storage_rel_path)
    return UserDocumentResponse.model_validate(doc), content


async def reindex_user_document(
    db: AsyncSession,
    *,
    user: User,
    document_id: UUID,
    background_tasks: BackgroundTasks | None = None,
) -> UserDocumentResponse:
    """Re-parse and re-embed an owned document into the vector store."""
    doc = await _get_owned_document(db, user=user, document_id=document_id)
    outbox = await enqueue_outbox_event(
        db,
        aggregate_type="user_document",
        aggregate_id=doc.id,
        workspace_id=doc.workspace_id,
        event_type="user_document.upserted",
        payload={"user_id": str(user.id), "document_id": str(doc.id), "force": True},
    )
    outbox.status = "processing"
    outbox.locked_by = "api-bg" if background_tasks is not None else "api-inline"
    outbox.locked_at = datetime.now(UTC)
    if background_tasks is not None:
        doc.status = "indexing"
        doc.last_error = None
    await db.commit()

    if background_tasks is not None:
        background_tasks.add_task(
            _run_indexing_background,
            document_id=doc.id,
            outbox_id=outbox.id,
            force=True,
        )
    else:
        await _run_indexing_now(db, doc=doc, outbox_event=outbox, force=True)
    await db.refresh(doc)
    return UserDocumentResponse.model_validate(doc)


async def delete_user_document(
    db: AsyncSession,
    *,
    user: User,
    document_id: UUID,
    ip_address: str | None = None,
) -> UserDocumentDeleteResponse:
    """Remove both stored file and vector DB chunks for a user-owned document."""
    doc = await _get_owned_document(db, user=user, document_id=document_id)
    vectors_deleted = await _get_indexing_service().delete_user_document_from_index(
        db, document_id=doc.id
    )
    file_deleted = await _get_storage().delete_stored_file(doc.storage_rel_path)

    await enqueue_outbox_event(
        db,
        aggregate_type="user_document",
        aggregate_id=doc.id,
        workspace_id=doc.workspace_id,
        event_type="user_document.deleted",
        payload={"user_id": str(user.id), "document_id": str(doc.id)},
    )
    await record_audit(
        db,
        actor_id=user.id,
        action="user_document.delete",
        resource_type="user_document",
        resource_id=doc.id,
        workspace_id=doc.workspace_id,
        ip_address=ip_address,
        metadata={"filename": doc.filename},
    )
    await db.delete(doc)
    await db.commit()
    return UserDocumentDeleteResponse(
        deleted=True,
        id=document_id,
        file_deleted=file_deleted,
        vectors_deleted=vectors_deleted,
    )
