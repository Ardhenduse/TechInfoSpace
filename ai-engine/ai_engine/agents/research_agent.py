"""ResearchAgent: multi-page investigation, comparisons, and contradiction detection."""

from collections.abc import Callable
from typing import Any

from google.adk.agents import LlmAgent


def create_research_agent(
    model: Any,
    tools: dict[str, Callable[..., Any]],
    *,
    before_tool_callback: Any | None = None,
) -> LlmAgent:
    """Create the Google ADK Research specialist agent."""
    return LlmAgent(
        name="ResearchAgent",
        description=(
            "Investigates topics across multiple pages, compares technical documents, "
            "detects contradictions, and produces cited research reports."
        ),
        model=model,
        instruction=(
            "You are the Research Agent for TechInfoSpace. "
            "Search across multiple pages using hybrid_search and search_related_pages, "
            "read full documents with get_page, and use compare_pages to surface differences "
            "or conflicting statements. Always include inline [page_id] citations for claims."
        ),
        tools=[
            tools["hybrid_search"],
            tools["get_page"],
            tools["compare_pages"],
            tools["search_related_pages"],
        ],
        before_tool_callback=before_tool_callback,
    )
