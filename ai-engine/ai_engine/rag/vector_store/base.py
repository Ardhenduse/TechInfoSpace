"""VectorStore interface and deterministic in-memory implementation for tests."""

import math
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class VectorRecord:
    """Single embedded chunk with mandatory ACL and provenance metadata."""

    chunk_id: str
    text: str
    embedding: list[float]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class VectorQueryResult:
    """Scored candidate chunk returned by a vector store query."""

    chunk_id: str
    text: str
    score: float
    metadata: dict[str, Any]


class VectorStore(Protocol):
    """Portable vector database interface (ChromaDB initially; Qdrant-ready)."""

    async def ensure_collection(self, collection_name: str) -> None: ...

    async def upsert_chunks(self, collection_name: str, records: list[VectorRecord]) -> None: ...

    async def delete_by_page(self, collection_name: str, page_id: str) -> None: ...

    async def delete_stale_versions(
        self, collection_name: str, page_id: str, keep_page_version: int
    ) -> None: ...

    async def query_dense(
        self,
        collection_name: str,
        query_embedding: list[float],
        *,
        top_k: int = 30,
        where: dict[str, Any] | None = None,
    ) -> list[VectorQueryResult]: ...

    async def update_metadata_by_page(
        self, collection_name: str, page_id: str, metadata_patch: dict[str, Any]
    ) -> None: ...

    async def count(self, collection_name: str) -> int: ...

    async def health(self) -> bool: ...


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _matches_filter(metadata: dict[str, Any], where: dict[str, Any] | None) -> bool:
    if not where:
        return True
    for key, condition in where.items():
        if key == "$and" and isinstance(condition, list):
            if not all(_matches_filter(metadata, sub) for sub in condition):
                return False
            continue
        if key == "$or" and isinstance(condition, list):
            if not any(_matches_filter(metadata, sub) for sub in condition):
                return False
            continue
        if isinstance(condition, dict):
            if "$ne" in condition and metadata.get(key) == condition["$ne"]:
                return False
            if "$eq" in condition and metadata.get(key) != condition["$eq"]:
                return False
        elif metadata.get(key) != condition:
            return False
    return True


def build_vector_where_filter(
    workspace_id: object,
    *,
    space_id: object | None = None,
    user_id: object | None = None,
) -> dict[str, Any]:
    """Build portable VectorStore filter isolating private user documents per owner."""
    clauses: list[dict[str, Any]] = [{"workspace_id": {"$eq": str(workspace_id)}}]
    if space_id is not None:
        clauses.append({"space_id": {"$eq": str(space_id)}})
    if user_id is not None:
        clauses.append(
            {
                "$or": [
                    {"document_type": {"$ne": "user_document"}},
                    {"owner_id": {"$eq": str(user_id)}},
                ]
            }
        )
    else:
        clauses.append({"document_type": {"$ne": "user_document"}})
    return {"$and": clauses}


class InMemoryVectorStore:
    """In-memory VectorStore implementing cosine similarity and metadata filtering."""

    def __init__(self) -> None:
        self._collections: dict[str, dict[str, VectorRecord]] = {}

    async def ensure_collection(self, collection_name: str) -> None:
        self._collections.setdefault(collection_name, {})

    async def upsert_chunks(self, collection_name: str, records: list[VectorRecord]) -> None:
        col = self._collections.setdefault(collection_name, {})
        for rec in records:
            col[rec.chunk_id] = rec

    async def delete_by_page(self, collection_name: str, page_id: str) -> None:
        col = self._collections.get(collection_name, {})
        to_delete = [cid for cid, rec in col.items() if rec.metadata.get("page_id") == page_id]
        for cid in to_delete:
            del col[cid]

    async def delete_stale_versions(
        self, collection_name: str, page_id: str, keep_page_version: int
    ) -> None:
        col = self._collections.get(collection_name, {})
        to_delete = [
            cid
            for cid, rec in col.items()
            if rec.metadata.get("page_id") == page_id
            and rec.metadata.get("page_version") != keep_page_version
        ]
        for cid in to_delete:
            del col[cid]

    async def query_dense(
        self,
        collection_name: str,
        query_embedding: list[float],
        *,
        top_k: int = 30,
        where: dict[str, Any] | None = None,
    ) -> list[VectorQueryResult]:
        col = self._collections.get(collection_name, {})
        scored: list[VectorQueryResult] = []
        for rec in col.values():
            if not _matches_filter(rec.metadata, where):
                continue
            sim = _cosine_similarity(query_embedding, rec.embedding)
            scored.append(
                VectorQueryResult(
                    chunk_id=rec.chunk_id,
                    text=rec.text,
                    score=sim,
                    metadata=dict(rec.metadata),
                )
            )
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]

    async def update_metadata_by_page(
        self, collection_name: str, page_id: str, metadata_patch: dict[str, Any]
    ) -> None:
        col = self._collections.get(collection_name, {})
        for cid, rec in list(col.items()):
            if rec.metadata.get("page_id") == page_id:
                updated = {**rec.metadata, **metadata_patch}
                col[cid] = VectorRecord(
                    chunk_id=rec.chunk_id,
                    text=rec.text,
                    embedding=rec.embedding,
                    metadata=updated,
                )

    async def count(self, collection_name: str) -> int:
        return len(self._collections.get(collection_name, {}))

    async def health(self) -> bool:
        return True
