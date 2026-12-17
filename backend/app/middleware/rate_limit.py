"""Sliding-window rate limiting middleware (Redis-backed with in-memory fallback)."""

import time
from collections import defaultdict, deque

import redis.asyncio as aioredis
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings
from app.core.exceptions import error_response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforces per-client IP rate limits on API routes."""

    def __init__(self, app, *, default_rpm: int = 300, rovo_rpm: int = 60) -> None:
        super().__init__(app)
        self.default_rpm = default_rpm
        self.rovo_rpm = rovo_rpm
        self._memory_buckets: dict[str, deque[float]] = defaultdict(deque)
        self._redis_client: aioredis.Redis | None = None

    def _get_redis(self) -> aioredis.Redis | None:
        settings = get_settings()
        if not settings.redis_url:
            return None
        if self._redis_client is None:
            self._redis_client = aioredis.from_url(
                settings.redis_url, socket_connect_timeout=0.5, decode_responses=True
            )
        return self._redis_client

    async def _is_allowed_memory(self, key: str, limit: int) -> bool:
        now = time.monotonic()
        bucket = self._memory_buckets[key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    async def _is_allowed(self, key: str, limit: int) -> bool:
        client = self._get_redis()
        if client is not None:
            try:
                count = await client.incr(key)
                if count == 1:
                    await client.expire(key, 60)
                return count <= limit
            except Exception:
                pass
        return await self._is_allowed_memory(key, limit)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if path in ("/metrics", "/docs", "/openapi.json") or path.endswith("/admin/health"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        is_rovo = "/rovo/" in path
        limit = self.rovo_rpm if is_rovo else self.default_rpm
        bucket_key = f"rl:{'rovo' if is_rovo else 'api'}:{client_ip}:{int(time.time() // 60)}"

        allowed = await self._is_allowed(bucket_key, limit)
        if not allowed:
            resp = error_response(
                status_code=429,
                code="RATE_LIMIT_EXCEEDED",
                message="Too many requests. Please slow down.",
            )
            resp.headers["Retry-After"] = "60"
            return resp
        return await call_next(request)
