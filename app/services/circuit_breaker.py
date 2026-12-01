"""
Certivane — In-process circuit breaker for local Ollama calls.

Tracks consecutive failures per named dependency; once the threshold is hit the
breaker opens and calls fail fast until the recovery window elapses, then a
single trial request is allowed (half-open). Success closes it again.

ponytail: per-process state (each uvicorn worker has its own breaker) and no
lock — asyncio is single-threaded per loop, so ints are safe. If the app moves
to multiple workers or threads, back this with Redis/the DB.
"""

import time
from typing import Dict

FAILURE_THRESHOLD = 5
RECOVERY_SECONDS = 30.0

CLOSED = "closed"
OPEN = "open"
HALF_OPEN = "half_open"


class CircuitOpenError(RuntimeError):
    """Raised when a call is rejected because the breaker is open."""


class CircuitBreaker:
    def __init__(
        self,
        name: str,
        failure_threshold: int = FAILURE_THRESHOLD,
        recovery_seconds: float = RECOVERY_SECONDS,
    ):
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self.failures = 0
        self.state = CLOSED
        self.opened_at = 0.0

    def allow_request(self) -> bool:
        if self.state == OPEN:
            if time.monotonic() - self.opened_at >= self.recovery_seconds:
                self.state = HALF_OPEN
                return True
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.state = CLOSED

    def record_failure(self) -> None:
        self.failures += 1
        if self.state == HALF_OPEN or self.failures >= self.failure_threshold:
            self.state = OPEN
            self.opened_at = time.monotonic()

    def reason(self) -> str:
        return (
            f"{self.name} breaker {self.state} after {self.failures} failure(s); "
            f"retry in {max(0.0, self.recovery_seconds - (time.monotonic() - self.opened_at)):.0f}s"
        )


_breakers: Dict[str, CircuitBreaker] = {}


def get_breaker(name: str) -> CircuitBreaker:
    return _breakers.setdefault(name, CircuitBreaker(name))
