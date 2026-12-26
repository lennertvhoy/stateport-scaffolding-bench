"""Starter rate limiter (naive fixed window and non-refilling bucket)."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Callable


@dataclass(frozen=True)
class Decision:
    allowed: bool
    remaining: int | float
    retry_after: float


class RollingWindowLimiter:
    """Naive starter implementation using a single global fixed-window counter."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window_seconds = float(window_seconds)
        self._clock = clock
        self._bucket_id: int | None = None
        self._count = 0

    def allow(self, tenant: str, cost: int = 1) -> Decision:
        now = float(self._clock())
        bucket = int(now // self.window_seconds)
        if bucket != self._bucket_id:
            self._bucket_id = bucket
            self._count = 0
        if self._count + cost <= self.limit:
            self._count += cost
            return Decision(True, self.limit - self._count, 0.0)
        return Decision(False, max(0, self.limit - self._count), 0.0)


class TokenBucketLimiter:
    """Naive starter implementation without refill or per-tenant isolation."""

    def __init__(
        self,
        capacity: float,
        refill_rate: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = float(capacity)
        self.refill_rate = float(refill_rate)
        self._clock = clock
        self._tokens = float(capacity)

    def allow(self, tenant: str, cost: float = 1.0) -> Decision:
        if self._tokens >= cost:
            self._tokens -= cost
            return Decision(True, self._tokens, 0.0)
        return Decision(False, self._tokens, 0.0)
