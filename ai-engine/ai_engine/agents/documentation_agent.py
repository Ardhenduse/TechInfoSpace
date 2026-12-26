"""DocumentationAgent: summarizes and drafts structured Markdown documentation."""

from collections.abc import Callable
from typing import Any

from google.adk.agents import LlmAgent


def create_documentation_agent(
    model: Any,
    tools: dict[str, Callable[..., Any]],
    *,
    before_tool_callback: Any | None = None,
) -> LlmAgent:
    """Create the Google ADK Documentation specialist agent."""
    return LlmAgent(
        name="DocumentationAgent",
        description=(
            "Generates technical documentation, API docs, architecture docs, meeting minutes, "
            "summaries, and improved Markdown drafts from workspace context."
        ),
        model=model,
        instruction=(
            "You are the Documentation Agent for TechInfoSpace. "
            "Use get_page, summarize_page, and hybrid_search to gather accurate technical context, "
            "then synthesize clean, structured Markdown with headings, tables, and code blocks. "
            "When asked to save documentation, create a draft via create_page or stage an edit "
            "via update_page for user approval."
        ),
        tools=[
            tools["get_page"],
            tools["summarize_page"],
            tools["hybrid_search"],
            tools["create_page"],
            tools["update_page"],
        ],
        before_tool_callback=before_tool_callback,
    )
