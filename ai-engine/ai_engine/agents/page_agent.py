"""PageManagementAgent: reads metadata/history and executes authorized page operations."""

from collections.abc import Callable
from typing import Any

from google.adk.agents import LlmAgent


def create_page_agent(
    model: Any,
    tools: dict[str, Callable[..., Any]],
    *,
    before_tool_callback: Any | None = None,
) -> LlmAgent:
    """Create the Google ADK Page Management specialist agent."""
    return LlmAgent(
        name="PageManagementAgent",
        description=(
            "Manages Confluence pages: reads pages, metadata, and history, creates drafts, "
            "and stages page updates or deletions for explicit user confirmation."
        ),
        model=model,
        instruction=(
            "You are the Page Management Agent for TechInfoSpace. "
            "You can read pages, inspect version history, list spaces/pages, create drafts, "
            "and stage updates or deletions. Never fabricate page IDs or expected_version; "
            "always inspect get_page first before calling update_page. Explain clearly when "
            "an update or deletion requires user confirmation."
        ),
        tools=[
            tools["get_page"],
            tools["get_page_metadata"],
            tools["get_page_history"],
            tools["list_spaces"],
            tools["list_workspace_pages"],
            tools["create_page"],
            tools["update_page"],
            tools["delete_page"],
        ],
        before_tool_callback=before_tool_callback,
    )
