"""Qdrant vector database adapter implementing the VectorStore protocol."""

from typing import Any
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import AsyncQdrantClient, models

from ai_engine.rag.vector_store.base import VectorQueryResult, VectorRecord

_TEXT_PAYLOAD_KEY = "_chunk_text"
_CHUNK_ID_PAYLOAD_KEY = "chunk_id"

_KEYWORD_INDEX_FIELDS = (
    "workspace_id",
    "space_id",
    "page_id",
    "owner_id",
    "document_type",
)
_INTEGER_INDEX_FIELDS = ("page_version",)


def _chunk_id_to_point_id(chunk_id: str) -> str:
    """Map an arbitrary string chunk_id deterministically to a Qdrant UUID point ID."""
    return str(uuid5(NAMESPACE_URL, f"techinfospace:{chunk_id}"))


def _build_qdrant_filter(where: dict[str, Any] | None) -> models.Filter | None:
    """Translate the portable VectorStore `where` DSL into a Qdrant Filter."""
    if not where:
        return None

    must: list[models.Condition] = []
    should: list[models.Condition] = []
    must_not: list[models.Condition] = []

    for key, condition in where.items():
        if key == "$and" and isinstance(condition, list):
            for sub in condition:
                sub_filter = _build_qdrant_filter(sub)
                if sub_filter is not None:
                    must.append(sub_filter)
        elif key == "$or" and isinstance(condition, list):
            for sub in condition:
                sub_filter = _build_qdrant_filter(sub)
                if sub_filter is not None:
                    should.append(sub_filter)
        elif isinstance(condition, dict):
            if "$eq" in condition:
                must.append(
                    models.FieldCondition(
                        key=key,
                        match=models.MatchValue(value=condition["$eq"]),
                    )
                )
            if "$ne" in condition:
                must_not.append(
                    models.FieldCondition(
                        key=key,
                        match=models.MatchValue(value=condition["$ne"]),
                    )
                )
        else:
            must.append(
                models.FieldCondition(
                    key=key,
                    match=models.MatchValue(value=condition),
                )
            )

    if not must and not should and not must_not:
        return None
    return models.Filter(
        must=must or None,
        should=should or None,
        must_not=must_not or None,
    )


class QdrantVectorStore:
    """Async Qdrant VectorStore adapter (remote HTTP/gRPC, URL, local path, or in-memory)."""

    def __init__(
        self,
        *,
        host: str = "localhost",
        port: int = 6333,
        grpc_port: int = 6334,
        api_key: str | None = None,
        prefer_grpc: bool = False,
        url: str | None = None,
        path: str | None = None,
        location: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self._host = host
        self._port = port
        self._grpc_port = grpc_port
        self._api_key = api_key or None
        self._prefer_grpc = prefer_grpc
        self._url = url or None
        self._path = path or None
        self._location = location or None
        self._timeout = timeout
        self._is_local = bool(self._path or self._location == ":memory:")
        self._client: AsyncQdrantClient | None = None

    def _get_client(self) -> AsyncQdrantClient:
        if self._client is None:
            if self._location:
                self._client = AsyncQdrantClient(location=self._location)
            elif self._path:
                self._client = AsyncQdrantClient(path=self._path)
            elif self._url:
                self._client = AsyncQdrantClient(
                    url=self._url,
                    api_key=self._api_key,
                    prefer_grpc=self._prefer_grpc,
                    timeout=self._timeout,
                )
            else:
                self._client = AsyncQdrantClient(
                    host=self._host,
                    port=self._port,
                    grpc_port=self._grpc_port,
                    api_key=self._api_key,
                    prefer_grpc=self._prefer_grpc,
                    timeout=self._timeout,
                )
        return self._client

    async def dispose(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None

    async def _create_collection_with_indexes(
        self, collection_name: str, vector_size: int
    ) -> None:
        client = self._get_client()
        await client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=vector_size,
                distance=models.Distance.COSINE,
            ),
        )
        if self._is_local:
            return
        for field_name in _KEYWORD_INDEX_FIELDS:
            await client.create_payload_index(
                collection_name=collection_name,
                field_name=field_name,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )
        for field_name in _INTEGER_INDEX_FIELDS:
            await client.create_payload_index(
                collection_name=collection_name,
                field_name=field_name,
                field_schema=models.PayloadSchemaType.INTEGER,
            )

    async def _ensure_exists_for_upsert(
        self, collection_name: str, vector_size: int
    ) -> None:
        client = self._get_client()
        if await client.collection_exists(collection_name):
            return
        await self._create_collection_with_indexes(collection_name, vector_size)

    async def ensure_collection(
        self, collection_name: str, *, vector_size: int | None = None
    ) -> None:
        client = self._get_client()
        if await client.collection_exists(collection_name):
            return
        if vector_size is not None and vector_size > 0:
            await self._create_collection_with_indexes(collection_name, vector_size)

    async def upsert_chunks(self, collection_name: str, records: list[VectorRecord]) -> None:
        if not records:
            return
        vector_size = len(records[0].embedding)
        if vector_size == 0:
            raise ValueError("Cannot upsert vectors with empty embeddings into Qdrant.")
        await self._ensure_exists_for_upsert(collection_name, vector_size)

        points: list[models.PointStruct] = []
        for rec in records:
            payload: dict[str, Any] = dict(rec.metadata)
            payload.setdefault(_CHUNK_ID_PAYLOAD_KEY, rec.chunk_id)
            payload[_TEXT_PAYLOAD_KEY] = rec.text
            points.append(
                models.PointStruct(
                    id=_chunk_id_to_point_id(rec.chunk_id),
                    vector=rec.embedding,
                    payload=payload,
                )
            )
        await self._get_client().upsert(
            collection_name=collection_name,
            points=points,
            wait=True,
        )

    async def delete_by_page(self, collection_name: str, page_id: str) -> None:
        client = self._get_client()
        if not await client.collection_exists(collection_name):
            return
        page_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="page_id",
                    match=models.MatchValue(value=page_id),
                )
            ]
        )
        await client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(filter=page_filter),
            wait=True,
        )

    async def delete_stale_versions(
        self, collection_name: str, page_id: str, keep_page_version: int
    ) -> None:
        client = self._get_client()
        if not await client.collection_exists(collection_name):
            return
        stale_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="page_id",
                    match=models.MatchValue(value=page_id),
                )
            ],
            must_not=[
                models.FieldCondition(
                    key="page_version",
                    match=models.MatchValue(value=keep_page_version),
                ),
                models.FieldCondition(
                    key="document_type",
                    match=models.MatchValue(value="attachment"),
                ),
                models.FieldCondition(
                    key="document_type",
                    match=models.MatchValue(value="user_document"),
                ),
            ],
        )
        await client.delete(
            collection_name=collection_name,
            points_selector=models.FilterSelector(filter=stale_filter),
            wait=True,
        )

    async def query_dense(
        self,
        collection_name: str,
        query_embedding: list[float],
        *,
        top_k: int = 30,
        where: dict[str, Any] | None = None,
    ) -> list[VectorQueryResult]:
        if not query_embedding:
            return []
        client = self._get_client()
        if not await client.collection_exists(collection_name):
            return []
        qdrant_filter = _build_qdrant_filter(where)
        response = await client.query_points(
            collection_name=collection_name,
            query=query_embedding,
            query_filter=qdrant_filter,
            limit=top_k,
            with_payload=True,
            with_vectors=False,
        )
        results: list[VectorQueryResult] = []
        for point in response.points:
            raw_payload = dict(point.payload or {})
            chunk_text = str(raw_payload.pop(_TEXT_PAYLOAD_KEY, ""))
            chunk_id = str(raw_payload.get(_CHUNK_ID_PAYLOAD_KEY, point.id))
            results.append(
                VectorQueryResult(
                    chunk_id=chunk_id,
                    text=chunk_text,
                    score=float(point.score),
                    metadata=raw_payload,
                )
            )
        return results

    async def update_metadata_by_page(
        self, collection_name: str, page_id: str, metadata_patch: dict[str, Any]
    ) -> None:
        if not metadata_patch:
            return
        client = self._get_client()
        if not await client.collection_exists(collection_name):
            return
        page_filter = models.Filter(
            must=[
                models.FieldCondition(
                    key="page_id",
                    match=models.MatchValue(value=page_id),
                )
            ]
        )
        await client.set_payload(
            collection_name=collection_name,
            payload=metadata_patch,
            points=models.FilterSelector(filter=page_filter),
            wait=True,
        )

    async def count(self, collection_name: str) -> int:
        client = self._get_client()
        if not await client.collection_exists(collection_name):
            return 0
        res = await client.count(collection_name=collection_name, exact=True)
        return int(res.count)

    async def health(self) -> bool:
        try:
            await self._get_client().get_collections()
            return True
        except Exception:
            return False

