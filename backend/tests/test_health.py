"""Health endpoint and correlation ID middleware tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_and_correlation_id(client: AsyncClient) -> None:
    resp = await client.get(
        "/api/v1/admin/health",
        headers={"X-Correlation-ID": "req_test_123"},
    )
    assert resp.status_code == 200
    assert resp.headers.get("X-Correlation-ID") == "req_test_123"
    body = resp.json()
    assert body["database"]["status"] == "ok"
    assert body["service"] == "TechInfoSpace"
