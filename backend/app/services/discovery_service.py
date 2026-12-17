"""Knowledge Discovery service: related pages, outdated docs, duplicates, and knowledge gaps."""

from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models.page import Comment, Page, PageVersion
from app.database.models.user import User
from app.schemas.search import SearchHit
from app.services import page_service, search_service
from app.services.acl_service import require_page_read, require_workspace_role, resolve_page_access


async def find_related_pages(
    db: AsyncSession, *, user: User, page_id: UUID, limit: int = 5
) -> list[SearchHit]:
    """Find related readable pages via hybrid similarity, excluding the seed page."""
    await require_page_read(db, user=user, page_id=page_id)
    seed = await page_service.get_page(db, user=user, page_id=page_id)
    res = await search_service.search_workspace(
        db,
        user=user,
        query=f"{seed.title} {seed.content_md[:300]}",
        workspace_id=seed.workspace_id,
        mode="hybrid",
        limit=limit + 3,
    )
    filtered: list[SearchHit] = []
    seen_pages: set[UUID] = {page_id}
    for hit in res.hits:
        if hit.page_id in seen_pages:
            continue
        seen_pages.add(hit.page_id)
        filtered.append(hit)
        if len(filtered) >= limit:
            break
    return filtered


async def analyze_workspace_knowledge(
    db: AsyncSession,
    *,
    user: User,
    workspace_id: UUID,
    stale_days: int = 90,
) -> dict[str, object]:
    """Surface outdated pages, potential duplicates, short/stub gaps, and active docs."""
    await require_workspace_role(db, user=user, workspace_id=workspace_id)
    pages = list(
        (
            await db.scalars(
                select(Page)
                .where(Page.workspace_id == workspace_id, Page.deleted_at.is_(None))
                .order_by(Page.updated_at.desc())
                .limit(200)
            )
        ).all()
    )

    readable: list[Page] = []
    for p in pages:
        if (await resolve_page_access(db, user=user, page=p)).can_read:
            readable.append(p)

    cutoff = datetime.now(UTC) - timedelta(days=stale_days)
    outdated: list[dict[str, object]] = []
    knowledge_gaps: list[dict[str, object]] = []

    latest_sizes: dict[UUID, int] = {}
    if readable:
        ver_rows = (
            await db.execute(
                select(
                    PageVersion.page_id, PageVersion.version_number, PageVersion.byte_size
                ).where(PageVersion.page_id.in_([p.id for p in readable]))
            )
        ).all()
        best_ver: dict[UUID, int] = {}
        for pid, vnum, bsize in ver_rows:
            if vnum >= best_ver.get(pid, 0):
                best_ver[pid] = vnum
                latest_sizes[pid] = int(bsize)

    for p in readable:
        updated = p.updated_at if p.updated_at.tzinfo else p.updated_at.replace(tzinfo=UTC)
        if updated < cutoff and p.status == "published":
            outdated.append(
                {
                    "page_id": str(p.id),
                    "title": p.title,
                    "updated_at": updated.isoformat(),
                }
            )
        if p.status == "draft" or latest_sizes.get(p.id, 0) < 120:
            knowledge_gaps.append(
                {
                    "page_id": str(p.id),
                    "title": p.title,
                    "reason": "Unpublished draft"
                    if p.status == "draft"
                    else "Short stub page (<120 bytes)",
                }
            )

    # Duplicate title detection
    duplicates: list[dict[str, object]] = []
    for i in range(len(readable)):
        for j in range(i + 1, len(readable)):
            a, b = readable[i], readable[j]
            ratio = SequenceMatcher(None, a.title.lower(), b.title.lower()).ratio()
            if ratio >= 0.78:
                duplicates.append(
                    {
                        "page_a_id": str(a.id),
                        "page_a_title": a.title,
                        "page_b_id": str(b.id),
                        "page_b_title": b.title,
                        "similarity": round(ratio, 2),
                    }
                )

    # Frequently referenced / commented pages
    frequently_referenced: list[dict[str, object]] = []
    if readable:
        comment_counts = (
            await db.execute(
                select(Comment.page_id, func.count(Comment.id))
                .where(
                    Comment.page_id.in_([p.id for p in readable]),
                    Comment.deleted_at.is_(None),
                )
                .group_by(Comment.page_id)
                .order_by(func.count(Comment.id).desc())
                .limit(5)
            )
        ).all()
        by_id = {p.id: p for p in readable}
        for pid, cnt in comment_counts:
            if pid in by_id:
                frequently_referenced.append(
                    {"page_id": str(pid), "title": by_id[pid].title, "activity_count": int(cnt)}
                )

    return {
        "total_accessible_pages": len(readable),
        "outdated_pages": outdated[:10],
        "duplicate_candidates": duplicates[:10],
        "knowledge_gaps": knowledge_gaps[:10],
        "frequently_referenced": frequently_referenced,
    }
