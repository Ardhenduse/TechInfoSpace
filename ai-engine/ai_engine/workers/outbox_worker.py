"""Brokerless PostgreSQL transactional outbox worker (SKIP LOCKED + LISTEN/NOTIFY)."""

import asyncio
import json
import logging
import socket
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import asyncpg
import httpx
from sqlalchemy import DateTime, Uuid, bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ai_engine.config import AIEngineSettings
from ai_engine.embeddings.cache import build_embedding_cache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser
from ai_engine.rag.vector_store.factory import build_vector_store
from ai_engine.workers.dispatcher import DispatchedJob

logger = logging.getLogger(__name__)


def _parse_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        return json.loads(raw)
    return {}


def _as_uuid(val: Any) -> UUID:
    return val if isinstance(val, UUID) else UUID(str(val))


def _format_job_error(exc: Exception) -> str:
    """Include target HTTP request URL when an httpx transport error occurs."""
    msg = str(exc) or exc.__class__.__name__
    if isinstance(exc, httpx.RequestError):
        req = getattr(exc, "request", None)
        if req is not None:
            return f"{msg} (url={req.url})"
    return msg


async def _warn_unreachable_dependencies(
    *,
    ollama_base_url: str,
    docling_parser: DoclingHttpParser,
) -> None:
    """Log startup warnings when Ollama embeddings or Docling parser are offline."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{ollama_base_url.rstrip('/')}/api/tags")
            if resp.status_code >= 400:
                logger.warning(
                    "Ollama returned HTTP %s at %s — embedding jobs will retry until healthy.",
                    resp.status_code,
                    ollama_base_url,
                )
    except Exception as exc:
        logger.warning(
            "Ollama is not reachable at %s (%s) — start Ollama ('ollama serve' or Ollama app) "
            "for indexing embeddings.",
            ollama_base_url,
            exc,
        )

    if not await docling_parser.health():
        logger.warning(
            "Docling server is not reachable at %s — binary uploads (PDF/DOCX/etc.) require "
            "'docker compose up -d docling'.",
            docling_parser.base_url,
        )


class OutboxWorker:
    """Processes outbox_events using SKIP LOCKED, exponential backoff, and dead-lettering."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        indexing_service: IndexingService,
        worker_id: str | None = None,
        batch_size: int = 20,
        lock_timeout_seconds: int = 300,
    ) -> None:
        self.session_factory = session_factory
        self.indexing_service = indexing_service
        self.worker_id = worker_id or f"worker-{socket.gethostname()}"
        self.batch_size = batch_size
        self.lock_timeout_seconds = lock_timeout_seconds

    async def reap_stale_locks(self, db: AsyncSession) -> int:
        """Reset crashed-worker locks back to 'retry' once visibility timeout expires."""
        cutoff = datetime.now(UTC) - timedelta(seconds=self.lock_timeout_seconds)
        stmt = text(
            "UPDATE outbox_events "
            "SET status = 'retry', locked_at = NULL, locked_by = NULL, "
            "next_retry_at = :now "
            "WHERE status = 'processing' AND locked_at < :cutoff"
        ).bindparams(
            bindparam("now", type_=DateTime(timezone=True)),
            bindparam("cutoff", type_=DateTime(timezone=True)),
        )
        res = await db.execute(stmt, {"now": datetime.now(UTC), "cutoff": cutoff})
        return res.rowcount or 0

    async def claim_batch(self, db: AsyncSession) -> list[DispatchedJob]:
        """Claim a batch of pending/retry outbox events safely across concurrent workers."""
        now = datetime.now(UTC)
        dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

        if dialect == "postgresql":
            stmt = text(
                """
                WITH claimed AS (
                    SELECT id
                    FROM outbox_events
                    WHERE status IN ('pending', 'retry')
                      AND next_retry_at <= :now
                    ORDER BY created_at ASC
                    LIMIT :limit
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE outbox_events o
                SET status = 'processing',
                    locked_at = :now,
                    locked_by = :worker_id
                FROM claimed
                WHERE o.id = claimed.id
                RETURNING o.id, o.aggregate_type, o.aggregate_id, o.workspace_id,
                          o.event_type, o.payload, o.attempts, o.max_attempts
                """
            ).bindparams(bindparam("now", type_=DateTime(timezone=True)))
            rows = (
                await db.execute(
                    stmt,
                    {"now": now, "limit": self.batch_size, "worker_id": self.worker_id},
                )
            ).all()
        else:
            select_stmt = text(
                "SELECT id, aggregate_type, aggregate_id, workspace_id, "
                "event_type, payload, attempts, max_attempts "
                "FROM outbox_events "
                "WHERE status IN ('pending', 'retry') AND next_retry_at <= :now "
                "ORDER BY created_at ASC LIMIT :limit"
            ).bindparams(bindparam("now", type_=DateTime(timezone=True)))
            candidate_rows = (
                await db.execute(select_stmt, {"now": now, "limit": self.batch_size})
            ).all()
            update_stmt = text(
                "UPDATE outbox_events SET status = 'processing', "
                "locked_at = :now, locked_by = :worker_id WHERE id = :rid"
            ).bindparams(
                bindparam("now", type_=DateTime(timezone=True)),
                bindparam("rid", type_=Uuid(as_uuid=True)),
            )
            for row in candidate_rows:
                await db.execute(
                    update_stmt,
                    {"now": now, "worker_id": self.worker_id, "rid": _as_uuid(row.id)},
                )
            rows = candidate_rows

        return [
            DispatchedJob(
                job_id=_as_uuid(r.id),
                aggregate_type=str(r.aggregate_type),
                aggregate_id=_as_uuid(r.aggregate_id),
                workspace_id=_as_uuid(r.workspace_id),
                event_type=str(r.event_type),
                payload=_parse_payload(r.payload),
                attempts=int(r.attempts),
                max_attempts=int(r.max_attempts),
            )
            for r in rows
        ]

    async def mark_completed(self, db: AsyncSession, job_id: UUID) -> None:
        stmt = text(
            "UPDATE outbox_events SET status = 'completed', processed_at = :now, "
            "locked_at = NULL, locked_by = NULL, last_error = NULL "
            "WHERE id = :jid"
        ).bindparams(
            bindparam("now", type_=DateTime(timezone=True)),
            bindparam("jid", type_=Uuid(as_uuid=True)),
        )
        await db.execute(stmt, {"now": datetime.now(UTC), "jid": job_id})

    async def mark_failed(
        self,
        db: AsyncSession,
        *,
        job_id: UUID,
        attempts: int,
        max_attempts: int,
        error: str,
    ) -> str:
        next_attempts = attempts + 1
        now = datetime.now(UTC)
        if next_attempts >= max_attempts:
            next_status = "dead_letter"
            next_retry = now
        else:
            next_status = "retry"
            backoff_seconds = min(3600, 5 * (2**attempts))
            next_retry = now + timedelta(seconds=backoff_seconds)

        stmt = text(
            "UPDATE outbox_events SET status = :status, attempts = :attempts, "
            "next_retry_at = :retry_at, locked_at = NULL, locked_by = NULL, "
            "last_error = :err WHERE id = :jid"
        ).bindparams(
            bindparam("retry_at", type_=DateTime(timezone=True)),
            bindparam("jid", type_=Uuid(as_uuid=True)),
        )
        await db.execute(
            stmt,
            {
                "status": next_status,
                "attempts": next_attempts,
                "retry_at": next_retry,
                "err": error[:2000],
                "jid": job_id,
            },
        )
        return next_status

    async def run_batch(self) -> int:
        """Claim and process one batch of outbox events; returns count processed."""
        async with self.session_factory() as db:
            await self.reap_stale_locks(db)
            jobs = await self.claim_batch(db)
            await db.commit()

        if not jobs:
            return 0

        for job in jobs:
            async with self.session_factory() as db:
                try:
                    await self.indexing_service.handle_outbox_event(
                        db,
                        event_type=job.event_type,
                        aggregate_type=job.aggregate_type,
                        aggregate_id=job.aggregate_id,
                        workspace_id=job.workspace_id,
                        payload=job.payload,
                    )
                    await self.mark_completed(db, job.job_id)
                    await db.commit()
                except Exception as exc:
                    err_msg = _format_job_error(exc)
                    await db.rollback()
                    async with self.session_factory() as err_db:
                        await self.mark_failed(
                            err_db,
                            job_id=job.job_id,
                            attempts=job.attempts,
                            max_attempts=job.max_attempts,
                            error=err_msg,
                        )
                        await err_db.commit()
                    logger.exception("Outbox job %s failed: %s", job.job_id, err_msg)
        return len(jobs)


async def run_worker_forever(settings: AIEngineSettings | None = None) -> None:
    """Run the PostgreSQL LISTEN/NOTIFY + polling outbox worker indefinitely."""
    cfg = settings or AIEngineSettings()
    engine = create_async_engine(cfg.database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    cache = build_embedding_cache(cfg.redis_url)
    embedder = OllamaEmbeddingProvider(
        base_url=cfg.ollama_base_url,
        model_name=cfg.ollama_embed_model,
        batch_size=cfg.embed_batch_size,
        timeout_seconds=cfg.ollama_timeout_seconds,
        cache=cache,
    )
    vector_store = build_vector_store(
        provider=cfg.vector_store_provider,
        session_factory=session_factory,
        qdrant_host=cfg.qdrant_host,
        qdrant_port=cfg.qdrant_port,
        qdrant_grpc_port=cfg.qdrant_grpc_port,
        qdrant_api_key=cfg.qdrant_api_key or None,
        qdrant_prefer_grpc=cfg.qdrant_prefer_grpc,
        qdrant_url=cfg.qdrant_url or None,
        chroma_host=cfg.chroma_host,
        chroma_port=cfg.chroma_port,
    )
    indexing = IndexingService(
        storage_root=cfg.storage_root,
        embedding_provider=embedder,
        vector_store=vector_store,
        redis_url=cfg.redis_url or None,
        docling_parser=DoclingHttpParser(
            base_url=cfg.docling_base_url,
            timeout_seconds=cfg.docling_timeout_seconds,
            do_ocr=cfg.docling_do_ocr,
            api_key=cfg.docling_api_key or None,
        ),
    )
    worker = OutboxWorker(
        session_factory=session_factory,
        indexing_service=indexing,
        batch_size=cfg.outbox_batch_size,
        lock_timeout_seconds=cfg.outbox_lock_timeout_seconds,
    )

    wake_event = asyncio.Event()
    pg_dsn = cfg.database_url.replace("postgresql+asyncpg://", "postgresql://")

    async def _listen_loop() -> None:
        while True:
            try:
                conn = await asyncpg.connect(pg_dsn)
                await conn.add_listener("outbox_events_channel", lambda *_: wake_event.set())
                while not conn.is_closed():
                    await asyncio.sleep(30)
            except Exception as exc:
                logger.warning("LISTEN/NOTIFY reconnecting after error: %s", exc)
                await asyncio.sleep(5)

    listener_task = asyncio.create_task(_listen_loop())
    logger.info("OutboxWorker started (%s)", worker.worker_id)
    await _warn_unreachable_dependencies(
        ollama_base_url=cfg.ollama_base_url,
        docling_parser=indexing.docling_parser,
    )
    try:
        while True:
            processed = await worker.run_batch()
            if processed > 0:
                continue
            wake_event.clear()
            try:
                await asyncio.wait_for(wake_event.wait(), timeout=cfg.outbox_poll_interval_seconds)
            except TimeoutError:
                pass
    finally:
        listener_task.cancel()
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker_forever())
