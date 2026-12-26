"""Exact rolling-window and token-bucket rate limiters with tenant isolation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import time
from typing import Callable


@dataclass(frozen=True)
class Decision:
    allowed: bool
    remaining: int | float
    retry_after: float


def _validate_tenant(tenant: object) -> str:
    if not isinstance(tenant, str) or not tenant.strip():
        raise ValueError("tenant must be a non-empty string")
    return tenant


def _validate_positive_float(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return result


def _validate_positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be an integer >= 1")
    return value


class RollingWindowLimiter:
    """Per-tenant exact rolling-window rate limiter with monotonic clock floor."""

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = _validate_positive_int(limit, "limit")
        self.window_seconds = _validate_positive_float(window_seconds, "window_seconds")
        self._clock = clock
        self._events: dict[str, deque[tuple[float, int]]] = {}
        self._used: dict[str, int] = {}
        self._last_now: dict[str, float] = {}

    def _effective_now(self, tenant: str) -> float:
        raw = float(self._clock())
        if not math.isfinite(raw):
            raise ValueError("clock returned non-finite timestamp")
        prev = self._last_now.get(tenant)
        eff = raw if prev is None or raw >= prev else prev
        self._last_now[tenant] = eff
        return eff

    def _evict(self, tenant: str, now: float) -> deque[tuple[float, int]]:
        q = self._events.setdefault(tenant, deque())
        used = self._used.get(tenant, 0)
        cutoff = now - self.window_seconds
        while q and q[0][0] <= cutoff:
            _, c = q.popleft()
            used -= c
        self._used[tenant] = used
        return q

    def allow(self, tenant: str, cost: int = 1) -> Decision:
        key = _validate_tenant(tenant)
        req_cost = _validate_positive_int(cost, "cost")
        now = self._effective_now(key)
        q = self._evict(key, now)
        used = self._used[key]

        if req_cost > self.limit:
            return Decision(False, max(0, self.limit - used), float("inf"))

        if used + req_cost <= self.limit:
            q.append((now, req_cost))
            used += req_cost
            self._used[key] = used
            return Decision(True, self.limit - used, 0.0)

        # Compute earliest expiry timestamp needed to free enough capacity.
        needed_to_free = (used + req_cost) - self.limit
        freed = 0
        release_ts = now
        for ts, c in q:
            freed += c
            release_ts = ts
            if freed >= needed_to_free:
                break
        retry_after = max(0.0, (release_ts + self.window_seconds) - now)
        return Decision(False, max(0, self.limit - used), retry_after)


class TokenBucketLimiter:
    """Per-tenant token bucket limiter with continuous refill and monotonic clock floor."""

    def __init__(
        self,
        capacity: float,
        refill_rate: float,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.capacity = _validate_positive_float(capacity, "capacity")
        self.refill_rate = _validate_positive_float(refill_rate, "refill_rate")
        self._clock = clock
        self._state: dict[str, tuple[float, float]] = {}

    def allow(self, tenant: str, cost: float = 1.0) -> Decision:
        key = _validate_tenant(tenant)
        req_cost = _validate_positive_float(cost, "cost")
        raw = float(self._clock())
        if not math.isfinite(raw):
            raise ValueError("clock returned non-finite timestamp")

        if key not in self._state:
            tokens = self.capacity
            last_ts = raw
        else:
            tokens, last_ts = self._state[key]
            if raw > last_ts:
                elapsed = raw - last_ts
                tokens = min(self.capacity, tokens + elapsed * self.refill_rate)
                last_ts = raw
            # Backward clock skew: keep last_ts and do not remove tokens.

        if req_cost > self.capacity:
            self._state[key] = (tokens, last_ts)
            return Decision(False, tokens, float("inf"))

        if tokens >= req_cost:
            tokens -= req_cost
            self._state[key] = (tokens, last_ts)
            return Decision(True, tokens, 0.0)

        self._state[key] = (tokens, last_ts)
        retry_after = (req_cost - tokens) / self.refill_rate
        return Decision(False, tokens, retry_after)
