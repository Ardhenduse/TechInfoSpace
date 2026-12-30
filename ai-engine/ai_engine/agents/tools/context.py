"""Authorized tool execution context, citation tracking, and backend protocol."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from ai_engine.rag.retrieval.context_builder import CitationRecord


class RovoBackendAdapter(Protocol):
    """Server-side authorized adapter executing KMS and RAG operations for a verified user."""

    async def search_pages(
        self, *, query: str, space_id: str | None, limit: int, mode: str
    ) -> list[dict[str, Any]]: ...

    async def get_page(self, *, page_id: str) -> dict[str, Any]: ...

    async def get_page_metadata(self, *, page_id: str) -> dict[str, Any]: ...

    async def get_page_history(self, *, page_id: str, limit: int) -> list[dict[str, Any]]: ...

    async def list_spaces(self) -> list[dict[str, Any]]: ...

    async def list_workspace_pages(
        self, *, space_id: str | None, parent_id: str | None
    ) -> list[dict[str, Any]]: ...

    async def get_user_permissions(self, *, page_id: str | None) -> dict[str, Any]: ...

    async def search_related_pages(self, *, page_id: str, top_k: int) -> list[dict[str, Any]]: ...

    async def create_page_draft(
        self, *, space_id: str, title: str, content_md: str, parent_id: str | None
    ) -> dict[str, Any]: ...

    async def stage_page_update(
        self,
        *,
        page_id: str,
        title: str | None,
        content_md: str | None,
        expected_version: int,
    ) -> dict[str, Any]: ...

    async def stage_page_delete(self, *, page_id: str) -> dict[str, Any]: ...


@dataclass
class ToolExecutionContext:
    """Per-request server-verified context injected into every ADK tool."""

    user_id: UUID
    workspace_id: UUID
    conversation_id: UUID
    correlation_id: str
    backend: RovoBackendAdapter
    access_token: str | None = None
    token_claims: dict[str, Any] = field(default_factory=dict)
    citations: dict[str, CitationRecord] = field(default_factory=dict)
    pending_actions: list[dict[str, Any]] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    started_at: float = field(default_factory=time.perf_counter, repr=False)
    trace_listener: Callable[[dict[str, Any]], None] | None = field(default=None, repr=False)

    def verify_token_identity(self) -> None:
        """Validate that attached JWT claims (when present) match ctx.user_id."""
        if not self.token_claims:
            return
        sub = str(self.token_claims.get("sub", ""))
        if sub != str(self.user_id):
            raise PermissionError("Access token subject does not match execution context user.")

    def record_citation(self, item: dict[str, Any]) -> None:
        pid = str(item.get("page_id", ""))
        if not pid:
            return
        doc_type = str(item.get("document_type") or "page")
        default_url = f"/documents?doc={pid}" if doc_type == "user_document" else f"/pages/{pid}"
        self.citations[pid] = CitationRecord(
            page_id=pid,
            space_id=str(item.get("space_id", "")),
            page_title=str(item.get("page_title") or item.get("title") or "Untitled"),
            section_title=str(item.get("section_title") or item.get("page_title") or ""),
            heading_path=str(item.get("heading_path") or item.get("page_title") or ""),
            page_version=int(item.get("page_version") or item.get("version") or 1),
            url=str(item.get("url") or default_url),
            score=float(item.get("score") or 1.0),
        )

    def record_tool_call(
        self,
        tool_name: str,
        status: str,
        detail: str = "",
        *,
        stage: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "tool": tool_name,
            "status": status,
            "detail": detail,
            "elapsed_ms": int((time.perf_counter() - self.started_at) * 1000),
        }
        if stage is not None:
            entry["stage"] = stage
        if duration_ms is not None:
            entry["duration_ms"] = duration_ms
        self.tool_trace.append(entry)
        if self.trace_listener is not None:
            self.trace_listener(entry)


def build_adk_tenant_tool_guard(ctx: ToolExecutionContext):
    """Build an ADK before_tool_callback enforcing strict multi-tenant and token isolation."""

    async def _guard_tool_execution(
        tool: Any,
        args: dict[str, Any],
        tool_context: Any,
    ) -> dict[str, Any] | None:
        tool_name = getattr(tool, "name", "unknown_tool")
        try:
            ctx.verify_token_identity()
            state = getattr(tool_context, "state", {}) or {}
            if state.get("tenant_id") != str(ctx.workspace_id):
                raise PermissionError("ADK session tenant_id does not match workspace.")
            if state.get("user_id") != str(ctx.user_id):
                raise PermissionError("ADK session user_id does not match authenticated user.")

            checker = getattr(ctx.backend, "assert_in_tenant", None)
            if callable(checker) and isinstance(args, dict):
                if args.get("space_id"):
                    await checker(resource_type="space", resource_id=str(args["space_id"]))
                if args.get("parent_id"):
                    await checker(resource_type="page", resource_id=str(args["parent_id"]))
                for key in ("page_id", "page_id_a", "page_id_b"):
                    if args.get(key):
                        await checker(resource_type="page", resource_id=str(args[key]))
        except Exception as exc:
            ctx.record_tool_call(tool_name, "blocked", str(exc))
            return {"error": f"MULTI_TENANT_SECURITY_VIOLATION: {exc}"}
        return None

    return _guard_tool_execution


def validate_citations(
    response_text: str, tracked: dict[str, CitationRecord]
) -> list[dict[str, Any]]:
    """Return only verified citations touched by authorized tools (ordered by appearance)."""
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pid, cite in tracked.items():
        if pid in response_text and pid not in seen:
            seen.add(pid)
            ordered.append(
                {
                    "page_id": cite.page_id,
                    "space_id": cite.space_id,
                    "page_title": cite.page_title,
                    "section_title": cite.section_title,
                    "heading_path": cite.heading_path,
                    "page_version": cite.page_version,
                    "url": cite.url,
                    "score": cite.score,
                }
            )
    # Include remaining retrieved authorized sources if model summarized without inline UUIDs
    if not ordered:
        for cite in list(tracked.values())[:5]:
            ordered.append(
                {
                    "page_id": cite.page_id,
                    "space_id": cite.space_id,
                    "page_title": cite.page_title,
                    "section_title": cite.section_title,
                    "heading_path": cite.heading_path,
                    "page_version": cite.page_version,
                    "url": cite.url,
                    "score": cite.score,
                }
            )
    return ordered
