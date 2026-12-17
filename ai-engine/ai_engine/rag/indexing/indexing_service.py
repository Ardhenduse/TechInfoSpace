"""Idempotent RAG document indexing, deletion, and ACL metadata synchronization service."""

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import redis.asyncio as aioredis
from sqlalchemy import DateTime, Uuid, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import EmbeddingProvider
from ai_engine.rag.ingestion.chunker import ChunkConfig, chunk_markdown
from ai_engine.rag.ingestion.markdown_parser import extract_plaintext_for_fts
from ai_engine.rag.vector_store.base import VectorRecord, VectorStore


def _sanitize_version_token(model_name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", model_name).strip("_").lower()[:32]


def compute_sha256_str(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _as_uuid(value: Any) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


class IndexingService:
    """Executes idempotent indexing, deletion, and ACL updates against VectorStore & PostgreSQL."""

    def __init__(
        self,
        *,
        storage_root: str | Path,
        embedding_provider: EmbeddingProvider,
        vector_store: VectorStore,
        chunk_config: ChunkConfig | None = None,
        redis_url: str | None = None,
    ) -> None:
        self.storage_root = Path(storage_root).resolve()
        self.embedding_provider = embedding_provider
        self.vector_store = vector_store
        self.chunk_config = chunk_config or ChunkConfig()
        self.redis_url = redis_url

    def _resolve_safe_file(self, storage_rel_path: str) -> Path:
        target = (self.storage_root / storage_rel_path).resolve()
        if not target.is_relative_to(self.storage_root):
            raise ValueError(f"Unsafe storage path rejected: {storage_rel_path}")
        return target

    async def ensure_active_index_version(self, db: AsyncSession) -> tuple[str, str]:
        """Return (index_version, chroma_collection) creating the initial version if absent."""
        row = (
            await db.execute(
                text(
                    "SELECT chroma_collection, index_version, embedding_model "
                    "FROM rag_index_versions WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()
        if row is not None:
            await self.vector_store.ensure_collection(row.chroma_collection)
            return str(row.index_version), str(row.chroma_collection)

        dim = self.embedding_provider.dimensions or await self.embedding_provider.warmup()
        version_id = f"v1_{_sanitize_version_token(self.embedding_provider.model_name)}"
        collection_name = f"techinfospace_{version_id}"
        await self.vector_store.ensure_collection(collection_name)

        stmt = text(
            "INSERT INTO rag_index_versions "
            "(index_version, embedding_model, embedding_dim, chroma_collection, "
            "status, is_active, document_count, chunk_count, activated_at, created_at) "
            "VALUES (:ver, :model, :dim, :col, 'active', TRUE, 0, 0, :now, :now)"
        ).bindparams(bindparam("now", type_=DateTime(timezone=True)))
        await db.execute(
            stmt,
            {
                "ver": version_id,
                "model": self.embedding_provider.model_name,
                "dim": dim,
                "col": collection_name,
                "now": datetime.now(UTC),
            },
        )
        return version_id, collection_name

    async def _compute_allowed_access_groups(
        self,
        db: AsyncSession,
        *,
        workspace_id: UUID,
        space_id: UUID,
        page_id: UUID,
        owner_id: UUID,
        is_private_space: bool,
        is_restricted_page: bool,
    ) -> list[str]:
        """Compute serialized ACL principal tokens stored as metadata alongside vectors."""
        tokens: set[str] = set()
        if is_restricted_page:
            tokens.add(f"user:{owner_id}")
            stmt = text(
                "SELECT principal_type, principal_id FROM page_restrictions "
                "WHERE page_id = :pid"
            ).bindparams(bindparam("pid", type_=Uuid(as_uuid=True)))
            rows = (await db.execute(stmt, {"pid": page_id})).all()
            for ptype, pid in rows:
                tokens.add(f"{ptype}:{_as_uuid(pid)}")
        elif is_private_space:
            stmt = text(
                "SELECT principal_type, principal_id FROM space_permissions "
                "WHERE space_id = :sid"
            ).bindparams(bindparam("sid", type_=Uuid(as_uuid=True)))
            rows = (await db.execute(stmt, {"sid": space_id})).all()
            for ptype, pid in rows:
                tokens.add(f"{ptype}:{_as_uuid(pid)}")
        else:
            tokens.add(f"workspace:{workspace_id}")
        return sorted(tokens)

    async def _bump_workspace_perm_epoch(self, workspace_id: str) -> None:
        if not self.redis_url:
            return
        try:
            client = aioredis.from_url(self.redis_url, socket_connect_timeout=1.0)
            await client.incr(f"perm_epoch:{workspace_id}")
            await client.aclose()
        except Exception:
            return

    async def index_page(
        self, db: AsyncSession, *, page_id: UUID, force: bool = False
    ) -> dict[str, Any]:
        """Idempotently parse, chunk, embed, and index a published page."""
        page_stmt = text(
            "SELECT p.id, p.workspace_id, p.space_id, p.parent_id, p.title, p.status, "
            "p.version, p.storage_rel_path, p.current_content_hash, p.owner_id, "
            "p.is_restricted, p.deleted_at, p.created_at, p.updated_at, s.is_private "
            "FROM pages p JOIN spaces s ON s.id = p.space_id "
            "WHERE p.id = :pid"
        ).bindparams(bindparam("pid", type_=Uuid(as_uuid=True)))
        page_row = (await db.execute(page_stmt, {"pid": page_id})).first()

        if page_row is None or page_row.deleted_at is not None or page_row.status != "published":
            await self.delete_page_from_index(db, page_id=page_id)
            return {"status": "deleted_or_unpublished", "chunks": 0}

        pid = _as_uuid(page_row.id)
        wid = _as_uuid(page_row.workspace_id)
        sid = _as_uuid(page_row.space_id)
        owner_id = _as_uuid(page_row.owner_id)
        parent_id = _as_uuid(page_row.parent_id) if page_row.parent_id else None

        index_version, collection = await self.ensure_active_index_version(db)

        content_path = self._resolve_safe_file(page_row.storage_rel_path)
        markdown_text = content_path.read_text(encoding="utf-8")
        actual_hash = compute_sha256_str(markdown_text.replace("\r\n", "\n"))

        if not force:
            state_stmt = text(
                "SELECT indexed_content_hash, index_version, status "
                "FROM page_index_state WHERE page_id = :pid"
            ).bindparams(bindparam("pid", type_=Uuid(as_uuid=True)))
            state_row = (await db.execute(state_stmt, {"pid": pid})).first()
            if (
                state_row is not None
                and state_row.status == "indexed"
                and state_row.index_version == index_version
                and state_row.indexed_content_hash == actual_hash
            ):
                return {"status": "skipped_unchanged", "chunks": 0}

        chunks = chunk_markdown(
            index_version=index_version,
            page_id=str(pid),
            page_version=int(page_row.version),
            page_title=str(page_row.title),
            markdown_text=markdown_text,
            config=self.chunk_config,
        )

        allowed_groups = await self._compute_allowed_access_groups(
            db,
            workspace_id=wid,
            space_id=sid,
            page_id=pid,
            owner_id=owner_id,
            is_private_space=bool(page_row.is_private),
            is_restricted_page=bool(page_row.is_restricted),
        )
        allowed_groups_csv = ",".join(allowed_groups)

        if chunks:
            embeddings = await self.embedding_provider.embed_documents([c.text for c in chunks])
            records = [
                VectorRecord(
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    embedding=vector,
                    metadata={
                        "workspace_id": str(wid),
                        "space_id": str(sid),
                        "page_id": str(pid),
                        "chunk_id": chunk.chunk_id,
                        "page_title": str(page_row.title),
                        "section_title": chunk.section_title,
                        "heading_path": chunk.heading_path,
                        "page_version": int(page_row.version),
                        "content_hash": actual_hash,
                        "parent_page_id": str(parent_id or ""),
                        "owner_id": str(owner_id),
                        "allowed_access_groups": allowed_groups_csv,
                        "document_type": "page",
                        "created_at": str(page_row.created_at),
                        "updated_at": str(page_row.updated_at),
                        "embedding_model_version": self.embedding_provider.model_version,
                        "index_version": index_version,
                    },
                )
                for chunk, vector in zip(chunks, embeddings, strict=True)
            ]
            await self.vector_store.upsert_chunks(collection, records)

        await self.vector_store.delete_stale_versions(collection, str(pid), int(page_row.version))

        plaintext = extract_plaintext_for_fts(markdown_text, page_title=str(page_row.title))
        now = datetime.now(UTC)

        fts_stmt = text(
            "INSERT INTO page_search_documents "
            "(page_id, workspace_id, space_id, title, normalized_text, updated_at) "
            "VALUES (:pid, :wid, :sid, :title, :txt, :now) "
            "ON CONFLICT (page_id) DO UPDATE SET "
            "workspace_id = EXCLUDED.workspace_id, "
            "space_id = EXCLUDED.space_id, "
            "title = EXCLUDED.title, "
            "normalized_text = EXCLUDED.normalized_text, "
            "updated_at = EXCLUDED.updated_at"
        ).bindparams(
            bindparam("pid", type_=Uuid(as_uuid=True)),
            bindparam("wid", type_=Uuid(as_uuid=True)),
            bindparam("sid", type_=Uuid(as_uuid=True)),
            bindparam("now", type_=DateTime(timezone=True)),
        )
        await db.execute(
            fts_stmt,
            {
                "pid": pid,
                "wid": wid,
                "sid": sid,
                "title": str(page_row.title),
                "txt": plaintext,
                "now": now,
            },
        )

        idx_stmt = text(
            "INSERT INTO page_index_state "
            "(page_id, index_version, indexed_version, indexed_content_hash, "
            "chunk_count, status, last_error, indexed_at) "
            "VALUES (:pid, :ver, :pver, :hash, :cnt, 'indexed', NULL, :now) "
            "ON CONFLICT (page_id) DO UPDATE SET "
            "index_version = EXCLUDED.index_version, "
            "indexed_version = EXCLUDED.indexed_version, "
            "indexed_content_hash = EXCLUDED.indexed_content_hash, "
            "chunk_count = EXCLUDED.chunk_count, "
            "status = 'indexed', "
            "last_error = NULL, "
            "indexed_at = EXCLUDED.indexed_at"
        ).bindparams(
            bindparam("pid", type_=Uuid(as_uuid=True)),
            bindparam("now", type_=DateTime(timezone=True)),
        )
        await db.execute(
            idx_stmt,
            {
                "pid": pid,
                "ver": index_version,
                "pver": int(page_row.version),
                "hash": actual_hash,
                "cnt": len(chunks),
                "now": now,
            },
        )

        return {"status": "indexed", "chunks": len(chunks), "index_version": index_version}

    async def delete_page_from_index(self, db: AsyncSession, *, page_id: UUID) -> None:
        """Remove all vectors and search documents for a deleted or unpublished page."""
        row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()
        if row is not None:
            await self.vector_store.delete_by_page(str(row.chroma_collection), str(page_id))

        await db.execute(
            text("DELETE FROM page_search_documents WHERE page_id = :pid").bindparams(
                bindparam("pid", type_=Uuid(as_uuid=True))
            ),
            {"pid": page_id},
        )
        await db.execute(
            text(
                "UPDATE page_index_state SET status = 'deleted', chunk_count = 0, "
                "indexed_at = :now WHERE page_id = :pid"
            ).bindparams(
                bindparam("pid", type_=Uuid(as_uuid=True)),
                bindparam("now", type_=DateTime(timezone=True)),
            ),
            {"pid": page_id, "now": datetime.now(UTC)},
        )

    async def sync_acl_metadata(
        self, db: AsyncSession, *, aggregate_type: str, aggregate_id: UUID, workspace_id: UUID
    ) -> None:
        """Refresh allowed_access_groups on vector metadata and bump query cache epoch."""
        ver_row = (
            await db.execute(
                text(
                    "SELECT chroma_collection FROM rag_index_versions "
                    "WHERE is_active = TRUE LIMIT 1"
                )
            )
        ).first()

        if ver_row is not None:
            where_clause = "p.id = :aid" if aggregate_type == "page" else "p.space_id = :aid"
            pages_stmt = text(
                f"SELECT p.id, p.workspace_id, p.space_id, p.owner_id, "
                f"p.is_restricted, s.is_private "
                f"FROM pages p JOIN spaces s ON s.id = p.space_id "
                f"WHERE {where_clause} AND p.deleted_at IS NULL"
            ).bindparams(bindparam("aid", type_=Uuid(as_uuid=True)))
            pages = (await db.execute(pages_stmt, {"aid": aggregate_id})).all()
            for p in pages:
                pid = _as_uuid(p.id)
                groups = await self._compute_allowed_access_groups(
                    db,
                    workspace_id=_as_uuid(p.workspace_id),
                    space_id=_as_uuid(p.space_id),
                    page_id=pid,
                    owner_id=_as_uuid(p.owner_id),
                    is_private_space=bool(p.is_private),
                    is_restricted_page=bool(p.is_restricted),
                )
                await self.vector_store.update_metadata_by_page(
                    str(ver_row.chroma_collection),
                    str(pid),
                    {"allowed_access_groups": ",".join(groups)},
                )

        await self._bump_workspace_perm_epoch(str(workspace_id))

    async def handle_outbox_event(
        self,
        db: AsyncSession,
        *,
        event_type: str,
        aggregate_type: str,
        aggregate_id: UUID,
        workspace_id: UUID,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        """Dispatch a single outbox event idempotently."""
        if event_type in ("page.upserted", "reindex.requested"):
            force = bool(payload.get("force", False))
            return await self.index_page(db, page_id=aggregate_id, force=force)
        if event_type == "page.deleted":
            await self.delete_page_from_index(db, page_id=aggregate_id)
            return {"status": "deleted"}
        if event_type == "acl.updated":
            await self.sync_acl_metadata(
                db,
                aggregate_type=aggregate_type,
                aggregate_id=aggregate_id,
                workspace_id=workspace_id,
            )
            return {"status": "acl_synced"}
        return {"status": "ignored", "event_type": event_type}
