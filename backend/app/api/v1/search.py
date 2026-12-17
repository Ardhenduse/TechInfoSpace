"""Permission-aware hybrid, semantic, and keyword search endpoint."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models.user import User
from app.schemas.search import SearchResponse
from app.services import search_service

router = APIRouter(prefix="/search", tags=["Search"])


@router.get("", response_model=SearchResponse)
async def search(
    q: str = Query(..., min_length=1, max_length=500),
    workspace_id: UUID = Query(...),
    space_id: UUID | None = Query(default=None),
    mode: str = Query(default="hybrid", pattern=r"^(hybrid|semantic|keyword)$"),
    exact_phrase: bool = Query(default=False),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    """Search accessible pages using hybrid (default), semantic, or keyword retrieval."""
    return await search_service.search_workspace(
        db,
        user=current_user,
        query=q,
        workspace_id=workspace_id,
        space_id=space_id,
        mode=mode,
        exact_phrase=exact_phrase,
        limit=limit,
    )
