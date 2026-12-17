"""Async circuit breaker protecting Ollama and ChromaDB calls."""

import time
from dataclasses import dataclass


class CircuitOpenError(RuntimeError):
    """Raised when a dependency circuit is open."""


@dataclass
class CircuitBreaker:
    """Simple consecutive-failure circuit breaker with half-open recovery probe."""

    name: str
    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    _failures: int = 0
    _opened_at: float | None = None

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        if time.monotonic() - self._opened_at >= self.recovery_timeout_seconds:
            return "half_open"
        return "open"

    def before_call(self) -> None:
        if self.state == "open":
            raise CircuitOpenError(f"Circuit '{self.name}' is open")

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = time.monotonic()
