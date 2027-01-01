"""Tests for pgvector factory defaults, attachment outbox events, and Docling page import."""

import pytest
from ai_engine.rag.ingestion.docling_client import DoclingHttpParser
from ai_engine.rag.vector_store.factory import build_vector_store
from ai_engine.rag.vector_store.pgvector_store import PgVectorStore
from ai_engine.rag.vector_store.qdrant_store import QdrantVectorStore
from app.database.models.outbox import OutboxEvent
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def test_vector_store_factory_defaults_to_qdrant_and_supports_pgvector() -> None:
    default_store = build_vector_store()
    assert isinstance(default_store, QdrantVectorStore)

    pg_store = build_vector_store(
        provider="pgvector",
        database_url="sqlite+aiosqlite:///:memory:",
    )
    assert isinstance(pg_store, PgVectorStore)


@pytest.mark.asyncio
async def test_docling_page_import_and_attachment_outbox(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "docling_user@example.com",
            "username": "doclinguser",
            "full_name": "Docling User",
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws = await client.post("/api/v1/workspaces", json={"name": "Docling WS"}, headers=headers)
    ws_id = ws.json()["id"]
    sp = await client.post(
        "/api/v1/spaces",
        json={"workspace_id": ws_id, "key": "DOC", "name": "Docling Space"},
        headers=headers,
    )
    space_id = sp.json()["id"]

    async def fake_parse_bytes(
        self: DoclingHttpParser, *, filename: str, data: bytes, mime_type: str = ""
    ) -> str:
        return f"# Parsed {filename}\n\nExtracted via Docling HTTP ({len(data)} bytes)."

    monkeypatch.setattr(DoclingHttpParser, "parse_bytes", fake_parse_bytes)

    imp = await client.post(
        "/api/v1/pages/import",
        data={"space_id": space_id, "page_status": "published"},
        files={"file": ("quarterly_report.pdf", b"%PDF-1.7 test", "application/pdf")},
        headers=headers,
    )
    assert imp.status_code == 201, imp.text
    page_data = imp.json()
    assert page_data["title"] == "quarterly_report"
    assert "Extracted via Docling HTTP" in page_data["content_md"]

    # Upload a DOCX attachment and verify attachment.upserted outbox event is recorded
    att = await client.post(
        f"/api/v1/pages/{page_data['id']}/attachments",
        files={
            "file": (
                "design.docx",
                b"PK\x03\x04fake-docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        headers=headers,
    )
    assert att.status_code == 201, att.text
    att_id = att.json()["id"]

    events = list(
        (
            await db_session.scalars(
                select(OutboxEvent).where(OutboxEvent.event_type == "attachment.upserted")
            )
        ).all()
    )
    assert len(events) == 1
    assert str(events[0].aggregate_id) == att_id
