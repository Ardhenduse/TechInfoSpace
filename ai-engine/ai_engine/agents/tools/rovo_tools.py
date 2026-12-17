"""Authorized Google ADK tool factories bound to a user's ToolExecutionContext."""

from collections.abc import Callable
from typing import Any

from ai_engine.agents.tools.context import ToolExecutionContext


def build_rovo_tools(ctx: ToolExecutionContext) -> dict[str, Callable[..., Any]]:
    """Create all 15 authorized ADK tool functions bound to the verified request context."""

    async def search_pages(
        query: str, space_id: str | None = None, limit: int = 8
    ) -> dict[str, Any]:
        """Keyword search across pages the authenticated user is allowed to read."""
        ctx.record_tool_call("search_pages", "running", query)
        try:
            hits = await ctx.backend.search_pages(
                query=query, space_id=space_id, limit=limit, mode="keyword"
            )
            for h in hits:
                ctx.record_citation(h)
            ctx.record_tool_call("search_pages", "completed", f"{len(hits)} hits")
            return {"hits": hits}
        except Exception as exc:
            ctx.record_tool_call("search_pages", "error", str(exc))
            return {"error": str(exc), "hits": []}

    async def semantic_search(
        query: str, space_id: str | None = None, top_k: int = 8
    ) -> dict[str, Any]:
        """Dense vector semantic search filtered by user ACLs."""
        ctx.record_tool_call("semantic_search", "running", query)
        try:
            hits = await ctx.backend.search_pages(
                query=query, space_id=space_id, limit=top_k, mode="semantic"
            )
            for h in hits:
                ctx.record_citation(h)
            ctx.record_tool_call("semantic_search", "completed", f"{len(hits)} hits")
            return {"hits": hits}
        except Exception as exc:
            ctx.record_tool_call("semantic_search", "error", str(exc))
            return {"error": str(exc), "hits": []}

    async def hybrid_search(
        query: str, space_id: str | None = None, top_k: int = 8
    ) -> dict[str, Any]:
        """Hybrid vector + BM25 + cross-encoder reranked search filtered by user ACLs."""
        ctx.record_tool_call("hybrid_search", "running", query)
        try:
            hits = await ctx.backend.search_pages(
                query=query, space_id=space_id, limit=top_k, mode="hybrid"
            )
            for h in hits:
                ctx.record_citation(h)
            ctx.record_tool_call("hybrid_search", "completed", f"{len(hits)} hits")
            return {"hits": hits}
        except Exception as exc:
            ctx.record_tool_call("hybrid_search", "error", str(exc))
            return {"error": str(exc), "hits": []}

    async def get_page(page_id: str) -> dict[str, Any]:
        """Retrieve full Markdown content and metadata of an authorized page."""
        ctx.record_tool_call("get_page", "running", page_id)
        try:
            page = await ctx.backend.get_page(page_id=page_id)
            ctx.record_citation(page)
            ctx.record_tool_call("get_page", "completed", page.get("title", page_id))
            return page
        except Exception as exc:
            ctx.record_tool_call("get_page", "error", str(exc))
            return {"error": str(exc)}

    async def get_page_metadata(page_id: str) -> dict[str, Any]:
        """Retrieve metadata (title, version, status, owner, labels) for a readable page."""
        ctx.record_tool_call("get_page_metadata", "running", page_id)
        try:
            meta = await ctx.backend.get_page_metadata(page_id=page_id)
            ctx.record_citation(meta)
            ctx.record_tool_call("get_page_metadata", "completed", page_id)
            return meta
        except Exception as exc:
            ctx.record_tool_call("get_page_metadata", "error", str(exc))
            return {"error": str(exc)}

    async def get_page_history(page_id: str, limit: int = 10) -> dict[str, Any]:
        """List immutable version history records for a readable page."""
        ctx.record_tool_call("get_page_history", "running", page_id)
        try:
            history = await ctx.backend.get_page_history(page_id=page_id, limit=limit)
            ctx.record_tool_call("get_page_history", "completed", f"{len(history)} versions")
            return {"page_id": page_id, "versions": history}
        except Exception as exc:
            ctx.record_tool_call("get_page_history", "error", str(exc))
            return {"error": str(exc)}

    async def list_spaces() -> dict[str, Any]:
        """List all spaces in the current workspace accessible to the user."""
        ctx.record_tool_call("list_spaces", "running")
        try:
            spaces = await ctx.backend.list_spaces()
            ctx.record_tool_call("list_spaces", "completed", f"{len(spaces)} spaces")
            return {"spaces": spaces}
        except Exception as exc:
            ctx.record_tool_call("list_spaces", "error", str(exc))
            return {"error": str(exc)}

    async def list_workspace_pages(
        space_id: str | None = None, parent_id: str | None = None
    ) -> dict[str, Any]:
        """List readable pages in the workspace or a specific space/parent."""
        ctx.record_tool_call("list_workspace_pages", "running", space_id or "all")
        try:
            pages = await ctx.backend.list_workspace_pages(
                space_id=space_id, parent_id=parent_id
            )
            ctx.record_tool_call("list_workspace_pages", "completed", f"{len(pages)} pages")
            return {"pages": pages}
        except Exception as exc:
            ctx.record_tool_call("list_workspace_pages", "error", str(exc))
            return {"error": str(exc)}

    async def get_user_permissions(page_id: str | None = None) -> dict[str, Any]:
        """Check current user's effective workspace, space, or page permissions."""
        ctx.record_tool_call("get_user_permissions", "running", page_id or "workspace")
        try:
            perms = await ctx.backend.get_user_permissions(page_id=page_id)
            ctx.record_tool_call("get_user_permissions", "completed")
            return perms
        except Exception as exc:
            ctx.record_tool_call("get_user_permissions", "error", str(exc))
            return {"error": str(exc)}

    async def summarize_page(page_id: str) -> dict[str, Any]:
        """Load an authorized page's full content and metadata for summarization."""
        ctx.record_tool_call("summarize_page", "running", page_id)
        try:
            page = await ctx.backend.get_page(page_id=page_id)
            ctx.record_citation(page)
            ctx.record_tool_call("summarize_page", "completed", page.get("title", page_id))
            return page
        except Exception as exc:
            ctx.record_tool_call("summarize_page", "error", str(exc))
            return {"error": str(exc)}

    async def compare_pages(page_id_a: str, page_id_b: str) -> dict[str, Any]:
        """Fetch two authorized pages side-by-side to compare content or detect conflicts."""
        ctx.record_tool_call("compare_pages", "running", f"{page_id_a} vs {page_id_b}")
        try:
            page_a = await ctx.backend.get_page(page_id=page_id_a)
            page_b = await ctx.backend.get_page(page_id=page_id_b)
            ctx.record_citation(page_a)
            ctx.record_citation(page_b)
            ctx.record_tool_call("compare_pages", "completed")
            return {"page_a": page_a, "page_b": page_b}
        except Exception as exc:
            ctx.record_tool_call("compare_pages", "error", str(exc))
            return {"error": str(exc)}

    async def search_related_pages(page_id: str, top_k: int = 5) -> dict[str, Any]:
        """Find related accessible pages using vector similarity."""
        ctx.record_tool_call("search_related_pages", "running", page_id)
        try:
            related = await ctx.backend.search_related_pages(page_id=page_id, top_k=top_k)
            for r in related:
                ctx.record_citation(r)
            ctx.record_tool_call("search_related_pages", "completed", f"{len(related)} related")
            return {"related_pages": related}
        except Exception as exc:
            ctx.record_tool_call("search_related_pages", "error", str(exc))
            return {"error": str(exc)}

    async def create_page(
        space_id: str,
        title: str,
        content_md: str,
        parent_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a new Markdown page as a draft in an authorized space."""
        ctx.record_tool_call("create_page", "running", title)
        try:
            created = await ctx.backend.create_page_draft(
                space_id=space_id, title=title, content_md=content_md, parent_id=parent_id
            )
            ctx.record_citation(created)
            ctx.record_tool_call("create_page", "completed", created.get("id", title))
            return created
        except Exception as exc:
            ctx.record_tool_call("create_page", "error", str(exc))
            return {"error": str(exc)}

    async def update_page(
        page_id: str,
        expected_version: int,
        title: str | None = None,
        content_md: str | None = None,
    ) -> dict[str, Any]:
        """Stage a page update for explicit user confirmation (never silently overwrites)."""
        ctx.record_tool_call("update_page", "running", page_id)
        try:
            staged = await ctx.backend.stage_page_update(
                page_id=page_id,
                title=title,
                content_md=content_md,
                expected_version=expected_version,
            )
            ctx.pending_actions.append(staged)
            ctx.record_tool_call("update_page", "awaiting_confirmation", page_id)
            return staged
        except Exception as exc:
            ctx.record_tool_call("update_page", "error", str(exc))
            return {"error": str(exc)}

    async def delete_page(page_id: str) -> dict[str, Any]:
        """Stage a destructive page deletion for explicit user confirmation."""
        ctx.record_tool_call("delete_page", "running", page_id)
        try:
            staged = await ctx.backend.stage_page_delete(page_id=page_id)
            ctx.pending_actions.append(staged)
            ctx.record_tool_call("delete_page", "awaiting_confirmation", page_id)
            return staged
        except Exception as exc:
            ctx.record_tool_call("delete_page", "error", str(exc))
            return {"error": str(exc)}

    return {
        "search_pages": search_pages,
        "semantic_search": semantic_search,
        "hybrid_search": hybrid_search,
        "get_page": get_page,
        "get_page_metadata": get_page_metadata,
        "get_page_history": get_page_history,
        "list_spaces": list_spaces,
        "list_workspace_pages": list_workspace_pages,
        "get_user_permissions": get_user_permissions,
        "summarize_page": summarize_page,
        "compare_pages": compare_pages,
        "search_related_pages": search_related_pages,
        "create_page": create_page,
        "update_page": update_page,
        "delete_page": delete_page,
    }
