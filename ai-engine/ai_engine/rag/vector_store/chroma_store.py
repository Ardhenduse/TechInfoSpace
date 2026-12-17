"""ChromaDB persistent server adapter implementing the VectorStore protocol."""

import asyncio
from typing import Any

import chromadb

from ai_engine.rag.vector_store.base import VectorQueryResult, VectorRecord


class ChromaVectorStore:
    """Persistent ChromaDB client wrapper (HTTP server mode or local path)."""

    def __init__(
        self,
        *,
        host: str = "localhost",
        port: int = 8001,
        persist_directory: str | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._persist_directory = persist_directory
        self._client: chromadb.ClientAPI | None = None

    def _get_client(self) -> chromadb.ClientAPI:
        if self._client is None:
            if self._persist_directory:
                self._client = chromadb.PersistentClient(path=self._persist_directory)
            else:
                self._client = chromadb.HttpClient(host=self._host, port=self._port)
        return self._client

    def _get_collection(self, collection_name: str):
        client = self._get_client()
        return client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    async def ensure_collection(self, collection_name: str) -> None:
        await asyncio.to_thread(self._get_collection, collection_name)

    async def upsert_chunks(self, collection_name: str, records: list[VectorRecord]) -> None:
        if not records:
            return

        def _upsert() -> None:
            col = self._get_collection(collection_name)
            col.upsert(
                ids=[r.chunk_id for r in records],
                documents=[r.text for r in records],
                embeddings=[r.embedding for r in records],
                metadatas=[r.metadata for r in records],
            )

        await asyncio.to_thread(_upsert)

    async def delete_by_page(self, collection_name: str, page_id: str) -> None:
        def _delete() -> None:
            col = self._get_collection(collection_name)
            col.delete(where={"page_id": page_id})

        await asyncio.to_thread(_delete)

    async def delete_stale_versions(
        self, collection_name: str, page_id: str, keep_page_version: int
    ) -> None:
        def _delete_stale() -> None:
            col = self._get_collection(collection_name)
            col.delete(
                where={
                    "$and": [
                        {"page_id": {"$eq": page_id}},
                        {"page_version": {"$ne": keep_page_version}},
                    ]
                }
            )

        await asyncio.to_thread(_delete_stale)

    async def query_dense(
        self,
        collection_name: str,
        query_embedding: list[float],
        *,
        top_k: int = 30,
        where: dict[str, Any] | None = None,
    ) -> list[VectorQueryResult]:
        def _query() -> list[VectorQueryResult]:
            col = self._get_collection(collection_name)
            total = col.count()
            if total == 0:
                return []
            res = col.query(
                query_embeddings=[query_embedding],
                n_results=min(top_k, total),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            ids = (res.get("ids") or [[]])[0]
            docs = (res.get("documents") or [[]])[0]
            metas = (res.get("metadatas") or [[]])[0]
            dists = (res.get("distances") or [[]])[0]
            output: list[VectorQueryResult] = []
            for cid, doc, meta, dist in zip(ids, docs, metas, dists, strict=True):
                # Convert cosine distance (0..2) to similarity score (1..-1)
                sim = 1.0 - float(dist)
                output.append(
                    VectorQueryResult(
                        chunk_id=str(cid),
                        text=str(doc),
                        score=sim,
                        metadata=dict(meta or {}),
                    )
                )
            return output

        return await asyncio.to_thread(_query)

    async def update_metadata_by_page(
        self, collection_name: str, page_id: str, metadata_patch: dict[str, Any]
    ) -> None:
        def _patch() -> None:
            col = self._get_collection(collection_name)
            existing = col.get(where={"page_id": page_id}, include=["metadatas"])
            ids = existing.get("ids") or []
            metas = existing.get("metadatas") or []
            if not ids:
                return
            updated_metas = [{**(m or {}), **metadata_patch} for m in metas]
            col.update(ids=ids, metadatas=updated_metas)

        await asyncio.to_thread(_patch)

    async def count(self, collection_name: str) -> int:
        def _count() -> int:
            return self._get_collection(collection_name).count()

        return await asyncio.to_thread(_count)

    async def health(self) -> bool:
        try:
            await asyncio.to_thread(self._get_client().heartbeat)
            return True
        except Exception:
            return False
