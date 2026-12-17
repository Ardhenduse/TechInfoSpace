"""Query classification and rewriting before hybrid retrieval."""

import re
from dataclasses import dataclass

import httpx

_IDENTIFIER_RE = re.compile(r"([a-z]+_[a-z0-9_]+|[A-Z][a-z]+[A-Z][A-Za-z0-9]+|/[a-z0-9_/{}-]+)")
_QUOTED_RE = re.compile(r'"([^"]+)"')
_GREETING_RE = re.compile(r"^(hi|hello|hey|thanks|thank you)[!. ]*$", re.IGNORECASE)


@dataclass(frozen=True)
class ProcessedQuery:
    """Classified and optionally rewritten query representation."""

    original: str
    rewritten: str
    intent: str  # conversational | exact_identifier | semantic_conceptual | multi_hop
    requires_rag: bool
    exact_phrases: list[str]
    dense_weight: float
    keyword_weight: float


class QueryProcessor:
    """Classifies query intent and optionally rewrites ambiguous queries via Ollama."""

    def __init__(
        self,
        *,
        ollama_base_url: str | None = None,
        llm_model: str = "gemma4:latest",
        enable_llm_rewrite: bool = False,
        timeout_seconds: float = 8.0,
    ) -> None:
        self.ollama_base_url = ollama_base_url.rstrip("/") if ollama_base_url else None
        self.llm_model = llm_model
        self.enable_llm_rewrite = enable_llm_rewrite
        self.timeout_seconds = timeout_seconds

    def classify(self, query: str) -> ProcessedQuery:
        """Deterministically classify query intent and tune dense vs keyword weights."""
        cleaned = " ".join(query.strip().split())
        if not cleaned or _GREETING_RE.match(cleaned):
            return ProcessedQuery(
                original=query,
                rewritten=cleaned,
                intent="conversational",
                requires_rag=False,
                exact_phrases=[],
                dense_weight=0.0,
                keyword_weight=0.0,
            )

        exact_phrases = _QUOTED_RE.findall(cleaned)
        has_identifier = bool(_IDENTIFIER_RE.search(cleaned)) or bool(exact_phrases)
        word_count = len(cleaned.split())

        if has_identifier:
            return ProcessedQuery(
                original=query,
                rewritten=cleaned,
                intent="exact_identifier",
                requires_rag=True,
                exact_phrases=exact_phrases,
                dense_weight=0.8,
                keyword_weight=1.4,
            )

        if word_count >= 12 or any(
            kw in cleaned.lower() for kw in ("compare", "difference", "across", "conflict")
        ):
            return ProcessedQuery(
                original=query,
                rewritten=cleaned,
                intent="multi_hop",
                requires_rag=True,
                exact_phrases=[],
                dense_weight=1.2,
                keyword_weight=1.0,
            )

        return ProcessedQuery(
            original=query,
            rewritten=cleaned,
            intent="semantic_conceptual",
            requires_rag=True,
            exact_phrases=[],
            dense_weight=1.2,
            keyword_weight=0.9,
        )

    async def process(self, query: str) -> ProcessedQuery:
        """Classify query and optionally expand ambiguous queries with Ollama."""
        classified = self.classify(query)
        if (
            not classified.requires_rag
            or not self.enable_llm_rewrite
            or not self.ollama_base_url
            or classified.intent == "exact_identifier"
        ):
            return classified

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.ollama_base_url}/api/generate",
                    json={
                        "model": self.llm_model,
                        "prompt": (
                            "Rewrite the following workspace search query into a concise, "
                            "clear search phrase preserving all technical terms. Return only "
                            f"the rewritten query.\nQuery: {classified.rewritten}"
                        ),
                        "stream": False,
                    },
                )
                resp.raise_for_status()
                rewritten = str(resp.json().get("response", "")).strip()
                if rewritten and len(rewritten) <= 300:
                    return ProcessedQuery(
                        original=classified.original,
                        rewritten=rewritten,
                        intent=classified.intent,
                        requires_rag=True,
                        exact_phrases=classified.exact_phrases,
                        dense_weight=classified.dense_weight,
                        keyword_weight=classified.keyword_weight,
                    )
        except Exception:
            pass
        return classified
