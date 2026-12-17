"""Tests for Prometheus /metrics, security headers, rate limiting, and circuit breaker."""

import pytest
from app.core.circuit_breaker import CircuitBreaker, CircuitOpenError
from app.middleware.rate_limit import RateLimitMiddleware
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_metrics_and_security_headers(client: AsyncClient) -> None:
    health = await client.get("/api/v1/admin/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"
    assert health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    metrics = await client.get("/metrics")
    assert metrics.status_code == 200
    assert "techinfospace_http_requests_total" in metrics.text
    assert "techinfospace_http_request_duration_seconds" in metrics.text


@pytest.mark.asyncio
async def test_rate_limiter_in_memory_enforces_limit() -> None:
    rl = RateLimitMiddleware(app=None, default_rpm=2, rovo_rpm=1)
    assert await rl._is_allowed_memory("k1", 2) is True
    assert await rl._is_allowed_memory("k1", 2) is True
    assert await rl._is_allowed_memory("k1", 2) is False


def test_circuit_breaker_lifecycle() -> None:
    cb = CircuitBreaker(name="ollama", failure_threshold=2, recovery_timeout_seconds=0.0)
    assert cb.state == "closed"
    cb.record_failure()
    assert cb.state == "closed"
    cb.record_failure()
    # With 0s recovery timeout it moves immediately to half_open; test non-zero timeout too
    cb_strict = CircuitBreaker(name="ollama", failure_threshold=2, recovery_timeout_seconds=60.0)
    cb_strict.record_failure()
    cb_strict.record_failure()
    assert cb_strict.state == "open"
    with pytest.raises(CircuitOpenError):
        cb_strict.before_call()
    cb_strict.record_success()
    assert cb_strict.state == "closed"
