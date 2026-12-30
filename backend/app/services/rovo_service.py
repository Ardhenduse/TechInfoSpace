"""Rovo AI service: backend tool adapter, SSE streaming persistence, and action confirmation."""

import difflib
import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from ai_engine.agents.coordinator import RovoOrchestrator
from ai_engine.agents.tools.context import ToolExecutionContext
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import correlation_id_ctx
from app.database.models.page import Page
from app.database.models.rag import RagVectorChunk
from app.database.models.rovo import RovoConversation, RovoMessage, RovoPendingAction
from app.database.models.space import Space
from app.database.models.user import User
from app.database.models.user_document import UserDocument
from app.schemas.page import PageCreateRequest, PageUpdateRequest
from app.schemas.rovo import (
    RovoChatRequest,
    RovoConversationDetailResponse,
    RovoConversationResponse,
    RovoMessageResponse,
)
from app.services import page_service, search_service, space_service
from app.services.acl_service import (
    require_page_admin,
    require_page_edit,
    require_page_read,
    require_workspace_role,
    resolve_page_access,
    resolve_workspace_role,
)
from app.services.audit_service import record_audit

_orchestrator_override: RovoOrchestrator | None = None


def set_rovo_orchestrator_override(orchestrator: RovoOrchestrator | None = None) -> None:
    """Allow test override for RovoOrchestrator."""
    global _orchestrator_override
    _orchestrator_override = orchestrator


def get_orchestrator() -> RovoOrchestrator:
    if _orchestrator_override is not None:
        return _orchestrator_override
    settings = get_settings()
    return RovoOrchestrator(
        llm_provider=settings.llm_provider,
        ollama_base_url=settings.ollama_base_url,
        llm_model=settings.ollama_llm_model,
        antigravity_cli_bin=settings.antigravity_cli_bin,
        antigravity_model=settings.antigravity_model,
        timeout_seconds=settings.antigravity_timeout_seconds,
    )


class BackendRovoAdapter:
    """Connects Google ADK tools to FastAPI services with independent ACL enforcement."""

    def __init__(
        self,
        *,
        db: AsyncSession,
        user: User,
        workspace_id: UUID,
        conversation_id: UUID,
    ) -> None:
        self.db = db
        self.user = user
        self.workspace_id = workspace_id
        self.conversation_id = conversation_id
        self._trace_callback: Callable[[str, str, str, int | None], None] | None = None

    def set_trace_callback(
        self, callback: Callable[[str, str, str, int | None], None] | None
    ) -> None:
        """Attach a callback receiving granular RAG retrieval step events."""
        self._trace_callback = callback

    async def assert_in_tenant(self, *, resource_type: str, resource_id: str) -> None:
        """Enforce that any ADK-referenced space, page, or user document belongs to this tenant."""
        rid = UUID(resource_id)
        if resource_type == "space":
            space = await self.db.get(Space, rid)
            if space is None or space.workspace_id != self.workspace_id:
                raise PermissionError(f"Space {resource_id} is outside tenant {self.workspace_id}.")
            return
        if resource_type == "page":
            page = await self.db.get(Page, rid)
            if page is not None:
                if page.workspace_id != self.workspace_id or page.deleted_at is not None:
                    raise PermissionError(
                        f"Page {resource_id} is outside tenant {self.workspace_id}."
                    )
                return
            doc = await self.db.scalar(
                select(UserDocument).where(
                    UserDocument.id == rid,
                    UserDocument.workspace_id == self.workspace_id,
                    UserDocument.user_id == self.user.id,
                )
            )
            if doc is None:
                raise PermissionError(
                    f"Resource {resource_id} is inaccessible in tenant {self.workspace_id}."
                )

    async def search_pages(
        self, *, query: str, space_id: str | None, limit: int, mode: str
    ) -> list[dict[str, Any]]:
        sid = UUID(space_id) if space_id else None
        if sid is not None:
            await self.assert_in_tenant(resource_type="space", resource_id=str(sid))
        res = await search_service.search_workspace(
            self.db,
            user=self.user,
            query=query,
            workspace_id=self.workspace_id,
            space_id=sid,
            mode=mode,
            limit=limit,
            on_step=self._trace_callback,
        )
        return [
            {
                "page_id": str(h.page_id),
                "space_id": str(h.space_id),
                "page_title": h.page_title,
                "section_title": h.section_title,
                "heading_path": h.heading_path,
                "page_version": h.page_version,
                "snippet": h.snippet,
                "score": h.score,
                "document_type": h.document_type,
                "url": (
                    f"/documents?doc={h.page_id}"
                    if h.document_type == "user_document"
                    else f"/pages/{h.page_id}"
                ),
            }
            for h in res.hits
        ]

    async def get_page(self, *, page_id: str) -> dict[str, Any]:
        pid = UUID(page_id)
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        try:
            page = await page_service.get_page(self.db, user=self.user, page_id=pid)
            return {
                "page_id": str(page.id),
                "space_id": str(page.space_id),
                "title": page.title,
                "version": page.version,
                "status": page.status,
                "content_md": page.content_md,
                "labels": page.labels,
            }
        except AppError as exc:
            if exc.status_code != 404:
                raise
            doc = await self.db.scalar(
                select(UserDocument).where(
                    UserDocument.id == pid,
                    UserDocument.workspace_id == self.workspace_id,
                    UserDocument.user_id == self.user.id,
                )
            )
            if doc is None:
                raise
            chunk_rows = list(
                (
                    await self.db.scalars(
                        select(RagVectorChunk.chunk_text).where(
                            RagVectorChunk.page_id == str(doc.id),
                            RagVectorChunk.document_type == "user_document",
                        )
                    )
                ).all()
            )
            return {
                "page_id": str(doc.id),
                "space_id": str(doc.user_id),
                "title": doc.filename,
                "version": 1,
                "status": doc.status,
                "content_md": "\n\n".join(chunk_rows),
                "labels": ["private_document"],
            }

    async def get_page_metadata(self, *, page_id: str) -> dict[str, Any]:
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        page, _ = await require_page_read(self.db, user=self.user, page_id=UUID(page_id))
        return {
            "page_id": str(page.id),
            "space_id": str(page.space_id),
            "title": page.title,
            "status": page.status,
            "version": page.version,
            "owner_id": str(page.owner_id),
            "updated_at": page.updated_at.isoformat(),
        }

    async def get_page_history(self, *, page_id: str, limit: int) -> list[dict[str, Any]]:
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        rows = await page_service.list_page_history(
            self.db, user=self.user, page_id=UUID(page_id)
        )
        return [
            {
                "version_number": v.version_number,
                "title": v.title,
                "change_summary": v.change_summary,
                "created_at": v.created_at.isoformat(),
            }
            for v in rows[:limit]
        ]

    async def list_spaces(self) -> list[dict[str, Any]]:
        spaces = await space_service.list_spaces(
            self.db, user=self.user, workspace_id=self.workspace_id
        )
        return [
            {"id": str(s.id), "key": s.key, "name": s.name, "is_private": s.is_private}
            for s in spaces
        ]

    async def list_workspace_pages(
        self, *, space_id: str | None, parent_id: str | None
    ) -> list[dict[str, Any]]:
        stmt = select(Page).where(
            Page.workspace_id == self.workspace_id,
            Page.deleted_at.is_(None),
        )
        if space_id:
            stmt = stmt.where(Page.space_id == UUID(space_id))
        if parent_id:
            stmt = stmt.where(Page.parent_id == UUID(parent_id))
        rows = list((await self.db.scalars(stmt.limit(100))).all())
        visible: list[dict[str, Any]] = []
        for p in rows:
            if (await resolve_page_access(self.db, user=self.user, page=p)).can_read:
                visible.append(
                    {
                        "page_id": str(p.id),
                        "space_id": str(p.space_id),
                        "title": p.title,
                        "status": p.status,
                        "version": p.version,
                    }
                )
        return visible

    async def get_user_permissions(self, *, page_id: str | None) -> dict[str, Any]:
        ws_role = await resolve_workspace_role(
            self.db, user=self.user, workspace_id=self.workspace_id
        )
        if page_id is None:
            return {"workspace_role": ws_role, "system_role": self.user.system_role}
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        page, access = await require_page_read(self.db, user=self.user, page_id=UUID(page_id))
        return {
            "workspace_role": ws_role,
            "page_id": str(page.id),
            "can_read": access.can_read,
            "can_edit": access.can_edit,
            "can_admin": access.can_admin,
        }

    async def search_related_pages(self, *, page_id: str, top_k: int) -> list[dict[str, Any]]:
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        seed = await page_service.get_page(self.db, user=self.user, page_id=UUID(page_id))
        hits = await self.search_pages(
            query=f"{seed.title} {seed.content_md[:300]}",
            space_id=None,
            limit=top_k + 1,
            mode="hybrid",
        )
        return [h for h in hits if h["page_id"] != page_id][:top_k]

    async def create_page_draft(
        self, *, space_id: str, title: str, content_md: str, parent_id: str | None
    ) -> dict[str, Any]:
        await self.assert_in_tenant(resource_type="space", resource_id=space_id)
        if parent_id:
            await self.assert_in_tenant(resource_type="page", resource_id=parent_id)
        created = await page_service.create_page(
            self.db,
            user=self.user,
            payload=PageCreateRequest(
                space_id=UUID(space_id),
                parent_id=UUID(parent_id) if parent_id else None,
                title=title,
                content_md=content_md,
                status="draft",
                change_summary="Draft generated by Rovo AI",
            ),
        )
        return {
            "page_id": str(created.id),
            "space_id": str(created.space_id),
            "title": created.title,
            "status": created.status,
            "version": created.version,
        }

    async def stage_page_update(
        self,
        *,
        page_id: str,
        title: str | None,
        content_md: str | None,
        expected_version: int,
    ) -> dict[str, Any]:
        pid = UUID(page_id)
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        await require_page_edit(self.db, user=self.user, page_id=pid)
        current = await page_service.get_page(self.db, user=self.user, page_id=pid)
        new_content = content_md if content_md is not None else current.content_md
        diff = "".join(
            difflib.unified_diff(
                current.content_md.splitlines(keepends=True),
                new_content.splitlines(keepends=True),
                fromfile=f"v{current.version}.md",
                tofile=f"proposed_v{current.version + 1}.md",
            )
        )
        action = RovoPendingAction(
            workspace_id=self.workspace_id,
            user_id=self.user.id,
            conversation_id=self.conversation_id,
            action_type="update_page",
            target_page_id=pid,
            payload={
                "expected_version": expected_version,
                "title": title,
                "content_md": content_md,
            },
            diff_preview=diff or "(title/metadata update)",
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )
        self.db.add(action)
        await self.db.commit()
        await self.db.refresh(action)
        return {
            "confirmation_id": str(action.id),
            "action": "update_page",
            "page_id": str(pid),
            "title": title or current.title,
            "diff": action.diff_preview,
        }

    async def stage_page_delete(self, *, page_id: str) -> dict[str, Any]:
        pid = UUID(page_id)
        await self.assert_in_tenant(resource_type="page", resource_id=page_id)
        page, _ = await require_page_admin(self.db, user=self.user, page_id=pid)
        action = RovoPendingAction(
            workspace_id=self.workspace_id,
            user_id=self.user.id,
            conversation_id=self.conversation_id,
            action_type="delete_page",
            target_page_id=pid,
            payload={"page_title": page.title},
            diff_preview=f"Delete page '{page.title}' (v{page.version})",
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
        )
        self.db.add(action)
        await self.db.commit()
        await self.db.refresh(action)
        return {
            "confirmation_id": str(action.id),
            "action": "delete_page",
            "page_id": str(pid),
            "title": page.title,
            "diff": action.diff_preview,
        }


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def prepare_rovo_chat_session(
    db: AsyncSession,
    *,
    user: User,
    payload: RovoChatRequest,
) -> RovoConversation:
    """Validate workspace/context/conversation tenant boundaries and persist user message."""
    await require_workspace_role(db, user=user, workspace_id=payload.workspace_id)
    if payload.context_page_id is not None:
        ctx_page, _ = await require_page_read(db, user=user, page_id=payload.context_page_id)
        if ctx_page.workspace_id != payload.workspace_id:
            raise AppError(
                status_code=404,
                code="PAGE_NOT_FOUND",
                message="Context page not found in target workspace.",
            )

    if payload.conversation_id is not None:
        conv = await db.get(RovoConversation, payload.conversation_id)
        if conv is None or conv.user_id != user.id or conv.workspace_id != payload.workspace_id:
            raise AppError(
                status_code=404,
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found.",
            )
    else:
        title = payload.message.strip().splitlines()[0][:80] or "New conversation"
        conv = RovoConversation(
            workspace_id=payload.workspace_id,
            user_id=user.id,
            title=title,
            context_page_id=payload.context_page_id,
        )
        db.add(conv)
        await db.flush()

    user_msg = RovoMessage(
        conversation_id=conv.id,
        role="user",
        content=payload.message.strip(),
        status="completed",
    )
    db.add(user_msg)
    await db.commit()
    await db.refresh(conv)
    return conv


async def stream_rovo_chat(
    db: AsyncSession,
    *,
    user: User,
    payload: RovoChatRequest,
    request: Request,
    conv: RovoConversation | None = None,
) -> AsyncIterator[str]:
    """Run RovoOrchestrator SSE stream for a validated conversation and persist result."""
    if conv is None:
        conv = await prepare_rovo_chat_session(db, user=user, payload=payload)

    adapter = BackendRovoAdapter(
        db=db, user=user, workspace_id=payload.workspace_id, conversation_id=conv.id
    )
    ctx = ToolExecutionContext(
        user_id=user.id,
        workspace_id=payload.workspace_id,
        conversation_id=conv.id,
        correlation_id=correlation_id_ctx.get("-"),
        backend=adapter,
        access_token=getattr(request.state, "access_token", None),
        token_claims=dict(getattr(request.state, "token_claims", {}) or {}),
    )
    adapter.set_trace_callback(
        lambda step, status, detail, duration_ms=None: ctx.record_tool_call(
            step, status, detail, stage="rag", duration_ms=duration_ms
        )
    )
    orchestrator = get_orchestrator()
    settings = get_settings()

    accumulated_content = ""
    final_citations: list[dict[str, Any]] = []
    final_trace: list[dict[str, Any]] = []
    aborted = False

    async for ev in orchestrator.stream_chat(
        ctx=ctx,
        user_message=payload.message.strip(),
        context_page_id=str(payload.context_page_id) if payload.context_page_id else None,
    ):
        if await request.is_disconnected():
            aborted = True
            break
        if ev.event == "token":
            accumulated_content += str(ev.data.get("delta", ""))
            yield _format_sse("token", ev.data)
        elif ev.event == "done":
            final_citations = ev.data.get("citations", [])
            final_trace = ev.data.get("tool_trace", [])
            final_content = str(ev.data.get("content") or accumulated_content)
            assistant_msg = RovoMessage(
                conversation_id=conv.id,
                role="assistant",
                content=final_content,
                citations=final_citations,
                agent_trace=final_trace,
                model_name=settings.active_llm_model,
                status="completed",
            )
            conv.updated_at = datetime.now(UTC)
            db.add(assistant_msg)
            await db.commit()
            await db.refresh(assistant_msg)
            yield _format_sse(
                "done",
                {
                    "conversation_id": str(conv.id),
                    "conversation_title": conv.title,
                    "message_id": str(assistant_msg.id),
                    "citations": final_citations,
                    "aborted": False,
                },
            )
        else:
            yield _format_sse(ev.event, ev.data)

    if aborted and accumulated_content:
        db.add(
            RovoMessage(
                conversation_id=conv.id,
                role="assistant",
                content=accumulated_content,
                citations=final_citations,
                agent_trace=ctx.tool_trace,
                model_name=settings.active_llm_model,
                status="aborted",
            )
        )
        await db.commit()


async def confirm_pending_action(
    db: AsyncSession,
    *,
    user: User,
    confirmation_id: UUID,
    approved: bool,
    ip_address: str | None = None,
) -> dict[str, Any]:
    """Execute or reject a staged Rovo write/delete action after verifying ownership & ACLs."""
    action = await db.get(RovoPendingAction, confirmation_id)
    if action is None or action.user_id != user.id:
        raise AppError(
            status_code=404, code="ACTION_NOT_FOUND", message="Pending confirmation not found."
        )
    if action.status != "pending":
        raise AppError(
            status_code=409,
            code="ACTION_ALREADY_PROCESSED",
            message=f"Action already {action.status}.",
        )
    now = datetime.now(UTC)
    exp = action.expires_at if action.expires_at.tzinfo else action.expires_at.replace(tzinfo=UTC)
    if exp <= now:
        action.status = "expired"
        await db.commit()
        raise AppError(
            status_code=410, code="ACTION_EXPIRED", message="Confirmation token expired."
        )

    if not approved:
        action.status = "rejected"
        await db.commit()
        return {"confirmation_id": str(action.id), "status": "rejected"}

    if action.action_type == "update_page" and action.target_page_id:
        target_page = await db.get(Page, action.target_page_id)
        if target_page is None or target_page.workspace_id != action.workspace_id:
            raise AppError(
                status_code=404,
                code="PAGE_NOT_FOUND",
                message="Target page not found in workspace.",
            )
        updated = await page_service.update_page(
            db,
            user=user,
            page_id=action.target_page_id,
            payload=PageUpdateRequest(
                expected_version=int(action.payload["expected_version"]),
                title=action.payload.get("title"),
                content_md=action.payload.get("content_md"),
                change_summary="Updated via Rovo AI (confirmed)",
            ),
            ip_address=ip_address,
        )
        action.status = "approved"
        await record_audit(
            db,
            workspace_id=action.workspace_id,
            actor_id=user.id,
            action="rovo.action.update_page",
            resource_type="page",
            resource_id=action.target_page_id,
            ip_address=ip_address,
        )
        await db.commit()
        return {
            "confirmation_id": str(action.id),
            "status": "approved",
            "page_id": str(updated.id),
            "version": updated.version,
        }

    if action.action_type == "delete_page" and action.target_page_id:
        target_page = await db.get(Page, action.target_page_id)
        if target_page is None or target_page.workspace_id != action.workspace_id:
            raise AppError(
                status_code=404,
                code="PAGE_NOT_FOUND",
                message="Target page not found in workspace.",
            )
        await page_service.delete_page(
            db, user=user, page_id=action.target_page_id, ip_address=ip_address
        )
        action.status = "approved"
        await record_audit(
            db,
            workspace_id=action.workspace_id,
            actor_id=user.id,
            action="rovo.action.delete_page",
            resource_type="page",
            resource_id=action.target_page_id,
            ip_address=ip_address,
        )
        await db.commit()
        return {
            "confirmation_id": str(action.id),
            "status": "approved",
            "page_id": str(action.target_page_id),
        }

    raise AppError(status_code=400, code="UNSUPPORTED_ACTION", message="Unknown action type.")


async def list_conversations(
    db: AsyncSession, *, user: User, workspace_id: UUID | None = None
) -> list[RovoConversationResponse]:
    stmt = select(RovoConversation).where(RovoConversation.user_id == user.id)
    if workspace_id is not None:
        stmt = stmt.where(RovoConversation.workspace_id == workspace_id)
    rows = list((await db.scalars(stmt.order_by(RovoConversation.updated_at.desc()))).all())
    return [RovoConversationResponse.model_validate(c) for c in rows]


async def get_conversation_detail(
    db: AsyncSession, *, user: User, conversation_id: UUID
) -> RovoConversationDetailResponse:
    conv = await db.get(RovoConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise AppError(
            status_code=404, code="CONVERSATION_NOT_FOUND", message="Conversation not found."
        )
    msgs = list(
        (
            await db.scalars(
                select(RovoMessage)
                .where(RovoMessage.conversation_id == conv.id)
                .order_by(RovoMessage.created_at.asc())
            )
        ).all()
    )
    return RovoConversationDetailResponse(
        id=conv.id,
        workspace_id=conv.workspace_id,
        user_id=conv.user_id,
        title=conv.title,
        context_page_id=conv.context_page_id,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[RovoMessageResponse.model_validate(m) for m in msgs],
    )


async def rename_conversation(
    db: AsyncSession, *, user: User, conversation_id: UUID, title: str
) -> RovoConversationResponse:
    conv = await db.get(RovoConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise AppError(
            status_code=404, code="CONVERSATION_NOT_FOUND", message="Conversation not found."
        )
    conv.title = title.strip()
    await db.commit()
    await db.refresh(conv)
    return RovoConversationResponse.model_validate(conv)


async def delete_conversation(
    db: AsyncSession, *, user: User, conversation_id: UUID
) -> None:
    conv = await db.get(RovoConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise AppError(
            status_code=404, code="CONVERSATION_NOT_FOUND", message="Conversation not found."
        )
    await db.delete(conv)
    await db.commit()
