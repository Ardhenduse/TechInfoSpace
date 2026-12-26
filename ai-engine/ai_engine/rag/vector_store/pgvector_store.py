"""PostgreSQL pgvector adapter implementing the VectorStore protocol."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Uuid, bindparam, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ai_engine.rag.vector_store.base import (
    VectorQueryResult,
    VectorRecord,
    _cosine_similarity,
    _matches_filter,
)


def _vector_literal(embedding: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in embedding) + "]"


def _extract_sql_filters(where: dict[str, Any] | None) -> tuple[dict[str, str], str | None, bool]:
    """Extract indexed SQL equality filters and optional private-user owner visibility."""
    filters: dict[str, str] = {}
    allowed_owner_id: str | None = None
    exclude_user_docs = False
    if not where:
        return filters, allowed_owner_id, exclude_user_docs

    def _walk(node: dict[str, Any]) -> None:
        nonlocal allowed_owner_id, exclude_user_docs
        for key, val in node.items():
            if key == "$and" and isinstance(val, list):
                for item in val:
                    if isinstance(item, dict):
                        _walk(item)
            elif key == "$or" and isinstance(val, list):
                for item in val:
                    if isinstance(item, dict) and "owner_id" in item:
                        ov = item["owner_id"]
                        allowed_owner_id = str(ov["$eq"]) if isinstance(ov, dict) else str(ov)
            elif (
                key == "document_type"
                and isinstance(val, dict)
                and val.get("$ne") == "user_document"
            ):
                exclude_user_docs = True
            elif key in ("workspace_id", "space_id", "page_id"):
                if isinstance(val, dict) and "$eq" in val:
                    filters[key] = str(val["$eq"])
                elif isinstance(val, str):
                    filters[key] = val

    _walk(where)
    return filters, allowed_owner_id, exclude_user_docs


def _parse_json_field(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        return json.loads(raw)
    return default


class PgVectorStore:
    """Persistent VectorStore stored inside TechInfoSpaceDB (`pgvector` + SQLite fallback)."""

    def __init__(
        self,
        *,
        database_url: str | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._database_url = database_url
        self._engine: AsyncEngine | None = None
        self._session_factory = session_factory

    def _get_session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            if not self._database_url:
                raise ValueError("PgVectorStore requires database_url or session_factory.")
            self._engine = create_async_engine(self._database_url, pool_pre_ping=True)
            self._session_factory = async_sessionmaker(
                bind=self._engine, class_=AsyncSession, expire_on_commit=False
            )
        return self._session_factory

    async def dispose(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None

    async def ensure_collection(self, collection_name: str) -> None:
        del collection_name
        factory = self._get_session_factory()
        async with factory() as db:
            await db.execute(text("SELECT 1"))

    async def upsert_chunks(self, collection_name: str, records: list[VectorRecord]) -> None:
        if not records:
            return
        factory = self._get_session_factory()
        now = datetime.now(UTC)

        async with factory() as db:
            is_pg = db.bind.dialect.name == "postgresql"
            del_stmt = text(
                "DELETE FROM rag_vector_chunks "
                "WHERE collection_name = :col AND chunk_id = :cid"
            )
            if is_pg:
                ins_stmt = text(
                    "INSERT INTO rag_vector_chunks "
                    "(id, collection_name, chunk_id, workspace_id, space_id, page_id, "
                    "page_version, document_type, attachment_id, chunk_text, metadata_json, "
                    "embedding_json, embedding, updated_at) "
                    "VALUES (:id, :col, :cid, :wid, :sid, :pid, :pver, :dtype, :aid, :txt, "
                    "CAST(:meta AS jsonb), CAST(:emb_json AS jsonb), CAST(:vec AS vector), :now)"
                ).bindparams(
                    bindparam("id", type_=Uuid(as_uuid=True)),
                    bindparam("now", type_=DateTime(timezone=True)),
                )
            else:
                ins_stmt = text(
                    "INSERT INTO rag_vector_chunks "
                    "(id, collection_name, chunk_id, workspace_id, space_id, page_id, "
                    "page_version, document_type, attachment_id, chunk_text, metadata_json, "
                    "embedding_json, updated_at) "
                    "VALUES (:id, :col, :cid, :wid, :sid, :pid, :pver, :dtype, :aid, :txt, "
                    ":meta, :emb_json, :now)"
                ).bindparams(
                    bindparam("id", type_=Uuid(as_uuid=True)),
                    bindparam("now", type_=DateTime(timezone=True)),
                )

            for rec in records:
                meta = dict(rec.metadata)
                await db.execute(del_stmt, {"col": collection_name, "cid": rec.chunk_id})
                params: dict[str, Any] = {
                    "id": uuid4(),
                    "col": collection_name,
                    "cid": rec.chunk_id,
                    "wid": str(meta.get("workspace_id", "")),
                    "sid": str(meta.get("space_id", "")),
                    "pid": str(meta.get("page_id", "")),
                    "pver": int(meta.get("page_version", 1)),
                    "dtype": str(meta.get("document_type", "page")),
                    "aid": str(meta["attachment_id"]) if meta.get("attachment_id") else None,
                    "txt": rec.text,
                    "meta": json.dumps(meta),
                    "emb_json": json.dumps(rec.embedding),
                    "now": now,
                }
                if is_pg:
                    params["vec"] = _vector_literal(rec.embedding)
                await db.execute(ins_stmt, params)
            await db.commit()

    async def delete_by_page(self, collection_name: str, page_id: str) -> None:
        factory = self._get_session_factory()
        async with factory() as db:
            await db.execute(
                text(
                    "DELETE FROM rag_vector_chunks "
                    "WHERE collection_name = :col AND page_id = :pid"
                ),
                {"col": collection_name, "pid": page_id},
            )
            await db.commit()

    async def delete_stale_versions(
        self, collection_name: str, page_id: str, keep_page_version: int
    ) -> None:
        factory = self._get_session_factory()
        async with factory() as db:
            await db.execute(
                text(
                    "DELETE FROM rag_vector_chunks "
                    "WHERE collection_name = :col AND page_id = :pid "
                    "AND document_type = 'page' AND page_version != :ver"
                ),
                {"col": collection_name, "pid": page_id, "ver": keep_page_version},
            )
            await db.commit()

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
        factory = self._get_session_factory()
        sql_filters, allowed_owner_id, exclude_user_docs = _extract_sql_filters(where)
        clauses = ["collection_name = :col"]
        params: dict[str, Any] = {"col": collection_name}
        for idx, (col_name, col_val) in enumerate(sql_filters.items()):
            param_key = f"f_{idx}"
            clauses.append(f"{col_name} = :{param_key}")
            params[param_key] = col_val
        if exclude_user_docs:
            clauses.append("document_type != 'user_document'")
        elif allowed_owner_id is not None:
            clauses.append(
                "(document_type != 'user_document' OR space_id = :allowed_owner_id)"
            )
            params["allowed_owner_id"] = allowed_owner_id
        where_sql = " AND ".join(clauses)

        async with factory() as db:
            is_pg = db.bind.dialect.name == "postgresql"
            if is_pg:
                params["qvec"] = _vector_literal(query_embedding)
                params["lim"] = max(top_k * 3, 50)
                stmt = text(
                    f"SELECT chunk_id, chunk_text, metadata_json, "
                    f"(1.0 - (embedding <=> CAST(:qvec AS vector))) AS score "
                    f"FROM rag_vector_chunks "
                    f"WHERE {where_sql} AND embedding IS NOT NULL "
                    f"ORDER BY embedding <=> CAST(:qvec AS vector) ASC "
                    f"LIMIT :lim"
                )
                rows = (await db.execute(stmt, params)).all()
                results: list[VectorQueryResult] = []
                for row in rows:
                    meta = _parse_json_field(row.metadata_json, {})
                    if not _matches_filter(meta, where):
                        continue
                    results.append(
                        VectorQueryResult(
                            chunk_id=str(row.chunk_id),
                            text=str(row.chunk_text),
                            score=max(0.0, float(row.score)),
                            metadata=meta,
                        )
                    )
                    if len(results) >= top_k:
                        break
                return results

            # Portable SQLite fallback for unit tests
            stmt = text(
                f"SELECT chunk_id, chunk_text, metadata_json, embedding_json "
                f"FROM rag_vector_chunks WHERE {where_sql}"
            )
            rows = (await db.execute(stmt, params)).all()
            scored: list[VectorQueryResult] = []
            for row in rows:
                meta = _parse_json_field(row.metadata_json, {})
                if not _matches_filter(meta, where):
                    continue
                emb = _parse_json_field(row.embedding_json, [])
                sim = _cosine_similarity(query_embedding, [float(v) for v in emb])
                scored.append(
                    VectorQueryResult(
                        chunk_id=str(row.chunk_id),
                        text=str(row.chunk_text),
                        score=sim,
                        metadata=meta,
                    )
                )
            scored.sort(key=lambda item: item.score, reverse=True)
            return scored[:top_k]

    async def update_metadata_by_page(
        self, collection_name: str, page_id: str, metadata_patch: dict[str, Any]
    ) -> None:
        factory = self._get_session_factory()
        async with factory() as db:
            is_pg = db.bind.dialect.name == "postgresql"
            rows = (
                await db.execute(
                    text(
                        "SELECT id, metadata_json FROM rag_vector_chunks "
                        "WHERE collection_name = :col AND page_id = :pid"
                    ),
                    {"col": collection_name, "pid": page_id},
                )
            ).all()
            upd_sql = (
                "UPDATE rag_vector_chunks SET metadata_json = CAST(:meta AS jsonb) WHERE id = :id"
                if is_pg
                else "UPDATE rag_vector_chunks SET metadata_json = :meta WHERE id = :id"
            )
            upd_stmt = text(upd_sql).bindparams(bindparam("id", type_=Uuid(as_uuid=True)))
            for row in rows:
                old_meta = _parse_json_field(row.metadata_json, {})
                merged = {**old_meta, **metadata_patch}
                row_uuid = row.id if isinstance(row.id, UUID) else UUID(str(row.id))
                await db.execute(upd_stmt, {"id": row_uuid, "meta": json.dumps(merged)})
            await db.commit()

    async def count(self, collection_name: str) -> int:
        factory = self._get_session_factory()
        async with factory() as db:
            val = (
                await db.execute(
                    text(
                        "SELECT COUNT(*) FROM rag_vector_chunks WHERE collection_name = :col"
                    ),
                    {"col": collection_name},
                )
            ).scalar()
            return int(val or 0)

    async def health(self) -> bool:
        factory = self._get_session_factory()
        try:
            async with factory() as db:
                if db.bind.dialect.name == "postgresql":
                    ext = (
                        await db.execute(
                            text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
                        )
                    ).scalar()
                    return ext == 1
                await db.execute(text("SELECT 1"))
                return True
        except Exception:
            return False
