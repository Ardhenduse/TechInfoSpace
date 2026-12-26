"""Embedding cache keyed by model_version and SHA-256 text hash."""

import hashlib
import json
from typing import Protocol

import redis.asyncio as aioredis


def text_cache_key(
    model_version: str, text: str, *, tenant_id: str | None = None
) -> str:
    """Build deterministic cache key isolated by tenant and embedding model version."""
    scope = tenant_id.strip() if tenant_id and tenant_id.strip() else "global"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return f"emb:{scope}:{model_version}:{digest}"


class EmbeddingCache(Protocol):
    """Cache protocol for precomputed chunk embeddings."""

    async def get_many(
        self, model_version: str, texts: list[str], *, tenant_id: str | None = None
    ) -> list[list[float] | None]: ...

    async def set_many(
        self,
        model_version: str,
        items: list[tuple[str, list[float]]],
        *,
        tenant_id: str | None = None,
    ) -> None: ...


class InMemoryEmbeddingCache:
    """In-memory embedding cache for tests and single-process runs."""

    def __init__(self) -> None:
        self._store: dict[str, list[float]] = {}

    async def get_many(
        self, model_version: str, texts: list[str], *, tenant_id: str | None = None
    ) -> list[list[float] | None]:
        return [
            self._store.get(text_cache_key(model_version, t, tenant_id=tenant_id)) for t in texts
        ]

    async def set_many(
        self,
        model_version: str,
        items: list[tuple[str, list[float]]],
        *,
        tenant_id: str | None = None,
    ) -> None:
        for text, vec in items:
            self._store[text_cache_key(model_version, text, tenant_id=tenant_id)] = vec


class RedisEmbeddingCache:
    """Distributed Redis embedding cache with graceful fallback on transient failures."""

    def __init__(self, redis_url: str, ttl_seconds: int = 86400 * 30) -> None:
        self._client = aioredis.from_url(redis_url, decode_responses=True)
        self._ttl = ttl_seconds

    async def get_many(
        self, model_version: str, texts: list[str], *, tenant_id: str | None = None
    ) -> list[list[float] | None]:
        if not texts:
            return []
        keys = [text_cache_key(model_version, t, tenant_id=tenant_id) for t in texts]
        try:
            raw_values = await self._client.mget(keys)
            return [json.loads(val) if val else None for val in raw_values]
        except Exception:
            return [None for _ in texts]

    async def set_many(
        self,
        model_version: str,
        items: list[tuple[str, list[float]]],
        *,
        tenant_id: str | None = None,
    ) -> None:
        if not items:
            return
        try:
            pipe = self._client.pipeline()
            for text, vec in items:
                pipe.set(
                    text_cache_key(model_version, text, tenant_id=tenant_id),
                    json.dumps(vec),
                    ex=self._ttl,
                )
            await pipe.execute()
        except Exception:
            return


def build_embedding_cache(redis_url: str | None) -> EmbeddingCache:
    """Return RedisEmbeddingCache when a Redis URL is configured, else InMemoryEmbeddingCache."""
    if redis_url and redis_url.strip():
        return RedisEmbeddingCache(redis_url.strip())
    return InMemoryEmbeddingCache()
