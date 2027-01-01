"""Health endpoint and correlation ID middleware tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_and_correlation_id(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.v1 import admin as admin_api
    from app.core.config import get_settings
    from app.schemas.common import DependencyHealth

    probed_urls: list[str] = []

    async def fake_probe(url: str) -> DependencyHealth:
        probed_urls.append(url)
        return DependencyHealth(status="ok")

    monkeypatch.setattr(admin_api, "_check_http_dependency", fake_probe)
    monkeypatch.setenv("VECTOR_STORE_PROVIDER", "qdrant")
    monkeypatch.setenv("QDRANT_HOST", "qdrant-test")
    monkeypatch.setenv("QDRANT_PORT", "6333")
    get_settings.cache_clear()
    try:
        resp = await client.get(
            "/api/v1/admin/health",
            headers={"X-Correlation-ID": "req_test_123"},
        )
    finally:
        get_settings.cache_clear()

    assert resp.status_code == 200
    assert resp.headers.get("X-Correlation-ID") == "req_test_123"
    body = resp.json()
    assert body["database"]["status"] == "ok"
    assert body["service"] == "TechInfoSpace"
    assert body["chromadb"]["status"] == "ok"
    assert body["chromadb"]["detail"] == "qdrant"
    assert "http://qdrant-test:6333/readyz" in probed_urls
