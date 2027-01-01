"""Administration and service health endpoints."""

import httpx
import redis.asyncio as aioredis
from ai_engine.embeddings.cache import build_embedding_cache
from ai_engine.embeddings.ollama_provider import OllamaEmbeddingProvider
from ai_engine.rag.indexing.index_manager import BlueGreenIndexManager
from ai_engine.rag.indexing.indexing_service import IndexingService
from ai_engine.rag.indexing.reconciliation import ReconciliationService
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser
from ai_engine.rag.vector_store.factory import build_vector_store
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_system_admin
from app.core.config import get_settings
from app.database.connection import get_db, get_session_factory
from app.database.models.outbox import OutboxEvent
from app.database.models.rag import PageIndexState, RagIndexVersion
from app.database.models.user import User
from app.schemas.common import DependencyHealth, HealthResponse
from app.schemas.search import QueueStatusResponse

router = APIRouter(prefix="/admin", tags=["Administration"])


async def _check_http_dependency(url: str) -> DependencyHealth:
    """Probe an HTTP dependency health endpoint with short timeout."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(url)
            if resp.status_code < 400:
                return DependencyHealth(status="ok")
            return DependencyHealth(status="degraded", detail=f"HTTP {resp.status_code}")
    except Exception as exc:
        return DependencyHealth(status="unavailable", detail=str(exc))


@router.get("/health", response_model=HealthResponse)
async def health_check(db: AsyncSession = Depends(get_db)) -> HealthResponse:
    """Report FastAPI, TechInfoSpaceDB, Redis, Ollama, and vector store connectivity."""
    settings = get_settings()

    try:
        await db.execute(text("SELECT 1"))
        db_health = DependencyHealth(status="ok")
    except Exception as exc:
        db_health = DependencyHealth(status="unavailable", detail=str(exc))

    if not settings.redis_url:
        redis_health = DependencyHealth(status="disabled", detail="Redis disabled")
    else:
        try:
            redis_client = aioredis.from_url(settings.redis_url, socket_connect_timeout=1.5)
            await redis_client.ping()
            await redis_client.aclose()
            redis_health = DependencyHealth(status="ok")
        except Exception as exc:
            redis_health = DependencyHealth(status="unavailable", detail=str(exc))

    ollama_health = await _check_http_dependency(f"{settings.ollama_base_url.rstrip('/')}/api/tags")
    provider = settings.vector_store_provider.strip().lower()
    if provider == "qdrant":
        qdrant_base = (
            settings.qdrant_url.rstrip("/")
            if settings.qdrant_url
            else f"http://{settings.qdrant_host}:{settings.qdrant_port}"
        )
        probe = await _check_http_dependency(f"{qdrant_base}/readyz")
        vector_health = DependencyHealth(
            status=probe.status,
            detail=probe.detail or "qdrant",
        )
    elif provider == "pgvector":
        try:
            ext = (
                await db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
            ).scalar()
            vector_health = DependencyHealth(
                status="ok" if ext == 1 else "unavailable",
                detail="pgvector in TechInfoSpaceDB",
            )
        except Exception as exc:
            vector_health = DependencyHealth(status="unavailable", detail=str(exc))
    else:
        probe = await _check_http_dependency(
            f"http://{settings.chroma_host}:{settings.chroma_port}/api/v1/heartbeat"
        )
        vector_health = DependencyHealth(
            status=probe.status,
            detail=probe.detail or "chromadb",
        )

    overall = "ok" if db_health.status == "ok" else "degraded"
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        database=db_health,
        redis=redis_health,
        ollama=ollama_health,
        chromadb=vector_health,
    )


@router.get("/rbac-check")
async def verify_admin_access(
    admin_user: User = Depends(require_system_admin),
) -> dict[str, str]:
    """Protected endpoint verifying System Administrator RBAC enforcement."""
    return {"status": "authorized", "admin_email": admin_user.email}


@router.get("/queues", response_model=QueueStatusResponse)
async def get_queue_status(
    _: User = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> QueueStatusResponse:
    """Return outbox_events counts grouped by status (System Admin)."""
    rows = (
        await db.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status))
    ).all()
    counts = {str(status): int(cnt) for status, cnt in rows}
    return QueueStatusResponse(
        pending=counts.get("pending", 0),
        processing=counts.get("processing", 0),
        retry=counts.get("retry", 0),
        completed=counts.get("completed", 0),
        dead_letter=counts.get("dead_letter", 0),
    )


@router.get("/indexing/metrics")
async def get_indexing_metrics(
    _: User = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Return active RAG index version and page index state breakdown."""
    active_ver = await db.scalar(
        select(RagIndexVersion).where(RagIndexVersion.is_active.is_(True))
    )
    rows = (
        await db.execute(
            select(PageIndexState.status, func.count()).group_by(PageIndexState.status)
        )
    ).all()
    return {
        "active_index_version": active_ver.index_version if active_ver else None,
        "embedding_model": active_ver.embedding_model if active_ver else None,
        "page_states": {str(status): int(cnt) for status, cnt in rows},
    }


@router.post("/indexing/reconcile")
async def run_reconciliation(
    _: User = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Detect missed/stale/deleted pages and enqueue outbox repair events."""
    report = await ReconciliationService().reconcile(db)
    await db.commit()
    return {
        "queued_upserts": report.queued_upserts,
        "queued_deletes": report.queued_deletes,
    }


@router.post("/indexing/blue-green-rebuild")
async def trigger_blue_green_rebuild(
    _: User = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    """Build a fresh blue-green index version and promote it atomically."""
    settings = get_settings()
    indexing = IndexingService(
        storage_root=settings.storage_root,
        embedding_provider=OllamaEmbeddingProvider(
            base_url=settings.ollama_base_url,
            model_name=settings.ollama_embed_model,
            cache=build_embedding_cache(settings.redis_url),
        ),
        vector_store=build_vector_store(
            provider=settings.vector_store_provider,
            session_factory=get_session_factory(),
            qdrant_host=settings.qdrant_host,
            qdrant_port=settings.qdrant_port,
            qdrant_grpc_port=settings.qdrant_grpc_port,
            qdrant_api_key=settings.qdrant_api_key or None,
            qdrant_prefer_grpc=settings.qdrant_prefer_grpc,
            qdrant_url=settings.qdrant_url or None,
            chroma_host=settings.chroma_host,
            chroma_port=settings.chroma_port,
        ),
        redis_url=settings.redis_url or None,
        docling_parser=DoclingHttpParser(
            base_url=settings.docling_base_url,
            timeout_seconds=settings.docling_timeout_seconds,
            do_ocr=settings.docling_do_ocr,
            api_key=settings.docling_api_key or None,
        ),
    )
    manager = BlueGreenIndexManager()
    res = await manager.build_new_version(db, indexing_service=indexing)
    await manager.activate_version(db, index_version=res.index_version)
    await db.commit()
    return {
        "index_version": res.index_version,
        "chroma_collection": res.chroma_collection,
        "document_count": res.document_count,
        "chunk_count": res.chunk_count,
        "status": "active",
    }
