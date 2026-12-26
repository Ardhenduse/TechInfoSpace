"""Ollama embedding provider using /api/embed with batching, retries, and caching."""

import asyncio

import httpx

from ai_engine.embeddings.cache import EmbeddingCache


class OllamaEmbeddingProvider:
    """Local embedding provider backed by Ollama's /api/embed endpoint."""

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model_name: str = "embeddinggemma-2:latest",
        batch_size: int = 32,
        timeout_seconds: int = 120,
        max_retries: int = 3,
        cache: EmbeddingCache | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.model_version = model_name
        self.batch_size = max(1, batch_size)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.cache = cache
        self.dimensions: int = 0

    async def _call_embed_api(self, inputs: list[str]) -> list[list[float]]:
        """Invoke Ollama /api/embed with exponential backoff retries."""
        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.post(
                        f"{self.base_url}/api/embed",
                        json={"model": self.model_name, "input": inputs},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    embeddings = data.get("embeddings")
                    if not isinstance(embeddings, list) or len(embeddings) != len(inputs):
                        raise ValueError("Unexpected /api/embed response shape from Ollama")
                    if embeddings and self.dimensions == 0:
                        self.dimensions = len(embeddings[0])
                    return embeddings
            except Exception as exc:
                last_exc = exc
                if attempt + 1 < self.max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
        assert last_exc is not None
        raise last_exc

    async def warmup(self) -> int:
        """Warm up the Ollama embedding model and discover vector dimensions."""
        vecs = await self._call_embed_api(["warmup"])
        self.dimensions = len(vecs[0]) if vecs else 0
        return self.dimensions

    async def embed_documents(
        self, texts: list[str], *, tenant_id: str | None = None
    ) -> list[list[float]]:
        """Batch-embed document texts, reusing tenant-isolated cached vectors when available."""
        if not texts:
            return []

        cached: list[list[float] | None] = (
            await self.cache.get_many(self.model_version, texts, tenant_id=tenant_id)
            if self.cache is not None
            else [None] * len(texts)
        )

        missing_indices = [i for i, val in enumerate(cached) if val is None]
        if not missing_indices:
            return [vec for vec in cached if vec is not None]

        newly_computed: list[tuple[str, list[float]]] = []
        for start in range(0, len(missing_indices), self.batch_size):
            batch_idx = missing_indices[start : start + self.batch_size]
            batch_texts = [texts[i] for i in batch_idx]
            vectors = await self._call_embed_api(batch_texts)
            for idx, text, vec in zip(batch_idx, batch_texts, vectors, strict=True):
                cached[idx] = vec
                newly_computed.append((text, vec))

        if self.cache is not None and newly_computed:
            await self.cache.set_many(self.model_version, newly_computed, tenant_id=tenant_id)

        return [vec for vec in cached if vec is not None]

    async def embed_query(self, query: str, *, tenant_id: str | None = None) -> list[float]:
        """Embed a single search query."""
        del tenant_id
        vectors = await self._call_embed_api([query])
        return vectors[0]
