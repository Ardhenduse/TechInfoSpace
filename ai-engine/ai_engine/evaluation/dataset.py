"""Evaluation dataset definitions covering all 10 RAG quality & security scenarios."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvalCase:
    """Single ground-truth RAG evaluation case."""

    case_id: str
    category: str
    query: str
    expected_page_ids: list[str]
    forbidden_page_ids: list[str] = field(default_factory=list)
    expected_answer_keywords: list[str] = field(default_factory=list)
    expect_no_answer: bool = False


def build_standard_test_suite_categories() -> list[str]:
    """Return all 10 mandatory evaluation categories required by the master spec."""
    return [
        "exact_keyword",
        "semantic",
        "multi_page",
        "old_version",
        "ambiguous",
        "no_supporting_docs",
        "unauthorized_retrieval",
        "deleted_documents",
        "updated_documents",
        "conflicting_documentation",
    ]
