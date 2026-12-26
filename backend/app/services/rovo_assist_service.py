"""Advanced Rovo AI authoring, summarization, inline editing, and multi-step workflow service."""

from uuid import UUID

from ai_engine.agents.workflows import (
    LlmCallFn,
    TextGenerator,
    build_text_generator,
    run_generate_draft_workflow,
    run_inline_edit_workflow,
    run_summarize_workflow,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.database.models.page import Page
from app.database.models.user import User
from app.schemas.page import PageCreateRequest
from app.schemas.rovo import (
    RovoAuthoringResponse,
    RovoEditAssistRequest,
    RovoGenerateDraftRequest,
    RovoSummarizeRequest,
    RovoWorkflowRequest,
)
from app.services import page_service, search_service
from app.services.acl_service import (
    require_page_edit,
    require_space_role,
    require_workspace_role,
    resolve_page_access,
    verify_space_in_workspace,
)

_llm_override: LlmCallFn | None = None


def set_authoring_llm_override(fn: LlmCallFn | None = None) -> None:
    """Allow deterministic test injection for Phase 6 authoring workflows."""
    global _llm_override
    _llm_override = fn


def _get_generator() -> TextGenerator:
    settings = get_settings()
    return build_text_generator(
        llm_provider=settings.llm_provider,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_llm_model,
        antigravity_cli_bin=settings.antigravity_cli_bin,
        antigravity_model=settings.antigravity_model,
        timeout_seconds=settings.antigravity_timeout_seconds,
        custom_fn=_llm_override,
    )


async def summarize_knowledge(
    db: AsyncSession, *, user: User, payload: RovoSummarizeRequest
) -> RovoAuthoringResponse:
    """Summarize specific readable pages or an entire space."""
    await require_workspace_role(db, user=user, workspace_id=payload.workspace_id)
    docs: list[dict[str, object]] = []

    if payload.page_ids:
        for pid in payload.page_ids[:15]:
            page = await page_service.get_page(db, user=user, page_id=pid)
            if page.workspace_id != payload.workspace_id:
                raise AppError(
                    status_code=404,
                    code="PAGE_NOT_FOUND",
                    message="Page not found in target workspace.",
                )
            docs.append(
                {
                    "page_id": str(page.id),
                    "space_id": str(page.space_id),
                    "title": page.title,
                    "version": page.version,
                    "content_md": page.content_md,
                }
            )
    elif payload.space_id is not None:
        await verify_space_in_workspace(
            db, space_id=payload.space_id, workspace_id=payload.workspace_id
        )
        await require_space_role(db, user=user, space_id=payload.space_id)
        rows = list(
            (
                await db.scalars(
                    select(Page)
                    .where(
                        Page.space_id == payload.space_id,
                        Page.deleted_at.is_(None),
                        Page.status == "published",
                    )
                    .order_by(Page.updated_at.desc())
                    .limit(12)
                )
            ).all()
        )
        for p in rows:
            if (await resolve_page_access(db, user=user, page=p)).can_read:
                detail = await page_service.get_page(db, user=user, page_id=p.id)
                docs.append(
                    {
                        "page_id": str(detail.id),
                        "space_id": str(detail.space_id),
                        "title": detail.title,
                        "version": detail.version,
                        "content_md": detail.content_md,
                    }
                )
    else:
        raise AppError(
            status_code=400,
            code="MISSING_SUMMARIZE_TARGET",
            message="Provide page_ids or space_id to summarize.",
        )

    res = await run_summarize_workflow(
        generator=_get_generator(), documents=docs, focus=payload.focus
    )
    return RovoAuthoringResponse(
        content_md=res.content_md,
        citations=res.citations,
        steps_executed=list(res.steps_executed),
    )


async def generate_draft(
    db: AsyncSession, *, user: User, payload: RovoGenerateDraftRequest
) -> RovoAuthoringResponse:
    """Generate a Markdown draft grounded in accessible RAG context and optionally persist draft."""
    await require_workspace_role(db, user=user, workspace_id=payload.workspace_id)
    if payload.space_id is not None:
        await verify_space_in_workspace(
            db, space_id=payload.space_id, workspace_id=payload.workspace_id
        )
    search_res = await search_service.search_workspace(
        db,
        user=user,
        query=f"{payload.title} {payload.instructions}",
        workspace_id=payload.workspace_id,
        space_id=payload.space_id,
        mode="hybrid",
        limit=6,
    )
    context_docs = [h.model_dump() for h in search_res.hits]

    res = await run_generate_draft_workflow(
        generator=_get_generator(),
        doc_type=payload.doc_type,
        title=payload.title,
        instructions=payload.instructions,
        context_docs=context_docs,
    )

    created_page_id: UUID | None = None
    if payload.save_as_draft and payload.space_id is not None:
        created = await page_service.create_page(
            db,
            user=user,
            payload=PageCreateRequest(
                space_id=payload.space_id,
                parent_id=payload.parent_id,
                title=payload.title,
                content_md=res.content_md,
                status="draft",
                change_summary=f"AI {payload.doc_type} draft generated by Rovo",
            ),
        )
        created_page_id = created.id

    return RovoAuthoringResponse(
        content_md=res.content_md,
        citations=res.citations,
        steps_executed=list(res.steps_executed),
        created_page_id=created_page_id,
    )


async def edit_assist(
    db: AsyncSession, *, user: User, payload: RovoEditAssistRequest
) -> RovoAuthoringResponse:
    """Generate an inline Markdown edit proposal and diff preview without saving."""
    await require_page_edit(db, user=user, page_id=payload.page_id)
    page = await page_service.get_page(db, user=user, page_id=payload.page_id)
    source_md = payload.content_md if payload.content_md is not None else page.content_md

    res = await run_inline_edit_workflow(
        generator=_get_generator(),
        operation=payload.operation,
        original_md=source_md,
        custom_instruction=payload.custom_instruction,
    )
    return RovoAuthoringResponse(
        content_md=res.content_md,
        diff_preview=res.diff_preview,
        steps_executed=list(res.steps_executed),
    )


async def run_multistep_workflow(
    db: AsyncSession, *, user: User, payload: RovoWorkflowRequest
) -> RovoAuthoringResponse:
    """Execute multi-step research + synthesis + optional draft creation workflow."""
    await require_workspace_role(db, user=user, workspace_id=payload.workspace_id)
    if payload.space_id is not None:
        await verify_space_in_workspace(
            db, space_id=payload.space_id, workspace_id=payload.workspace_id
        )
    steps = ["1. Search workspace documentation"]

    search_res = await search_service.search_workspace(
        db,
        user=user,
        query=payload.goal,
        workspace_id=payload.workspace_id,
        space_id=payload.space_id,
        mode="hybrid",
        limit=8,
    )
    steps.append(f"2. Retrieved {len(search_res.hits)} authorized chunks")

    # Fetch full bodies of top distinct pages
    seen_pids: list[UUID] = []
    for h in search_res.hits:
        if h.page_id not in seen_pids:
            seen_pids.append(h.page_id)
        if len(seen_pids) >= 4:
            break

    docs: list[dict[str, object]] = []
    for pid in seen_pids:
        page = await page_service.get_page(db, user=user, page_id=pid)
        docs.append(
            {
                "page_id": str(page.id),
                "space_id": str(page.space_id),
                "title": page.title,
                "version": page.version,
                "content_md": page.content_md,
            }
        )
    steps.append(f"3. Loaded {len(docs)} full reference documents")

    draft_res = await run_generate_draft_workflow(
        generator=_get_generator(),
        doc_type="architecture_doc",
        title=payload.goal[:120],
        instructions=payload.goal,
        context_docs=docs,
    )
    steps.append("4. Synthesized cited Markdown report")

    created_page_id: UUID | None = None
    if payload.save_as_draft and payload.space_id is not None:
        created = await page_service.create_page(
            db,
            user=user,
            payload=PageCreateRequest(
                space_id=payload.space_id,
                title=payload.goal[:120],
                content_md=draft_res.content_md,
                status="draft",
                change_summary="Synthesized via Rovo multi-step workflow",
            ),
        )
        created_page_id = created.id
        steps.append("5. Saved synthesized document as draft")

    return RovoAuthoringResponse(
        content_md=draft_res.content_md,
        citations=draft_res.citations,
        steps_executed=steps,
        created_page_id=created_page_id,
    )
