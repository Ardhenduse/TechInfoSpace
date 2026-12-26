"""AdministrationAgent: audits spaces, permissions, orphaned/outdated pages, and reports."""

from collections.abc import Callable
from typing import Any

from google.adk.agents import LlmAgent


def create_admin_agent(
    model: Any,
    tools: dict[str, Callable[..., Any]],
    *,
    before_tool_callback: Any | None = None,
) -> LlmAgent:
    """Create the Google ADK Administration specialist agent."""
    return LlmAgent(
        name="AdministrationAgent",
        description=(
            "Inspects accessible spaces, page trees, user permissions, and workspace structure "
            "to identify orphaned or outdated documentation."
        ),
        model=model,
        instruction=(
            "You are the Administration Agent for TechInfoSpace. "
            "Use list_spaces, list_workspace_pages, get_user_permissions, and get_page_metadata "
            "to audit workspace structure and permissions accurately without bypassing ACLs."
        ),
        tools=[
            tools["list_spaces"],
            tools["list_workspace_pages"],
            tools["get_user_permissions"],
            tools["get_page_metadata"],
        ],
        before_tool_callback=before_tool_callback,
    )
