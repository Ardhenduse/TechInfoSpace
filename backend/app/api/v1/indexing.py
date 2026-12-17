"""Page indexing status and manual reindex triggers."""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models.rag import PageIndexState
from app.database.models.user import User
from app.schemas.search import PageIndexStatusResponse
from app.services.acl_service import require_page_edit, require_page_read
from app.services.outbox_service import enqueue_outbox_event

router = APIRouter(prefix="/indexing", tags=["Indexing"])


@router.post("/reindex/{page_id}", status_code=status.HTTP_202_ACCEPTED)
async def trigger_reindex(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Queue a page reindex event into outbox_events."""
    page, _ = await require_page_edit(db, user=current_user, page_id=page_id)
    await enqueue_outbox_event(
        db,
        aggregate_type="page",
        aggregate_id=page.id,
        workspace_id=page.workspace_id,
        event_type="reindex.requested",
        payload={"page_id": str(page.id), "force": True},
    )
    await db.commit()
    return {"status": "queued", "page_id": str(page.id)}


@router.get("/status/{page_id}", response_model=PageIndexStatusResponse)
async def get_indexing_status(
    page_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PageIndexStatusResponse:
    """Return current indexing status for a readable page."""
    await require_page_read(db, user=current_user, page_id=page_id)
    state = await db.get(PageIndexState, page_id)
    if state is None:
        return PageIndexStatusResponse(page_id=page_id, status="pending", chunk_count=0)
    return PageIndexStatusResponse(
        page_id=state.page_id,
        status=state.status,
        index_version=state.index_version,
        indexed_version=state.indexed_version,
        chunk_count=state.chunk_count,
        last_error=state.last_error,
        indexed_at=state.indexed_at,
    )
