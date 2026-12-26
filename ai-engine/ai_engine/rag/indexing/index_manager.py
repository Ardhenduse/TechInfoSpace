"""Blue-green index version management for zero-downtime reindexing and rollback."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import DateTime, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.embeddings.provider import embed_documents_for_tenant
from ai_engine.rag.indexing.indexing_service import IndexingService, compute_sha256_str
from ai_engine.rag.ingestion.chunker import chunk_markdown
from ai_engine.rag.vector_store.base import VectorRecord


@dataclass(frozen=True)
class BlueGreenBuildResult:
    """Validation summary for a staged blue-green index version."""

    index_version: str
    chroma_collection: str
    document_count: int
    chunk_count: int
    status: str


class BlueGreenIndexManager:
    """Manages staged index builds, atomic cutovers, and instant rollbacks."""

    async def build_new_version(
        self,
        db: AsyncSession,
        *,
        indexing_service: IndexingService,
        version_tag: str | None = None,
    ) -> BlueGreenBuildResult:
        """Build a new collection offline from Markdown files without affecting active search."""
        raw_tag = version_tag or datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        tag = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_tag)
        index_version = f"bg_{tag}"[:64]
        collection = f"techinfospace_{index_version}"[:128]
        dim = (
            indexing_service.embedding_provider.dimensions
            or await indexing_service.embedding_provider.warmup()
        )
        now = datetime.now(UTC)

        await indexing_service.vector_store.ensure_collection(collection)
        await db.execute(
            text(
                "INSERT INTO rag_index_versions "
                "(index_version, embedding_model, embedding_dim, chroma_collection, "
                "status, is_active, document_count, chunk_count, created_at) "
                "VALUES (:ver, :model, :dim, :col, 'building', FALSE, 0, 0, :now)"
            ).bindparams(bindparam("now", type_=DateTime(timezone=True))),
            {
                "ver": index_version,
                "model": indexing_service.embedding_provider.model_name,
                "dim": dim,
                "col": collection,
                "now": now,
            },
        )

        pages = (
            await db.execute(
                text(
                    "SELECT p.id, p.workspace_id, p.space_id, p.parent_id, p.title, p.version, "
                    "p.storage_rel_path, p.owner_id, p.is_restricted, p.created_at, p.updated_at, "
                    "s.is_private "
                    "FROM pages p JOIN spaces s ON s.id = p.space_id "
                    "WHERE p.deleted_at IS NULL AND p.status = 'published'"
                )
            )
        ).all()

        doc_count = 0
        chunk_count = 0
        for p in pages:
            pid = p.id if isinstance(p.id, UUID) else UUID(str(p.id))
            wid = p.workspace_id if isinstance(p.workspace_id, UUID) else UUID(str(p.workspace_id))
            sid = p.space_id if isinstance(p.space_id, UUID) else UUID(str(p.space_id))
            oid = p.owner_id if isinstance(p.owner_id, UUID) else UUID(str(p.owner_id))
            parent_id = (
                p.parent_id
                if not p.parent_id or isinstance(p.parent_id, UUID)
                else UUID(str(p.parent_id))
            )

            md_path = indexing_service._resolve_safe_file(p.storage_rel_path)
            if not md_path.exists():
                continue
            md_text = md_path.read_text(encoding="utf-8")
            content_hash = compute_sha256_str(md_text.replace("\r\n", "\n"))
            chunks = chunk_markdown(
                index_version=index_version,
                page_id=str(pid),
                page_version=int(p.version),
                page_title=str(p.title),
                markdown_text=md_text,
                config=indexing_service.chunk_config,
            )
            allowed = await indexing_service._compute_allowed_access_groups(
                db,
                workspace_id=wid,
                space_id=sid,
                page_id=pid,
                owner_id=oid,
                is_private_space=bool(p.is_private),
                is_restricted_page=bool(p.is_restricted),
            )
            if chunks:
                vectors = await embed_documents_for_tenant(
                    indexing_service.embedding_provider,
                    [c.text for c in chunks],
                    tenant_id=str(wid),
                )
                records = [
                    VectorRecord(
                        chunk_id=chunk.chunk_id,
                        text=chunk.text,
                        embedding=vec,
                        metadata={
                            "workspace_id": str(wid),
                            "space_id": str(sid),
                            "page_id": str(pid),
                            "chunk_id": chunk.chunk_id,
                            "page_title": str(p.title),
                            "section_title": chunk.section_title,
                            "heading_path": chunk.heading_path,
                            "page_version": int(p.version),
                            "content_hash": content_hash,
                            "parent_page_id": str(parent_id or ""),
                            "owner_id": str(oid),
                            "allowed_access_groups": ",".join(allowed),
                            "document_type": "page",
                            "created_at": str(p.created_at),
                            "updated_at": str(p.updated_at),
                            "embedding_model_version": (
                                indexing_service.embedding_provider.model_version
                            ),
                            "index_version": index_version,
                        },
                    )
                    for chunk, vec in zip(chunks, vectors, strict=True)
                ]
                await indexing_service.vector_store.upsert_chunks(collection, records)
                chunk_count += len(records)
            doc_count += 1

        actual_vector_count = await indexing_service.vector_store.count(collection)
        if actual_vector_count != chunk_count:
            raise RuntimeError(
                f"Blue-green count mismatch: expected {chunk_count}, found {actual_vector_count}"
            )

        await db.execute(
            text(
                "UPDATE rag_index_versions SET status = 'validating', "
                "document_count = :docs, chunk_count = :chunks WHERE index_version = :ver"
            ),
            {"docs": doc_count, "chunks": chunk_count, "ver": index_version},
        )
        return BlueGreenBuildResult(
            index_version=index_version,
            chroma_collection=collection,
            document_count=doc_count,
            chunk_count=chunk_count,
            status="validating",
        )

    async def activate_version(self, db: AsyncSession, *, index_version: str) -> None:
        """Atomically promote a validated index version while retaining prior for rollback."""
        target = (
            await db.execute(
                text("SELECT index_version FROM rag_index_versions WHERE index_version = :ver"),
                {"ver": index_version},
            )
        ).first()
        if target is None:
            raise ValueError(f"Index version not found: {index_version}")

        await db.execute(
            text(
                "UPDATE rag_index_versions SET is_active = FALSE, status = 'retired' "
                "WHERE is_active = TRUE"
            )
        )
        await db.execute(
            text(
                "UPDATE rag_index_versions SET is_active = TRUE, status = 'active', "
                "activated_at = :now WHERE index_version = :ver"
            ).bindparams(bindparam("now", type_=DateTime(timezone=True))),
            {"now": datetime.now(UTC), "ver": index_version},
        )

    async def rollback_version(self, db: AsyncSession, *, previous_version: str) -> None:
        """Roll active search traffic back to a previously retained index version."""
        await self.activate_version(db, index_version=previous_version)
